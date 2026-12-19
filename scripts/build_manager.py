#!/usr/bin/env python3
"""Manage upstream Mooncake source mirror, commit inspection, fingerprinted
binary cache, sanitized subprocess env, and work-directory retention cleanup.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ALLOWED_ENV_KEYS = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "LC_MESSAGES",
        "TZ",
        "TMPDIR",
        "TEMP",
        "TMP",
        "TERM",
        "CC",
        "CXX",
        "CMAKE_PREFIX_PATH",
        "PKG_CONFIG_PATH",
        "LD_LIBRARY_PATH",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    }
)


def sanitized_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return a strict exact-key allowlist copy of os.environ (no prefix wildcards)
    so build/benchmark child processes never inherit credentials, SSH_AUTH_SOCK,
    LD_PRELOAD, CCACHE_REMOTE_STORAGE, or STACK_SAMPLER_* variables.
    """
    out: dict[str, str] = {k: v for k, v in os.environ.items() if k in ALLOWED_ENV_KEYS}
    if extra:
        out.update(extra)
    return out


@dataclass
class BuildArtifact:
    sha: str
    short_sha: str
    fingerprint: str
    master_bin: Path
    bench_bin: Path | None
    runner_script: Path | None
    gate_script: Path | None
    profile_dir: Path | None
    jemalloc_linked: bool
    build_type: str
    cxx_flags: str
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
    eff_env = env if env is not None else sanitized_subprocess_env()
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "w", encoding="utf-8") as log_f:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd) if cwd else None,
                env=eff_env,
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
        env=eff_env,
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
            os.path.expanduser(
                paths.get("fetchcontent_dir", str(self.work_dir / "fetchcontent-cache"))
            )
        )
        self.pybind11_hint = Path(os.path.expanduser(paths.get("pybind11_hint", "")))
        for d in (
            self.work_dir,
            self.wt_dir,
            self.cache_dir,
            self.ccache_dir,
            self.fetchcontent_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)
        self._cc_bin = os.environ.get("CC") or shutil.which("gcc") or "gcc"
        self._cxx_bin = os.environ.get("CXX") or shutil.which("g++") or "g++"
        self._compiler_sig = self._detect_compiler_sig()

    def _detect_compiler_sig(self) -> str:
        parts = []
        for label, exe in (("cc", self._cc_bin), ("cxx", self._cxx_bin)):
            proc = _run([exe, "--version"], check=False, timeout=10)
            ver = proc.stdout.splitlines()[0].strip() if proc.returncode == 0 and proc.stdout else "unknown"
            parts.append(f"{label}={exe}:{ver}")
        return "|".join(parts)

    def build_fingerprint(self) -> str:
        bcfg = self.cfg["build"]
        payload = {
            "build_type": str(bcfg["build_type"]),
            "cxx_flags": str(bcfg["cxx_flags"]),
            "c_flags": str(bcfg["c_flags"]),
            "store_use_jemalloc": bool(bcfg.get("store_use_jemalloc", True)),
            "compiler": self._compiler_sig,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return digest[:12]

    def sync_upstream(self, max_rounds: int = 3, retry_sleep_sec: float = 5.0) -> None:
        upstream_url = self.cfg["upstream"]["url"]
        fallbacks = list(self.cfg["upstream"].get("fallback_urls") or [])
        urls = [u for u in [upstream_url, *fallbacks] if isinstance(u, str) and u.strip()]
        branch = self.cfg["upstream"]["branch"]
        git_http_opts = [
            "-c",
            "http.lowSpeedLimit=500",
            "-c",
            "http.lowSpeedTime=45",
            "-c",
            "http.version=HTTP/1.1",
        ]
        if not (self.src_dir / ".git").exists():
            if self.src_dir.exists() and any(self.src_dir.iterdir()):
                raise RuntimeError(
                    f"Upstream source dir {self.src_dir} exists, is non-empty, and has no .git directory; "
                    "refusing to delete pre-existing files."
                )
            clone_err: Exception | None = None
            tmp_clone = Path(tempfile.mkdtemp(prefix=".mooncake-clone-", dir=str(self.src_dir.parent)))
            try:
                for url in urls:
                    print(f"[build] cloning {url} -> {tmp_clone}", flush=True)
                    try:
                        shutil.rmtree(tmp_clone, ignore_errors=True)
                        _run(
                            ["git", *git_http_opts, "clone", "--no-checkout", url, str(tmp_clone)],
                            timeout=300,
                        )
                        clone_err = None
                        break
                    except Exception as exc:
                        clone_err = exc
                        shutil.rmtree(tmp_clone, ignore_errors=True)
                        print(f"[build] clone from {url} failed ({exc}); trying fallback...", flush=True)
                if clone_err is not None:
                    raise RuntimeError(f"All upstream clone URLs failed; last error: {clone_err}")
                if self.src_dir.exists():
                    self.src_dir.rmdir()
                os.replace(tmp_clone, self.src_dir)
            finally:
                if tmp_clone.exists():
                    shutil.rmtree(tmp_clone, ignore_errors=True)

        last_err: Exception | None = None
        for round_idx in range(1, max(1, max_rounds) + 1):
            for url in urls:
                print(
                    f"[build] fetching {branch} from {url} (attempt {round_idx}/{max_rounds}) ...",
                    flush=True,
                )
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
                        timeout=120,
                    )
                    return
                except Exception as exc:
                    last_err = exc
                    print(f"[build] fetch from {url} failed ({exc}); trying next...", flush=True)
            if round_idx < max_rounds and retry_sleep_sec > 0:
                delay = retry_sleep_sec * (2 ** (round_idx - 1))
                print(f"[build] all fetch URLs failed on round {round_idx}; retrying in {delay:.0f}s...", flush=True)
                time.sleep(delay)
        raise RuntimeError(f"All upstream fetch URLs failed; last error: {last_err}")

    def resolve_rev(self, rev: str) -> str:
        return _run(["git", "rev-parse", f"{rev}^{{commit}}"], cwd=self.src_dir, timeout=30).stdout.strip()

    def resolve_head(self) -> str:
        branch = self.cfg["upstream"]["branch"]
        return self.resolve_rev(f"origin/{branch}")

    def is_ancestor(self, ancestor_sha: str, descendant_sha: str) -> bool:
        proc = _run(
            ["git", "merge-base", "--is-ancestor", ancestor_sha, descendant_sha],
            cwd=self.src_dir,
            check=False,
            timeout=30,
        )
        if proc.returncode == 0:
            return True
        if proc.returncode == 1:
            return False
        raise RuntimeError(
            f"git merge-base --is-ancestor {ancestor_sha} {descendant_sha} failed "
            f"({proc.returncode}): {proc.stderr.strip()}"
        )

    def resolve_commit_hours_ago(self, hours: int = 24) -> str:
        branch = self.cfg["upstream"]["branch"]
        out = _run(
            [
                "git",
                "rev-list",
                "--first-parent",
                "-1",
                f"--before={hours} hours ago",
                f"origin/{branch}",
            ],
            cwd=self.src_dir,
            timeout=30,
        ).stdout.strip()
        if out:
            return out
        return self.resolve_rev(f"origin/{branch}~1")

    def commit_info(self, sha: str) -> dict[str, Any]:
        fmt = "%H%x1f%h%x1f%cI%x1f%an%x1f%s"
        line = _run(
            ["git", "show", "-s", f"--format={fmt}", sha],
            cwd=self.src_dir,
            timeout=30,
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
        cmd = [
            "git",
            "log",
            "--first-parent",
            f"--format={fmt}",
            f"{base_sha}..{head_sha}",
        ]
        if paths:
            cmd.extend(["--", *paths])
        out = _run(cmd, cwd=self.src_dir, timeout=60).stdout.strip()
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
        return _run(cmd, cwd=self.src_dir, timeout=60).stdout.strip()

    def _check_jemalloc(self, binary: Path) -> bool:
        proc = _run(["ldd", str(binary)], check=False, timeout=15)
        return proc.returncode == 0 and "libjemalloc" in proc.stdout.lower()

    def _binary_deps_resolved(self, binary: Path) -> bool:
        proc = _run(["ldd", str(binary)], check=False, timeout=15)
        return proc.returncode == 0 and "not found" not in proc.stdout

    def _bundle_build_shared_libs(
        self, binaries: list[Path], build_dir: Path, staging_dir: Path
    ) -> None:
        """Copy shared libraries produced inside build_dir into staging/lib
        and patch RPATH to $ORIGIN/lib. Fails loudly if build-tree libs exist
        but patchelf is missing or fails.
        """
        lib_dir = staging_dir / "lib"
        lib_dir.mkdir(parents=True, exist_ok=True)
        build_prefix = str(build_dir.resolve())
        copied: set[str] = set()
        for b in binaries:
            if not b.is_file():
                continue
            proc = _run(["ldd", str(b)], check=False, timeout=15)
            for line in proc.stdout.splitlines():
                if "=>" not in line:
                    continue
                rhs = line.split("=>", 1)[1].strip().split()[0]
                if rhs.startswith(build_prefix) and os.path.isfile(rhs):
                    src_lib = Path(rhs)
                    if src_lib.name not in copied:
                        shutil.copy2(src_lib, lib_dir / src_lib.name)
                        copied.add(src_lib.name)
        if copied:
            patchelf = shutil.which("patchelf")
            if not patchelf:
                raise RuntimeError(
                    f"Build produced shared libs {sorted(copied)} but patchelf is not installed"
                )
            for b in binaries:
                staged_bin = staging_dir / b.name
                if staged_bin.is_file():
                    _run(
                        [patchelf, "--set-rpath", "$ORIGIN/lib", str(staged_bin)],
                        check=True,
                        timeout=30,
                    )
            for lib_f in lib_dir.iterdir():
                if lib_f.is_file():
                    _run(
                        [patchelf, "--set-rpath", "$ORIGIN", str(lib_f)],
                        check=False,
                        timeout=30,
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
            timeout=300,
        )

    def _extract_cmake_pin(self, file_path: Path, var_name: str) -> str:
        if not file_path.is_file():
            return ""
        text = file_path.read_text(encoding="utf-8", errors="replace")
        m = re.search(
            rf"set\(\s*{re.escape(var_name)}\s+\"?([0-9a-fA-F]{{8,64}})\"?",
            text,
            flags=re.MULTILINE,
        )
        return m.group(1) if m else ""

    def ensure_built(self, sha: str, require_bench: bool = True, *, timeline: bool = False) -> BuildArtifact:
        sha = self.resolve_rev(sha)
        short = sha[:9]
        fp = self.build_fingerprint()
        if timeline:
            from scripts import timeline_probe

            digest = hashlib.sha256(Path(timeline_probe.__file__).read_bytes()).hexdigest()
            fp += "-timeline-" + digest[:12]
        bcfg = self.cfg["build"]
        entry = self.cache_dir / f"{sha}-{fp}"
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
            if meta.get("fingerprint") == fp:
                meta_file.touch()
                print(f"[build] cache hit for {short} (fp={fp})", flush=True)
                return BuildArtifact(
                    sha=sha,
                    short_sha=short,
                    fingerprint=fp,
                    master_bin=master_bin,
                    bench_bin=bench_bin if bench_bin.is_file() else None,
                    runner_script=runner_script if runner_script.is_file() else None,
                    gate_script=gate_script if gate_script.is_file() else None,
                    profile_dir=profile_dir if profile_dir.is_dir() else None,
                    jemalloc_linked=bool(meta.get("jemalloc_linked", False)),
                    build_type=str(meta.get("build_type", bcfg["build_type"])),
                    cxx_flags=str(meta.get("cxx_flags", bcfg["cxx_flags"])),
                    build_seconds=0.0,
                    from_cache=True,
                )

        t0 = time.monotonic()
        wt_path = self.wt_dir / "wt-active"
        build_dir = self.build_tmp_dir / "build-active"
        if wt_path.exists():
            _run(
                ["git", "worktree", "remove", "--force", str(wt_path)],
                cwd=self.src_dir,
                check=False,
                timeout=60,
            )
            shutil.rmtree(wt_path, ignore_errors=True)
        shutil.rmtree(build_dir, ignore_errors=True)

        print(f"[build] checking out worktree {short} ...", flush=True)
        _run(["git", "worktree", "add", "--detach", str(wt_path), sha], cwd=self.src_dir, timeout=120)
        self._prepare_submodules(wt_path)

        staging = self.cache_dir / f".tmp-{short}-{fp}-{os.getpid()}"
        try:
            if timeline:
                timeline_probe.instrument(wt_path)
            env = sanitized_subprocess_env(
                {
                    "CCACHE_DIR": str(self.ccache_dir),
                    "CCACHE_MAXSIZE": str(self.cfg["paths"].get("ccache_max_size", "8G")),
                    "CCACHE_BASEDIR": str(wt_path),
                    "CCACHE_NOHASHDIR": "true",
                    "CCACHE_SLOPPINESS": "time_macros,pch_defines",
                }
            )
            bt_upper = str(bcfg["build_type"]).upper()
            cmake_cmd = [
                "cmake",
                "-S",
                str(wt_path),
                "-B",
                str(build_dir),
                "-G",
                "Ninja",
                f"-DCMAKE_C_COMPILER={self._cc_bin}",
                f"-DCMAKE_CXX_COMPILER={self._cxx_bin}",
                f"-DCMAKE_BUILD_TYPE={bcfg['build_type']}",
                f"-DCMAKE_CXX_FLAGS_{bt_upper}={bcfg['cxx_flags']}",
                f"-DCMAKE_C_FLAGS_{bt_upper}={bcfg['c_flags']}",
                "-DBUILD_UNIT_TESTS=OFF",
                "-DBUILD_EXAMPLES=OFF",
                f"-DBUILD_BENCHMARK={'ON' if require_bench else 'OFF'}",
                "-DUSE_CUDA=OFF",
                "-DSTORE_USE_ETCD=OFF",
                f"-DSTORE_USE_JEMALLOC={'ON' if bcfg.get('store_use_jemalloc', True) else 'OFF'}",
                f"-DFETCHCONTENT_BASE_DIR={self.fetchcontent_dir}",
                "-DCMAKE_CXX_COMPILER_LAUNCHER=ccache",
                "-DCMAKE_C_COMPILER_LAUNCHER=ccache",
            ]

            # Strict version-verified reuse of FetchContent caches: invalidate stale
            # pin file BEFORE re-fetching on mismatch so A->B->A switches never reuse B as A.
            ylt_cached = self.fetchcontent_dir / "yalantinglibs-src"
            ylt_pin_file = self.fetchcontent_dir / "yalantinglibs.commit"
            ylt_wanted = self._extract_cmake_pin(
                wt_path / "mooncake-common" / "FindYLT.cmake", "YLT_COMMIT"
            )
            ylt_reused = (
                (ylt_cached / "CMakeLists.txt").is_file()
                and bool(ylt_wanted)
                and ylt_pin_file.is_file()
                and ylt_pin_file.read_text(encoding="utf-8").strip() == ylt_wanted
            )
            if ylt_reused:
                cmake_cmd.append(f"-DFETCHCONTENT_SOURCE_DIR_YALANTINGLIBS={ylt_cached}")
            else:
                ylt_pin_file.unlink(missing_ok=True)

            boost_cached = self.fetchcontent_dir / "boost_headers-src"
            boost_pin_file = self.fetchcontent_dir / "boost_headers.sha256"
            boost_wanted = self._extract_cmake_pin(
                wt_path / "cmake" / "Dependencies.cmake", "_boost_sha256"
            )
            boost_reused = (
                (boost_cached / "boost").is_dir()
                and bool(boost_wanted)
                and boost_pin_file.is_file()
                and boost_pin_file.read_text(encoding="utf-8").strip() == boost_wanted
            )
            if boost_reused:
                cmake_cmd.append(f"-DFETCHCONTENT_SOURCE_DIR_BOOST_HEADERS={boost_cached}")
            else:
                boost_pin_file.unlink(missing_ok=True)

            log_dir = self.work_dir / "build-logs"
            print(f"[build] configuring {short} in {build_dir} ...", flush=True)
            _run(
                cmake_cmd,
                env=env,
                log_path=log_dir / f"{short}-{fp}-configure.log",
                timeout=600,
            )
            # Atomically update pin files after configure succeeds with verified FetchContent sources.
            if ylt_wanted and (ylt_cached / "CMakeLists.txt").is_file():
                tmp_p = ylt_pin_file.with_suffix(".tmp")
                tmp_p.write_text(ylt_wanted + "\n", encoding="utf-8")
                os.replace(tmp_p, ylt_pin_file)
            if boost_wanted and (boost_cached / "boost").is_dir():
                tmp_p = boost_pin_file.with_suffix(".tmp")
                tmp_p.write_text(boost_wanted + "\n", encoding="utf-8")
                os.replace(tmp_p, boost_pin_file)

            jobs = str(bcfg.get("jobs", 64))
            targets = ["mooncake_master"]
            if require_bench:
                if not (
                    wt_path / "mooncake-store" / "benchmarks" / "master_trace_bench.cpp"
                ).is_file():
                    raise RuntimeError(
                        f"Commit {short} does not contain master_trace_bench.cpp (PR #5893)"
                    )
                targets.append("master_trace_bench")

            print(
                f"[build] compiling {', '.join(targets)} ({short}, -j {jobs}) ...",
                flush=True,
            )
            _run(
                ["cmake", "--build", str(build_dir), "--target", *targets, "-j", jobs],
                env=env,
                log_path=log_dir / f"{short}-{fp}-build.log",
                timeout=1800,
            )

            built_master = build_dir / "mooncake-store" / "src" / "mooncake_master"
            built_bench = build_dir / "mooncake-store" / "benchmarks" / "master_trace_bench"
            if not built_master.is_file() or (require_bench and not built_bench.is_file()):
                raise RuntimeError(
                    f"Build succeeded for {short} but binaries are missing: "
                    f"master={built_master.exists()}, bench={built_bench.exists()}"
                )

            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True, exist_ok=True)
            shutil.copy2(built_master, staging / "mooncake_master")
            bundled_bins = [built_master]
            if require_bench and built_bench.is_file():
                shutil.copy2(built_bench, staging / "master_trace_bench")
                bundled_bins.append(built_bench)
            self._bundle_build_shared_libs(bundled_bins, build_dir, staging)

            tools_dst = staging / "bench_tools"
            tools_dst.mkdir(parents=True, exist_ok=True)
            bench_src = wt_path / "mooncake-store" / "benchmarks"
            for fname in ("master_trace_runner.py", "master_trace_gate.py"):
                src_f = bench_src / fname
                if src_f.is_file():
                    shutil.copy2(src_f, tools_dst / fname)
            if (bench_src / "profiles").is_dir():
                shutil.copytree(bench_src / "profiles", tools_dst / "profiles")

            # Remove build_dir BEFORE validating ldd so broken RPATHs are caught immediately.
            shutil.rmtree(build_dir, ignore_errors=True)
            if not self._binary_deps_resolved(staging / "mooncake_master"):
                raise RuntimeError(f"Unresolved shared libraries in {staging / 'mooncake_master'}")
            if require_bench and not self._binary_deps_resolved(staging / "master_trace_bench"):
                raise RuntimeError(f"Unresolved shared libraries in {staging / 'master_trace_bench'}")

            jemalloc_ok = self._check_jemalloc(staging / "mooncake_master")
            if bool(bcfg.get("store_use_jemalloc", True)) and not jemalloc_ok:
                raise RuntimeError(
                    f"store_use_jemalloc=true requested but {short} mooncake_master is not linked against libjemalloc"
                )

            elapsed = round(time.monotonic() - t0, 2)
            meta = {
                "sha": sha,
                "short_sha": short,
                "fingerprint": fp,
                "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "build_seconds": elapsed,
                "jemalloc_linked": jemalloc_ok,
                "build_type": str(bcfg["build_type"]),
                "cxx_flags": str(bcfg["cxx_flags"]),
                "c_flags": str(bcfg["c_flags"]),
                "compiler": self._compiler_sig,
            }
            (staging / "build_meta.json").write_text(
                json.dumps(meta, indent=2) + "\n", encoding="utf-8"
            )

            if entry.exists():
                shutil.rmtree(entry, ignore_errors=True)
            staging.rename(entry)
            self.prune_work_dirs()
            print(
                f"[build] built {short} (fp={fp}) in {elapsed:.1f}s (jemalloc={jemalloc_ok})",
                flush=True,
            )
            return BuildArtifact(
                sha=sha,
                short_sha=short,
                fingerprint=fp,
                master_bin=master_bin,
                bench_bin=bench_bin if bench_bin.is_file() else None,
                runner_script=runner_script if runner_script.is_file() else None,
                gate_script=gate_script if gate_script.is_file() else None,
                profile_dir=profile_dir if profile_dir.is_dir() else None,
                jemalloc_linked=jemalloc_ok,
                build_type=str(bcfg["build_type"]),
                cxx_flags=str(bcfg["cxx_flags"]),
                build_seconds=elapsed,
                from_cache=False,
            )
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            shutil.rmtree(build_dir, ignore_errors=True)
            _run(
                ["git", "worktree", "remove", "--force", str(wt_path)],
                cwd=self.src_dir,
                check=False,
                timeout=60,
            )
            shutil.rmtree(wt_path, ignore_errors=True)
            _run(["git", "worktree", "prune"], cwd=self.src_dir, check=False, timeout=60)

    def prune_work_dirs(self, active_run_id: str | None = None) -> None:
        """Bound disk growth across bin-cache/, runs/, build-logs/, and stale .tmp-* dirs."""
        keep_bins = int(self.cfg["build"].get("binary_cache_keep", 14))
        entries = []
        for child in self.cache_dir.iterdir():
            if child.name.startswith(".tmp-"):
                # Remove orphaned temp staging older than 2 hours.
                if time.time() - child.stat().st_mtime > 7200:
                    shutil.rmtree(child, ignore_errors=True)
                continue
            if not child.is_dir():
                continue
            meta = child / "build_meta.json"
            mtime = meta.stat().st_mtime if meta.is_file() else child.stat().st_mtime
            entries.append((mtime, child))
        entries.sort(key=lambda x: x[0], reverse=True)
        for _, stale in entries[keep_bins:]:
            shutil.rmtree(stale, ignore_errors=True)

        runs_dir = self.work_dir / "runs"
        keep_runs = int(self.cfg["build"].get("runs_keep", 14))
        if runs_dir.is_dir():
            run_entries = [
                (p.stat().st_mtime, p)
                for p in runs_dir.iterdir()
                if p.is_dir() and p.name != active_run_id
            ]
            run_entries.sort(key=lambda x: x[0], reverse=True)
            for _, stale in run_entries[keep_runs:]:
                shutil.rmtree(stale, ignore_errors=True)

        log_dir = self.work_dir / "build-logs"
        keep_logs = int(self.cfg["build"].get("build_logs_keep", 40))
        if log_dir.is_dir():
            logs = sorted(
                (p for p in log_dir.iterdir() if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for stale in logs[keep_logs:]:
                stale.unlink(missing_ok=True)
