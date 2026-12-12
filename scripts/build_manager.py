#!/usr/bin/env python3
"""Manage upstream Mooncake source mirror, commit inspection, and cached builds."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class BuildArtifact:
    sha: str
    short_sha: str
    master_bin: Path
    bench_bin: Path | None
    runner_script: Path | None
    gate_script: Path | None
    profile_dir: Path | None
    jemalloc_linked: bool
    build_seconds: float
    from_cache: bool


def _run(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    log_path: Path | None = None,
    check: bool = True,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "w", encoding="utf-8") as log_f:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd) if cwd else None,
                env=env,
                stdout=log_f,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
                check=False,
            )
        if check and proc.returncode != 0:
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
            raise RuntimeError(
                f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
                + "\n".join(tail)
            )
        return proc

    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"stdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}"
        )
    return proc


class BuildManager:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        paths = cfg["paths"]
        self.work_dir = Path(os.path.expanduser(paths["work_dir"])).resolve()
        self.src_dir = self.work_dir / "mooncake-src"
        self.wt_dir = self.work_dir / "worktrees"
        self.cache_dir = self.work_dir / "bin-cache"
        self.build_tmp_dir = Path(os.path.expanduser(paths["build_tmp_dir"]))
        self.ccache_dir = Path(os.path.expanduser(paths["ccache_dir"]))
        self.fetchcontent_dir = Path(
            os.path.expanduser(paths.get("fetchcontent_dir", str(self.work_dir / "fetchcontent-cache")))
        )
        self.pybind11_hint = Path(os.path.expanduser(paths.get("pybind11_hint", "")))
        for d in (self.work_dir, self.wt_dir, self.cache_dir, self.ccache_dir, self.fetchcontent_dir):
            d.mkdir(parents=True, exist_ok=True)

    def sync_upstream(self) -> None:
        upstream_url = self.cfg["upstream"]["url"]
        fallbacks = list(self.cfg["upstream"].get("fallback_urls") or [])
        urls = [upstream_url, *fallbacks]
        branch = self.cfg["upstream"]["branch"]
        git_http_opts = [
            "-c",
            "http.lowSpeedLimit=1000",
            "-c",
            "http.lowSpeedTime=25",
            "-c",
            "http.version=HTTP/1.1",
        ]
        if not (self.src_dir / ".git").exists():
            print(f"[build] cloning {upstream_url} -> {self.src_dir}", flush=True)
            _run(["git", *git_http_opts, "clone", "--no-checkout", upstream_url, str(self.src_dir)], timeout=300)

        last_err: Exception | None = None
        for url in urls:
            print(f"[build] fetching {branch} from {url} ...", flush=True)
            try:
                _run(
                    [
                        "git",
                        *git_http_opts,
                        "fetch",
                        "--no-tags",
                        url,
                        f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
                    ],
                    cwd=self.src_dir,
                    timeout=90,
                )
                return
            except Exception as exc:
                last_err = exc
                print(f"[build] fetch from {url} failed ({exc}); trying fallback...", flush=True)
        raise RuntimeError(f"All upstream fetch URLs failed; last error: {last_err}")

    def resolve_rev(self, rev: str) -> str:
        return _run(["git", "rev-parse", f"{rev}^{{commit}}"], cwd=self.src_dir).stdout.strip()

    def resolve_head(self) -> str:
        branch = self.cfg["upstream"]["branch"]
        return self.resolve_rev(f"origin/{branch}")

    def resolve_commit_hours_ago(self, hours: int = 24) -> str:
        branch = self.cfg["upstream"]["branch"]
        out = _run(
            ["git", "rev-list", "-1", f"--before={hours} hours ago", f"origin/{branch}"],
            cwd=self.src_dir,
        ).stdout.strip()
        if out:
            return out
        # Fallback to parent commit if repo history is shallow.
        return self.resolve_rev(f"origin/{branch}~1")

    def commit_info(self, sha: str) -> dict[str, Any]:
        fmt = "%H%x1f%h%x1f%cI%x1f%an%x1f%s"
        line = _run(
            ["git", "show", "-s", f"--format={fmt}", sha], cwd=self.src_dir
        ).stdout.strip()
        parts = line.split("\x1f")
        return {
            "sha": parts[0],
            "short_sha": parts[1],
            "committed_at": parts[2],
            "author": parts[3],
            "subject": parts[4],
        }

    def list_commits(
        self, base_sha: str, head_sha: str, paths: list[str] | None = None
    ) -> list[dict[str, Any]]:
        if base_sha == head_sha:
            return []
        fmt = "%H%x1f%h%x1f%cI%x1f%an%x1f%s"
        cmd = ["git", "log", "--first-parent", f"--format={fmt}", f"{base_sha}..{head_sha}"]
        if paths:
            cmd.extend(["--", *paths])
        out = _run(cmd, cwd=self.src_dir).stdout.strip()
        if not out:
            return []
        commits = []
        for line in out.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 5:
                commits.append(
                    {
                        "sha": parts[0],
                        "short_sha": parts[1],
                        "committed_at": parts[2],
                        "author": parts[3],
                        "subject": parts[4],
                    }
                )
        return commits

    def diff_stat(
        self, base_sha: str, head_sha: str, paths: list[str] | None = None
    ) -> str:
        if base_sha == head_sha:
            return "(no diff: base == head)"
        cmd = ["git", "diff", "--stat", f"{base_sha}..{head_sha}"]
        if paths:
            cmd.extend(["--", *paths])
        return _run(cmd, cwd=self.src_dir).stdout.strip()

    def diff_excerpt(
        self,
        base_sha: str,
        head_sha: str,
        paths: list[str] | None = None,
        max_chars: int = 12000,
    ) -> str:
        if base_sha == head_sha:
            return ""
        cmd = ["git", "diff", "--unified=2", f"{base_sha}..{head_sha}"]
        if paths:
            cmd.extend(["--", *paths])
        text = _run(cmd, cwd=self.src_dir).stdout
        if len(text) > max_chars:
            return text[:max_chars] + "\n... (diff truncated)\n"
        return text

    def _check_jemalloc(self, binary: Path) -> bool:
        proc = _run(["ldd", str(binary)], check=False)
        return "jemalloc" in proc.stdout.lower()

    def _binary_deps_resolved(self, binary: Path) -> bool:
        proc = _run(["ldd", str(binary)], check=False)
        return proc.returncode == 0 and "not found" not in proc.stdout

    def _bundle_build_shared_libs(
        self, binaries: list[Path], build_dir: Path, staging_dir: Path
    ) -> None:
        """Copy any shared libraries produced inside build_dir into staging/lib
        and patch RPATH to $ORIGIN/lib so cached binaries are self-contained.
        """
        lib_dir = staging_dir / "lib"
        lib_dir.mkdir(parents=True, exist_ok=True)
        build_prefix = str(build_dir.resolve())
        copied: set[str] = set()
        for b in binaries:
            if not b.is_file():
                continue
            proc = _run(["ldd", str(b)], check=False)
            for line in proc.stdout.splitlines():
                if "=>" not in line:
                    continue
                rhs = line.split("=>", 1)[1].strip().split()[0]
                if rhs.startswith(build_prefix) and os.path.isfile(rhs):
                    src_lib = Path(rhs)
                    if src_lib.name not in copied:
                        shutil.copy2(src_lib, lib_dir / src_lib.name)
                        copied.add(src_lib.name)
        patchelf = shutil.which("patchelf")
        if patchelf:
            for b in binaries:
                staged_bin = staging_dir / b.name
                if staged_bin.is_file():
                    _run(
                        [patchelf, "--set-rpath", "$ORIGIN/lib", str(staged_bin)],
                        check=False,
                    )

    def _prepare_submodules(self, wt_path: Path) -> None:
        pybind_dst = wt_path / "extern" / "pybind11"
        if (pybind_dst / "CMakeLists.txt").is_file():
            return
        if self.pybind11_hint and (self.pybind11_hint / "CMakeLists.txt").is_file():
            shutil.rmtree(pybind_dst, ignore_errors=True)
            pybind_dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(self.pybind11_hint, pybind_dst)
            return
        _run(
            ["git", "submodule", "update", "--init", "--depth", "1", "extern/pybind11"],
            cwd=wt_path,
        )

    def ensure_built(self, sha: str, require_bench: bool = True) -> BuildArtifact:
        sha = self.resolve_rev(sha)
        short = sha[:9]
        entry = self.cache_dir / sha
        master_bin = entry / "mooncake_master"
        bench_bin = entry / "master_trace_bench"
        runner_script = entry / "bench_tools" / "master_trace_runner.py"
        gate_script = entry / "bench_tools" / "master_trace_gate.py"
        profile_dir = entry / "bench_tools" / "profiles"
        meta_file = entry / "build_meta.json"

        bench_ready = (
            bench_bin.is_file()
            and self._binary_deps_resolved(bench_bin)
            and runner_script.is_file()
            and gate_script.is_file()
            and profile_dir.is_dir()
        )
        if (
            master_bin.is_file()
            and self._binary_deps_resolved(master_bin)
            and meta_file.is_file()
            and (bench_ready or not require_bench)
        ):
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            meta_file.touch()
            print(f"[build] cache hit for {short}", flush=True)
            return BuildArtifact(
                sha=sha,
                short_sha=short,
                master_bin=master_bin,
                bench_bin=bench_bin if bench_bin.is_file() else None,
                runner_script=runner_script if runner_script.is_file() else None,
                gate_script=gate_script if gate_script.is_file() else None,
                profile_dir=profile_dir if profile_dir.is_dir() else None,
                jemalloc_linked=bool(meta.get("jemalloc_linked", False)),
                build_seconds=0.0,
                from_cache=True,
            )

        t0 = time.monotonic()
        # Use stable worktree & build paths so ccache hits across commits even with -g.
        wt_path = self.wt_dir / "wt-active"
        build_dir = self.build_tmp_dir / "build-active"
        if wt_path.exists():
            _run(["git", "worktree", "remove", "--force", str(wt_path)], cwd=self.src_dir, check=False)
            shutil.rmtree(wt_path, ignore_errors=True)
        shutil.rmtree(build_dir, ignore_errors=True)

        print(f"[build] checking out worktree {short} ...", flush=True)
        _run(["git", "worktree", "add", "--detach", str(wt_path), sha], cwd=self.src_dir)
        self._prepare_submodules(wt_path)

        try:
            bcfg = self.cfg["build"]
            env = os.environ.copy()
            env["CCACHE_DIR"] = str(self.ccache_dir)
            env["CCACHE_MAXSIZE"] = str(self.cfg["paths"].get("ccache_max_size", "8G"))
            env["CCACHE_BASEDIR"] = str(wt_path)
            env["CCACHE_NOHASHDIR"] = "true"
            env["CCACHE_SLOPPINESS"] = "time_macros,pch_defines"

            cmake_cmd = [
                "cmake",
                "-S",
                str(wt_path),
                "-B",
                str(build_dir),
                "-G",
                "Ninja",
                f"-DCMAKE_BUILD_TYPE={bcfg['build_type']}",
                f"-DCMAKE_CXX_FLAGS_RELWITHDEBINFO={bcfg['cxx_flags']}",
                f"-DCMAKE_C_FLAGS_RELWITHDEBINFO={bcfg['c_flags']}",
                "-DBUILD_UNIT_TESTS=OFF",
                "-DBUILD_EXAMPLES=OFF",
                "-DBUILD_BENCHMARK=ON",
                "-DUSE_CUDA=OFF",
                "-DSTORE_USE_ETCD=OFF",
                f"-DSTORE_USE_JEMALLOC={'ON' if bcfg.get('store_use_jemalloc', True) else 'OFF'}",
                f"-DFETCHCONTENT_BASE_DIR={self.fetchcontent_dir}",
                "-DCMAKE_CXX_COMPILER_LAUNCHER=ccache",
                "-DCMAKE_C_COMPILER_LAUNCHER=ccache",
            ]
            # Reuse cached FetchContent sources directly when pinned versions match,
            # avoiding slow network re-downloads while still auto-updating if upstream bumps pins.
            ylt_cached = self.fetchcontent_dir / "yalantinglibs-src"
            ylt_pin_file = self.fetchcontent_dir / "yalantinglibs.commit"
            find_ylt = wt_path / "mooncake-common" / "FindYLT.cmake"
            ylt_wanted = ""
            if find_ylt.is_file():
                for line in find_ylt.read_text(encoding="utf-8", errors="replace").splitlines():
                    if "set(YLT_COMMIT " in line:
                        ylt_wanted = line.split("YLT_COMMIT", 1)[1].strip(" )")
                        break
            if (
                (ylt_cached / "CMakeLists.txt").is_file()
                and (not ylt_wanted or (ylt_pin_file.is_file() and ylt_pin_file.read_text().strip() == ylt_wanted))
            ):
                cmake_cmd.append(f"-DFETCHCONTENT_SOURCE_DIR_YALANTINGLIBS={ylt_cached}")

            boost_cached = self.fetchcontent_dir / "boost_headers-src"
            if (boost_cached / "boost").is_dir() or (boost_cached / "CMakeLists.txt").is_file():
                cmake_cmd.append(f"-DFETCHCONTENT_SOURCE_DIR_BOOST_HEADERS={boost_cached}")

            log_dir = self.work_dir / "build-logs"
            print(f"[build] configuring {short} in {build_dir} ...", flush=True)
            _run(cmake_cmd, env=env, log_path=log_dir / f"{short}-configure.log")

            jobs = str(bcfg.get("jobs", 64))
            has_trace_bench = (
                wt_path / "mooncake-store" / "benchmarks" / "master_trace_bench.cpp"
            ).is_file()
            targets = ["mooncake_master"]
            if has_trace_bench:
                targets.append("master_trace_bench")
            elif require_bench:
                raise RuntimeError(
                    f"Commit {short} does not contain master_trace_bench.cpp (PR #5893)"
                )

            print(
                f"[build] compiling {', '.join(targets)} ({short}, -j {jobs}) ...",
                flush=True,
            )
            _run(
                [
                    "cmake",
                    "--build",
                    str(build_dir),
                    "--target",
                    *targets,
                    "-j",
                    jobs,
                ],
                env=env,
                log_path=log_dir / f"{short}-build.log",
            )

            built_master = build_dir / "mooncake-store" / "src" / "mooncake_master"
            built_bench = build_dir / "mooncake-store" / "benchmarks" / "master_trace_bench"
            if not built_master.is_file() or (has_trace_bench and not built_bench.is_file()):
                raise RuntimeError(
                    f"Build succeeded for {short} but binaries are missing: "
                    f"master={built_master.exists()}, bench={built_bench.exists()}"
                )

            staging = self.cache_dir / f".tmp-{short}-{os.getpid()}"
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True, exist_ok=True)
            shutil.copy2(built_master, staging / "mooncake_master")
            bundled_bins = [built_master]
            if built_bench.is_file():
                shutil.copy2(built_bench, staging / "master_trace_bench")
                bundled_bins.append(built_bench)
            self._bundle_build_shared_libs(bundled_bins, build_dir, staging)
            if not self._binary_deps_resolved(staging / "mooncake_master"):
                raise RuntimeError(f"Unresolved shared libraries in {staging / 'mooncake_master'}")

            tools_dst = staging / "bench_tools"
            tools_dst.mkdir(parents=True, exist_ok=True)
            bench_src = wt_path / "mooncake-store" / "benchmarks"
            for fname in ("master_trace_runner.py", "master_trace_gate.py"):
                src_f = bench_src / fname
                if src_f.is_file():
                    shutil.copy2(src_f, tools_dst / fname)
            if (bench_src / "profiles").is_dir():
                shutil.copytree(bench_src / "profiles", tools_dst / "profiles")

            jemalloc_ok = self._check_jemalloc(staging / "mooncake_master")
            elapsed = round(time.monotonic() - t0, 2)
            meta = {
                "sha": sha,
                "short_sha": short,
                "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "build_seconds": elapsed,
                "jemalloc_linked": jemalloc_ok,
                "build_type": bcfg["build_type"],
                "cxx_flags": bcfg["cxx_flags"],
            }
            (staging / "build_meta.json").write_text(
                json.dumps(meta, indent=2) + "\n", encoding="utf-8"
            )

            if entry.exists():
                shutil.rmtree(entry, ignore_errors=True)
            staging.rename(entry)
            self._prune_cache()
            print(
                f"[build] built {short} in {elapsed:.1f}s (jemalloc={jemalloc_ok})",
                flush=True,
            )
            return BuildArtifact(
                sha=sha,
                short_sha=short,
                master_bin=master_bin,
                bench_bin=bench_bin if bench_bin.is_file() else None,
                runner_script=runner_script if runner_script.is_file() else None,
                gate_script=gate_script if gate_script.is_file() else None,
                profile_dir=profile_dir if profile_dir.is_dir() else None,
                jemalloc_linked=jemalloc_ok,
                build_seconds=elapsed,
                from_cache=False,
            )
        finally:
            shutil.rmtree(build_dir, ignore_errors=True)
            _run(
                ["git", "worktree", "remove", "--force", str(wt_path)],
                cwd=self.src_dir,
                check=False,
            )
            shutil.rmtree(wt_path, ignore_errors=True)
            _run(["git", "worktree", "prune"], cwd=self.src_dir, check=False)

    def _prune_cache(self) -> None:
        keep = int(self.cfg["build"].get("binary_cache_keep", 14))
        entries = []
        for child in self.cache_dir.iterdir():
            if not child.is_dir() or child.name.startswith("."):
                continue
            meta = child / "build_meta.json"
            mtime = meta.stat().st_mtime if meta.is_file() else child.stat().st_mtime
            entries.append((mtime, child))
        entries.sort(key=lambda x: x[0], reverse=True)
        for _, stale in entries[keep:]:
            shutil.rmtree(stale, ignore_errors=True)
