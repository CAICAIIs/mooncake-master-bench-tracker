#!/usr/bin/env python3
"""Main orchestrator for the Mooncake Master Daily/Weekly A/B Benchmark Tracker.

Key reliability invariants:
- `--dry-run` and `--smoke` write exclusively to isolated preview dirs and NEVER
  mutate formal `history/history.jsonl`, `reports/`, or `docs/`.
- Formal baseline (`history.jsonl`) is updated atomically via temp+fsync+replace
  and only finalized after artifact publishing succeeds.
- Regression confirmation requires the SAME gated metric(s) to reproduce across
  two independent passes; conflicting `regression -> pass` yields `inconclusive`.
- Automated `git bisect` only shrinks bounds on clean `pass` / matching `regression`;
  any `invalid`, `inconclusive`, or step-budget exhaustion yields `unresolved` with
  a suspect range rather than misattributing an untested commit.
- Memory/eviction telemetry runs cleanly WITHOUT `LD_PRELOAD`; 99Hz `SIGPROF`
  profiling runs in a separate isolated pass so RSS / `B/key` stay comparable.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
import re
import platform
import shlex
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_manager import (  # noqa: E402
    BuildArtifact,
    BuildManager,
    sanitized_subprocess_env,
)
from scripts.llm_triage import generate_triage  # noqa: E402
from scripts.perf_profiler import (  # noqa: E402
    analyze_folded_pair,
    render_diff_flamegraph_svg,
    run_observed_pass,
    symbolize_sampler_dir,
)
from scripts.plot_trends import (  # noqa: E402
    generate_latency_2d_charts,
    generate_trend_charts,
    load_history,
)
from scripts.publish_github import (  # noqa: E402
    ensure_github_pages,
    load_github_token,
    publish_to_upstream_issue,
    push_tracker_artifacts,
)
from scripts.render_report import (  # noqa: E402
    render_archive_report,
    render_daily_comment,
    render_regression_alert,
    render_tracking_issue_body,
)

VALID_VERDICTS = ("pass", "regression", "inconclusive", "invalid")
VERDICT_EXIT_MAP = {"pass": 0, "regression": 1, "invalid": 2, "inconclusive": 3}
VERDICT_PRIORITY = ("invalid", "regression", "inconclusive", "pass")


def worst_verdict(verdicts: list[str]) -> str:
    if not verdicts:
        return "invalid"
    if any(v not in VALID_VERDICTS for v in verdicts):
        return "invalid"
    for v in VERDICT_PRIORITY:
        if v in verdicts:
            return v
    return "invalid"


def pct_delta(base: float | None, cur: float | None) -> float | None:
    if base is None or cur is None or base <= 0:
        return None
    return round((cur - base) / base * 100.0, 2)


def extract_regressed_metrics(gate: dict[str, Any]) -> list[str]:
    """Extract the exact gated metric names that triggered `regression` from
    upstream master_trace_gate.py JSON output.
    """
    regressed: list[str] = []
    if gate.get("rps_verdict") == "regression":
        regressed.append("ops_per_second")
    if gate.get("read_evicted_verdict") == "regression":
        regressed.append("read_evicted_pct")
    op_metrics = gate.get("op_metrics")
    if isinstance(op_metrics, dict):
        for op, info in op_metrics.items():
            if not isinstance(info, dict):
                continue
            # Strictly ignore advisory (non-gated) latency metrics.
            if info.get("gated") is not True:
                continue
            if info.get("p50_verdict") == "regression":
                regressed.append(f"{op}_p50")
            if info.get("p99_verdict") == "regression":
                regressed.append(f"{op}_p99")
    return sorted(set(regressed))


def resolve_confirmation(
    verdict1: str,
    gate1: dict[str, Any],
    verdict2: str,
    gate2: dict[str, Any],
) -> tuple[str, bool, list[str]]:
    """Combine initial A/B pass and confirmation pass into
    (final_verdict, confirmed_regression, shared_regressed_metrics).
    """
    if verdict2 == "invalid":
        return "invalid", False, []
    if verdict1 != "regression":
        return verdict1, False, []
    if verdict2 == "regression":
        m1 = set(extract_regressed_metrics(gate1))
        m2 = set(extract_regressed_metrics(gate2))
        shared = sorted(m1 & m2)
        if shared:
            return "regression", True, shared
        # Different metrics regressed across the two passes -> noisy host, not confirmed.
        return "inconclusive", False, []
    # Regression followed by pass or inconclusive -> conflicting, never silently mask as PASS.
    return "inconclusive", False, []


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_free_port_base(start_port: int, count: int = 2, metrics_offset: int = 1000) -> int:
    for candidate in range(start_port, 60000, max(count, 2)):
        ports = [candidate + i for i in range(count)] + [
            candidate + metrics_offset + i for i in range(count)
        ]
        if all(1 <= pt <= 65535 and _port_free(pt) for pt in ports):
            return candidate
    raise RuntimeError(f"Could not find {count} free port pairs starting at {start_port}")


def wait_for_low_load(max_load: float, max_wait_sec: int) -> bool:
    """Return True if host 1m load settled below max_load, False if timed out."""
    if max_load <= 0 or not hasattr(os, "getloadavg"):
        return True
    deadline = time.monotonic() + max_wait_sec
    while True:
        load1 = os.getloadavg()[0]
        if load1 <= max_load:
            return True
        if time.monotonic() >= deadline:
            print(
                f"[daily] warning: host 1m load is still {load1:.1f} (> {max_load}), proceeding anyway",
                flush=True,
            )
            return False
        print(
            f"[daily] host 1m load={load1:.1f} > {max_load}; waiting 30s for quieter host...",
            flush=True,
        )
        time.sleep(30)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(config_path: Path) -> dict[str, Any]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    override_spec = cfg.get("paths", {}).get("local_override_file")
    if override_spec:
        override_path = Path(os.path.expanduser(override_spec))
        if override_path.is_file():
            override_data = yaml.safe_load(override_path.read_text(encoding="utf-8")) or {}
            if isinstance(override_data, dict):
                cfg = _deep_merge(cfg, override_data)
    return cfg


def host_summary(cfg: dict[str, Any] | None = None) -> str:
    """Return a sanitized hardware summary (never leaks internal hostnames)."""
    label = (cfg or {}).get("host_label") or f"{platform.system()} {platform.machine()}"
    cpus = os.cpu_count() or 0
    mem_gib = 0.0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_gib = int(line.split()[1]) / (1024 * 1024)
                    break
    except OSError:
        pass
    cpu_model = platform.processor() or platform.machine()
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return f"{label} ({cpus} vCPU {cpu_model}, {mem_gib:.0f} GiB RAM)"


def _master_malloc_conf(bench_cfg: dict[str, Any] | None) -> str:
    raw = (bench_cfg or {}).get("master_malloc_conf")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("master_malloc_conf must be a string or null")
    return raw.strip()


def _parse_bracketed_token(text: str) -> str | None:
    m = re.search(r"\[([^\]]+)\]", text)
    return m.group(1).strip() if m else None


def host_memory_snapshot(
    master_numa_node: int | None = None,
    *,
    sys_root: Path = Path("/sys"),
    proc_root: Path = Path("/proc"),
) -> dict[str, Any]:
    """Collect a lightweight, sanitized host allocator/THP/NUMA snapshot."""
    snap: dict[str, Any] = {
        "jemalloc_version": None,
        "thp_enabled": None,
        "thp_defrag": None,
        "master_numa_node": int(master_numa_node) if master_numa_node is not None else None,
        "node_free_gib": None,
        "node_order9_plus_gib": None,
    }
    for cmd in (["pkg-config", "--modversion", "jemalloc"], ["jemalloc-config", "--version"]):
        if shutil.which(cmd[0]):
            try:
                cp = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                    env=sanitized_subprocess_env(),
                )
                if cp.returncode == 0 and cp.stdout.strip():
                    snap["jemalloc_version"] = cp.stdout.strip().splitlines()[0].strip()
                    break
            except (OSError, subprocess.SubprocessError):
                pass
    thp_dir = sys_root / "kernel" / "mm" / "transparent_hugepage"
    for key, fname in (("thp_enabled", "enabled"), ("thp_defrag", "defrag")):
        try:
            snap[key] = _parse_bracketed_token(
                (thp_dir / fname).read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            pass
    if master_numa_node is not None and int(master_numa_node) >= 0:
        node = int(master_numa_node)
        try:
            meminfo = (
                sys_root / "devices" / "system" / "node" / f"node{node}" / "meminfo"
            ).read_text(encoding="utf-8", errors="replace")
            for line in meminfo.splitlines():
                if "MemFree:" in line:
                    parts = line.split()
                    idx = parts.index("MemFree:")
                    if idx + 1 < len(parts):
                        snap["node_free_gib"] = round(int(parts[idx + 1]) / (1024 * 1024), 1)
                    break
        except (OSError, ValueError):
            pass
        try:
            try:
                page_size = int(os.sysconf("SC_PAGE_SIZE"))
            except (AttributeError, OSError, ValueError):
                page_size = 4096
            buddy = (proc_root / "buddyinfo").read_text(encoding="utf-8", errors="replace")
            prefix = f"Node {node},"
            found_zone = False
            total_bytes = 0
            for line in buddy.splitlines():
                if not line.startswith(prefix):
                    continue
                m_zone = re.search(r"\bzone\s+(Normal|Movable)\s+(.*)$", line)
                if not m_zone:
                    continue
                counts = [int(x) for x in m_zone.group(2).split()]
                total_bytes += sum(
                    cnt * (page_size << order)
                    for order, cnt in enumerate(counts)
                    if (page_size << order) >= 2 * 1024 * 1024
                )
                found_zone = True
            if found_zone:
                snap["node_order9_plus_gib"] = round(total_bytes / (1024**3), 1)
        except (OSError, ValueError):
            pass
    return snap


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically replace target file using same-directory temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _load_pending_notifications(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_pending_notifications(path: Path, items: list[dict[str, Any]]) -> None:
    if not items:
        path.unlink(missing_ok=True)
        return
    atomic_write_text(path, json.dumps(items, indent=2, ensure_ascii=False) + "\n")


def _replay_pending_notifications(
    path: Path,
    cfg: dict[str, Any],
    token: str,
) -> None:
    pending = _load_pending_notifications(path)
    if not pending:
        return
    remaining: list[dict[str, Any]] = []
    for item in pending:
        label = item.get("comment_key") or item.get("tracker_sha", "?")[:8]
        try:
            if item.get("ensure_pages"):
                ensure_github_pages(cfg["tracker"]["repo"], token)
            reg_alert_raw = item.get("regression_alert")
            reg_alert = tuple(reg_alert_raw) if isinstance(reg_alert_raw, list) and len(reg_alert_raw) == 2 else None
            pub = publish_to_upstream_issue(
                cfg=cfg,
                month_str=item["month_str"],
                tracking_body=item["tracking_body"],
                daily_comment=item["daily_comment"],
                token=token,
                regression_alert=reg_alert,
                target_repo_override=item.get("target_issue_repo"),
                date_str=item.get("comment_key") or item.get("date_str"),
                alert_marker=item.get("alert_marker"),
            )
            print(f"[daily] replayed pending notification for {label}: {json.dumps(pub)}", flush=True)
        except Exception as exc:
            print(f"[daily] warning: pending notification replay failed for {label} ({exc}); keeping queued", flush=True)
            remaining.append(item)
    _save_pending_notifications(path, remaining)


def upsert_history_atomic(
    history_path: Path, run_record: dict[str, Any]
) -> list[dict[str, Any]]:
    existing_all = load_history(history_path, max_points=10000)
    target_run_id = run_record.get("run_id")
    target_date = run_record.get("date")
    # Preserve distinct formal runs even on the same calendar date; only deduplicate
    # exact matching run_id (or legacy records lacking run_id by date).
    deduped: list[dict[str, Any]] = []
    replaced = False
    for prev in existing_all:
        same_run = bool(target_run_id and prev.get("run_id") == target_run_id)
        legacy_same_date = bool(
            not target_run_id and not prev.get("run_id") and target_date and prev.get("date") == target_date
        )
        if same_run or legacy_same_date:
            if not replaced:
                deduped.append(run_record)
                replaced = True
            continue
        deduped.append(prev)
    if not replaced:
        deduped.append(run_record)
    payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in deduped) + "\n"
    atomic_write_text(history_path, payload)
    return deduped[-365:]


def ensure_sampler_built(repo_root: Path) -> Path | None:
    src = repo_root / "profiler" / "stack_sampler.cpp"
    so = repo_root / "profiler" / "libstack_sampler.so"
    if not src.is_file():
        return None
    if so.is_file() and so.stat().st_mtime >= src.stat().st_mtime:
        return so
    print("[profiler] compiling libstack_sampler.so ...", flush=True)
    proc = subprocess.run(
        [
            "g++",
            "-O2",
            "-shared",
            "-fPIC",
            "-fno-omit-frame-pointer",
            "-pthread",
            str(src),
            "-o",
            str(so),
            "-ldl",
        ],
        env=sanitized_subprocess_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        print(f"[profiler] warning: failed to build libstack_sampler.so:\n{proc.stderr}", flush=True)
        return None
    return so


def _read_git_blob_bytes(repo_root: Path, rev: str, rel_path: str) -> bytes | None:
    """Read committed blob `rev:rel_path` fail-closed.
    Returns None ONLY when `git ls-tree` proves `rel_path` does not exist in `rev`.
    Raises RuntimeError on any git failure (e.g., exit code 128).
    """
    ls_proc = subprocess.run(
        ["git", "ls-tree", "--name-only", rev, "--", rel_path],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if ls_proc.returncode != 0:
        raise RuntimeError(
            f"git ls-tree {rev} -- {rel_path} failed ({ls_proc.returncode}): {ls_proc.stderr.strip()}"
        )
    if not ls_proc.stdout.strip():
        return None
    show_proc = subprocess.run(
        ["git", "show", f"{rev}:{rel_path}"],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if show_proc.returncode != 0:
        raise RuntimeError(
            f"git show {rev}:{rel_path} failed ({show_proc.returncode}): "
            f"{show_proc.stderr.decode('utf-8', errors='replace').strip()}"
        )
    return show_proc.stdout


def _make_exec_wrapper(
    binary: Path,
    numa_node: int | None,
    wrapper_dir: Path,
    label: str,
    pid_file: Path | None = None,
    lock_file: Path | None = None,
    env_overrides: dict[str, str] | None = None,
) -> Path:
    clean_env: dict[str, str] = {}
    if env_overrides:
        for k, v in env_overrides.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
                raise ValueError(f"Invalid environment variable name: {k!r}")
            clean_env[k] = str(v)
    numactl = shutil.which("numactl")
    use_numa = bool(numactl and numa_node is not None)
    if not use_numa and pid_file is None and not clean_env:
        return binary
    node = 0
    if use_numa:
        assert numa_node is not None
        node = int(numa_node)
        if node < 0:
            raise ValueError(f"NUMA node must be non-negative, got {node}")
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"-numa{node}" if use_numa else ""
    wrapper = wrapper_dir / f"{label}{suffix}.sh"

    if pid_file is not None:
        assert lock_file is not None
        # Mutual-exclusion handshake in Python holding LOCK_EX through os.execv (O_CLOEXEC):
        # 1) Open pre-created lock_file with O_CLOEXEC (non-inheritable) and acquire LOCK_EX.
        # 2) Verify lock_file byte 0 == '1' (cleanup revokes via ftruncate(0) + in-place '0'
        #    while holding LOCK_EX — works even on ENOSPC or read-only parent directory!).
        #    If byte 0 != '1' or lock_file cannot be read, abort exit 125 (fail-closed).
        # 3) Write + fsync os.getpid() into pid_file; abort on any error before exec.
        # 4) Call os.execv INSIDE the locked scope so LOCK_EX stays held until the kernel
        #    atomically closes the CLOEXEC fd on successful exec into target binary.
        target_exe = numactl if use_numa else str(binary)
        assert target_exe is not None
        prefix_args = (
            [f"--cpunodebind={node}", f"--membind={node}", str(binary)] if use_numa else []
        )
        wrapper_py = wrapper_dir / f"{label}{suffix}.py"
        wrapper_py.write_text(
            "import fcntl, os, sys\n"
            "from pathlib import Path\n"
            f"lock_path = Path({str(lock_file)!r})\n"
            f"pid_path = Path({str(pid_file)!r})\n"
            "st = ''\n"
            "try:\n"
            "    raw = Path('/proc/self/stat').read_text(encoding='utf-8', errors='replace')\n"
            "    rp = raw.rfind(')')\n"
            "    if rp >= 0:\n"
            "        flds = raw[rp + 1:].split()\n"
            "        if len(flds) > 19:\n"
            "            st = flds[19]\n"
            "except OSError:\n"
            "    pass\n"
            "with open(lock_path, 'r+', encoding='utf-8') as lf:\n"
            "    os.set_inheritable(lf.fileno(), False)\n"
            "    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)\n"
            "    lf.seek(0)\n"
            "    if lf.read(1) != '1':\n"
            "        sys.exit(125)\n"
            "    with open(pid_path, 'a', encoding='utf-8') as pf:\n"
            "        pf.write(f'{os.getpid()} {st}\\n' if st else f'{os.getpid()}\\n')\n"
            "        pf.flush()\n"
            "        os.fsync(pf.fileno())\n"
            + (f"    os.environ.update({clean_env!r})\n" if clean_env else "")
            + f"    os.execv({target_exe!r}, [{target_exe!r}, *{prefix_args!r}, *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        # Short /bin/sh trampoline avoids OS shebang path-length limits while preserving PID via exec.
        wrapper.write_text(
            f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(wrapper_py))} \"$@\"\n",
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        return wrapper

    export_lines = "".join(f"export {k}={shlex.quote(v)}\n" for k, v in clean_env.items())
    if use_numa:
        assert numactl is not None
        exec_prefix = f"{shlex.quote(numactl)} --cpunodebind={node} --membind={node} "
    else:
        exec_prefix = ""
    wrapper.write_text(
        f"#!/bin/sh\n{export_lines}exec {exec_prefix}"
        f"{shlex.quote(str(binary))} \"$@\"\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _proc_state_and_starttime(pid: int) -> tuple[str, str | None]:
    """Return (state, starttime) in a single /proc/<pid>/stat read where state is
    'alive', 'zombie', or 'gone'. `starttime` (field 22) is kernel-immutable across
    execve (including numactl second-exec) and eliminates transient empty-cmdline races.
    """
    if Path("/proc").is_dir():
        stat_path = Path(f"/proc/{pid}/stat")
        try:
            raw = stat_path.read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, ProcessLookupError):
            return "gone", None
        except OSError:
            return ("alive" if _pid_alive(pid) else "gone"), None
        rparen = raw.rfind(")")
        if rparen >= 0:
            fields = raw[rparen + 1 :].split()
            st = fields[19] if len(fields) > 19 else None
            if fields and fields[0] == "Z":
                return "zombie", st
            return "alive", st
        return "alive", None
    return ("alive" if _pid_alive(pid) else "gone"), None


def _pgrp_alive(pgid: int) -> bool:
    """Return True if ANY process in process group `pgid` is still alive."""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _pid_matches_expected(pid: int, expected_names: set[str]) -> bool:
    """Guard against PID reuse before signalling tracked master process groups.
    Includes exact per-run wrapper paths so pre-exec wrapper shells/scripts match too.
    """
    proc_cmd = Path(f"/proc/{pid}/cmdline")
    if proc_cmd.exists():
        try:
            raw = proc_cmd.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
        except OSError:
            return False
        if not raw.strip():
            return False
        return any(name in raw for name in expected_names)
    # Non-Linux fallback (e.g., macOS unit tests): master is spawned in its own session (PGID == PID).
    try:
        return os.getpgid(pid) == pid
    except OSError:
        return False


def _signal_pgrp_or_pid(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


@contextlib.contextmanager
def _defer_termination_signals() -> Iterator[list[int]]:
    """Atomically swap SIGINT/SIGTERM handlers under pthread_sigmask so signals
    cannot slip through during installation or teardown. Any signal arriving
    during cleanup is recorded in `received` (escalating grace waits to SIGKILL)
    and delivered after cleanup finishes.
    """
    received: list[int] = []
    if threading.current_thread() is not threading.main_thread():
        yield received
        return
    sigs = {signal.SIGINT, signal.SIGTERM}
    has_mask = hasattr(signal, "pthread_sigmask")
    if has_mask:
        signal.pthread_sigmask(signal.SIG_BLOCK, sigs)
    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)

    def _record(signum: int, _frame: Any) -> None:
        received.append(signum)

    try:
        signal.signal(signal.SIGINT, _record)
        signal.signal(signal.SIGTERM, _record)
    finally:
        if has_mask:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, sigs)

    try:
        yield received
    finally:
        if has_mask:
            signal.pthread_sigmask(signal.SIG_BLOCK, sigs)
        try:
            signal.signal(signal.SIGINT, prev_int)
            signal.signal(signal.SIGTERM, prev_term)
        finally:
            if has_mask:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, sigs)


def _terminate_process_group(
    proc: subprocess.Popen[Any],
    grace_sec: float,
    deferred_signals: list[int] | None = None,
    escalate_after_count: int = 0,
) -> None:
    """Terminate the ENTIRE runner process group cleanly (checking both leader
    and `_pgrp_alive`), escalating to SIGKILL if any member survives the grace
    window or if an additional signal arrives mid-cleanup.
    """
    if proc.poll() is not None and not _pgrp_alive(proc.pid):
        return
    _signal_pgrp_or_pid(proc.pid, signal.SIGTERM)
    deadline = time.monotonic() + max(0.0, grace_sec)
    while (proc.poll() is None or _pgrp_alive(proc.pid)) and time.monotonic() < deadline:
        if deferred_signals is not None and len(deferred_signals) > escalate_after_count:
            break
        remaining = min(0.15, max(0.02, deadline - time.monotonic()))
        try:
            if proc.poll() is None:
                proc.wait(timeout=remaining)
            else:
                time.sleep(remaining)
        except subprocess.TimeoutExpired:
            continue
        except BaseException:
            break

    if proc.poll() is None or _pgrp_alive(proc.pid):
        _signal_pgrp_or_pid(proc.pid, signal.SIGKILL)
        kill_deadline = time.monotonic() + 30.0
        while (proc.poll() is None or _pgrp_alive(proc.pid)) and time.monotonic() < kill_deadline:
            try:
                if proc.poll() is None:
                    proc.wait(timeout=0.1)
                else:
                    time.sleep(0.05)
            except subprocess.TimeoutExpired:
                continue
            except BaseException:
                _signal_pgrp_or_pid(proc.pid, signal.SIGKILL)
                continue


def _read_pid_file(pid_file: Path) -> list[tuple[int, str | None]]:
    if not pid_file.is_file():
        return []
    entries: list[tuple[int, str | None]] = []
    seen: set[tuple[int, str | None]] = set()
    for line in pid_file.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        starttime = parts[1] if len(parts) >= 2 else None
        key = (pid, starttime)
        if pid > 1 and key not in seen:
            seen.add(key)
            entries.append(key)
    return entries


def _entry_matches_for_signal(
    pid: int, expected_starttime: str | None, expected_names: set[str]
) -> bool:
    """Verify process-group identity safely before sending SIGTERM or SIGKILL.
    Rejects mismatched Linux `starttime` for BOTH `alive` and `zombie` leaders so
    a recycled PID (even if currently zombie) is never signaled.
    """
    state, cur_starttime = _proc_state_and_starttime(pid)
    if state in ("alive", "zombie"):
        if expected_starttime is not None and cur_starttime is not None:
            if cur_starttime != expected_starttime:
                return False
            return True if state == "alive" else _pgrp_alive(pid)
        if state == "alive":
            if _pid_matches_expected(pid, expected_names):
                return True
            state, cur_starttime = _proc_state_and_starttime(pid)
            if state == "zombie":
                if (
                    expected_starttime is not None
                    and cur_starttime is not None
                    and cur_starttime != expected_starttime
                ):
                    return False
                return _pgrp_alive(pid)
            if state == "gone":
                return _pgrp_alive(pid)
            return False
        return _pgrp_alive(pid)
    return _pgrp_alive(pid)


def _reap_tracked_masters(
    pid_file: Path,
    lock_file: Path,
    expected_names: set[str],
    grace_sec: float = 5.0,
    deferred_signals: list[int] | None = None,
    escalate_after_count: int = 0,
) -> None:
    """Acquire the mutual-exclusion lock on `lock_file`, revoke launch permission
    in-place via ftruncate(0) (works even under ENOSPC or read-only parent dir)
    so no late-starting wrapper can ever `exec` a master after cleanup starts,
    and reap every registered master process group using immutable kernel
    `starttime` identity (re-checked before both SIGTERM and SIGKILL).
    """
    registered_entries: list[tuple[int, str | None]] = []
    try:
        with open(lock_file, "r+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                lf.seek(0)
                lf.truncate(0)
                lf.flush()
                os.fsync(lf.fileno())
            except OSError:
                # Fallback: unlink lock_file so wrapper open('r+') fails closed too.
                try:
                    lock_file.unlink(missing_ok=True)
                except OSError:
                    pass
            registered_entries = _read_pid_file(pid_file)
    except OSError:
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass
        registered_entries = _read_pid_file(pid_file)

    live: list[tuple[int, str | None]] = [
        (pid, st)
        for pid, st in registered_entries
        if _entry_matches_for_signal(pid, st, expected_names)
    ]

    if not live:
        return

    for pgid, _ in live:
        _signal_pgrp_or_pid(pgid, signal.SIGTERM)

    deadline = time.monotonic() + max(0.0, grace_sec)
    while live and time.monotonic() < deadline:
        if deferred_signals is not None and len(deferred_signals) > escalate_after_count:
            break
        live = [
            (pgid, st)
            for pgid, st in live
            if _pgrp_alive(pgid) and _entry_matches_for_signal(pgid, st, expected_names)
        ]
        if not live:
            return
        try:
            time.sleep(0.05)
        except BaseException:
            break

    # Re-verify identity before escalating to SIGKILL to protect against PID reuse during grace wait.
    live = [
        (pgid, st)
        for pgid, st in live
        if _pgrp_alive(pgid) and _entry_matches_for_signal(pgid, st, expected_names)
    ]
    for pgid, _ in live:
        _signal_pgrp_or_pid(pgid, signal.SIGKILL)
    kill_deadline = time.monotonic() + 30.0
    while (
        any(_pgrp_alive(pgid) and _entry_matches_for_signal(pgid, st, expected_names) for pgid, st in live)
        and time.monotonic() < kill_deadline
    ):
        time.sleep(0.05)


def run_ab_profile(
    base_art: BuildArtifact,
    head_art: BuildArtifact,
    profile_cfg: dict[str, Any],
    bench_cfg: dict[str, Any],
    out_dir: Path,
    base_port: int,
    runs_override: int | None = None,
    runner_timeout: int | None = None,
    speed_override: int | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Run upstream master_trace_runner.py for one profile and strictly validate
    verdict enum and exit-code parity. Holds continuous signal protection across
    launch, wait, and unified finally cleanup so neither timeout nor interrupt
    at any instruction can leak runner or independent-session master processes.
    """
    eff_runner_timeout = (
        runner_timeout
        if runner_timeout is not None
        else int(bench_cfg.get("runner_timeout_sec", 14400))
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    gate_path = out_dir / "gate.json"
    gate_path.unlink(missing_ok=True)
    master_pid_file = out_dir / "tracked_masters.pids"
    master_lock_file = out_dir / "tracked_masters.lock"
    master_pid_file.unlink(missing_ok=True)
    # Pre-create lock_file with byte '1' (launch allowed). Cleanup revokes in-place
    # via ftruncate(0) while holding LOCK_EX (needs no disk block or dir write perms).
    master_lock_file.write_text("1", encoding="utf-8")
    runs = runs_override if runs_override is not None else int(bench_cfg["runs"])

    wrap_dir = out_dir / "numa-wrappers"
    m_numa = bench_cfg.get("master_numa_node")
    b_numa = bench_cfg.get("bench_numa_node")
    assert head_art.bench_bin is not None
    mconf = _master_malloc_conf(bench_cfg)
    master_env = {"MALLOC_CONF": mconf} if mconf else None
    base_master = _make_exec_wrapper(
        base_art.master_bin,
        m_numa,
        wrap_dir,
        "base-master",
        pid_file=master_pid_file,
        lock_file=master_lock_file,
        env_overrides=master_env,
    )
    cur_master = _make_exec_wrapper(
        head_art.master_bin,
        m_numa,
        wrap_dir,
        "cur-master",
        pid_file=master_pid_file,
        lock_file=master_lock_file,
        env_overrides=master_env,
    )
    bench_exe = _make_exec_wrapper(head_art.bench_bin, b_numa, wrap_dir, "bench")
    expected_master_names = {
        base_art.master_bin.name,
        head_art.master_bin.name,
        str(base_master),
        str(cur_master),
        str(base_master.with_suffix(".py")),
        str(cur_master.with_suffix(".py")),
        "numactl",
    }

    eff_speed = int(speed_override) if speed_override is not None else int(bench_cfg["speed"])
    raw_stop_timeout = bench_cfg.get("stop_timeout_sec", 3)
    if isinstance(raw_stop_timeout, bool):
        raise ValueError("stop_timeout_sec must be a positive finite number")
    stop_timeout = float(raw_stop_timeout)
    if not math.isfinite(stop_timeout) or stop_timeout <= 0:
        raise ValueError("stop_timeout_sec must be a positive finite number")
    cmd = [
        sys.executable,
        str(head_art.runner_script),
        f"--base-master={base_master}",
        f"--current-master={cur_master}",
        f"--bench={bench_exe}",
        f"--gate={head_art.gate_script}",
        f"--profile-dir={head_art.profile_dir}",
        f"--result-dir={out_dir}",
        f"--model={profile_cfg['name']}",
        f"--seed={bench_cfg['seed']}",
        f"--amplify={profile_cfg['amplify']}",
        f"--speed={eff_speed}",
        f"--clone-spread-us={bench_cfg['clone_spread_us']}",
        f"--segment-bytes={profile_cfg['segment_bytes']}",
        f"--rpc-timeout-ms={bench_cfg['rpc_timeout_ms']}",
        f"--rpc-threads={bench_cfg['rpc_threads']}",
        f"--eviction-worker-threads={bench_cfg['eviction_worker_threads']}",
        f"--eviction-high-watermark-ratio={profile_cfg['eviction_high_watermark_ratio']}",
        f"--runs={runs}",
        f"--base-port={base_port}",
        f"--current-port={base_port + 1}",
        f"--base-metrics-port={base_port + 1000}",
        f"--current-metrics-port={base_port + 1001}",
        f"--stop-timeout={stop_timeout:g}",
        f"--bench-timeout={int(bench_cfg.get('bench_timeout_sec', 3600))}",
        "--allow-eviction" if profile_cfg["allow_eviction"] else "--no-allow-eviction",
    ]
    print(
        f"[bench] A/B {profile_cfg['name']} (amplify={profile_cfg['amplify']}, speed={eff_speed}, runs={runs}, ports={base_port}/{base_port+1})",
        flush=True,
    )

    # Single unbroken signal-deferral scope covering Popen(), wait loop, and finally cleanup.
    proc: subprocess.Popen[Any] | None = None
    timed_out = False
    with _defer_termination_signals() as deferred:
        try:
            proc = subprocess.Popen(
                cmd,
                env=sanitized_subprocess_env(),
                start_new_session=True,
            )
            deadline = time.monotonic() + max(0.0, float(eff_runner_timeout))
            while not deferred:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    break
                try:
                    proc.wait(timeout=min(0.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            sig_count_at_cleanup = len(deferred)
            runner_grace = 45.0 if timed_out else (15.0 if sig_count_at_cleanup > 0 else 2.0)
            master_grace = 5.0 if (timed_out or sig_count_at_cleanup > 0) else 2.0
            if proc is not None:
                _terminate_process_group(
                    proc,
                    grace_sec=runner_grace,
                    deferred_signals=deferred,
                    escalate_after_count=sig_count_at_cleanup,
                )
            _reap_tracked_masters(
                master_pid_file,
                master_lock_file,
                expected_master_names,
                grace_sec=master_grace,
                deferred_signals=deferred,
                escalate_after_count=sig_count_at_cleanup,
            )

    if signal.SIGTERM in deferred:
        raise SystemExit(143)
    if signal.SIGINT in deferred:
        raise KeyboardInterrupt
    if timed_out or proc is None:
        return "invalid", {}, {}, {}
    baseline = (
        json.loads((out_dir / "baseline.json").read_text(encoding="utf-8"))
        if (out_dir / "baseline.json").is_file()
        else {}
    )
    current = (
        json.loads((out_dir / "current.json").read_text(encoding="utf-8"))
        if (out_dir / "current.json").is_file()
        else {}
    )
    gate = (
        json.loads(gate_path.read_text(encoding="utf-8"))
        if gate_path.is_file()
        else {}
    )
    raw_verdict = gate.get("verdict")
    if (
        raw_verdict not in VALID_VERDICTS
        or VERDICT_EXIT_MAP.get(raw_verdict) != proc.returncode
        or not baseline
        or not current
    ):
        return "invalid", baseline, current, gate
    return str(raw_verdict), baseline, current, gate


def _lat_ms(rep: dict[str, Any], op: str, pct: str) -> float | None:
    ops_count = rep.get(f"{op}_ops")
    if isinstance(ops_count, (int, float)) and not isinstance(ops_count, bool) and ops_count <= 0:
        return None
    raw = (rep.get(f"{op}_latency_us") or {}).get(pct)
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val < 0:
        return None
    return round(val / 1000.0, 3)


def compute_orthogonal_speed(
    target_ops_per_sec: float,
    amplify: int,
    ops_per_clone_per_speed: float,
) -> int:
    """Estimate the replay multiplier. Only an explicit zero selects Max."""
    if not math.isfinite(target_ops_per_sec) or target_ops_per_sec < 0:
        raise ValueError("target_ops_per_sec must be finite and nonnegative")
    if amplify <= 0 or not math.isfinite(ops_per_clone_per_speed) or ops_per_clone_per_speed <= 0:
        raise ValueError("amplify and ops_per_clone_per_speed must be positive")
    if target_ops_per_sec == 0:
        return 0
    return max(1, int(round(target_ops_per_sec / (amplify * ops_per_clone_per_speed))))


def run_timelines(builder, head_sha: str, bench_cfg: dict, work_dir: Path, base_port: int) -> dict:
    """Keep probe binaries and measurements out of all gate and profiling runs."""
    names = bench_cfg.get("timeline_profiles", [])
    if not names:
        return {}
    profiles = {p["name"]: p for p in bench_cfg["profiles"]}
    if not isinstance(names, list) or any(
        not isinstance(n, str) or n not in profiles or Path(n).name != n or n in ("", ".", "..")
        for n in names
    ):
        raise ValueError("timeline_profiles must list existing benchmark profile names")
    timelines = {}
    try:
        art = builder.ensure_built(head_sha, timeline=True)
    except Exception as exc:
        print(f"[timeline] diagnostic build unavailable: {exc}", flush=True)
        return {name: {"status": "build_failed"} for name in names}
    for name in names:
        try:
            port = pick_free_port_base(base_port, count=1, metrics_offset=1000)
            result = run_observed_pass(
                master_bin=art.master_bin, bench_bin=art.bench_bin, profile_dir=art.profile_dir,
                profile_cfg=profiles[name], bench_cfg=bench_cfg, out_dir=work_dir / name,
                rpc_port=port, metrics_port=port + 1000, timeline=True,
            )
            timelines[name] = {"status": "ok", "fingerprint": art.fingerprint, **result["timeline"]}
        except Exception as exc:
            print(f"[timeline] {name} unavailable: {exc}", flush=True)
            timelines[name] = {"status": "replay_failed"}
    return timelines


def _valid_samples(values: Any, runs: int) -> bool:
    return (
        isinstance(values, list) and len(values) == runs
        and all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in values)
    )


def _paired_p99(base: dict, cur: dict, runs: int) -> dict[str, Any]:
    """Pair by runner index. Each observation is one run, never one RPC."""
    # Two-sided Student t(0.975, runs - 1), rounded up. The runner requires
    # odd counts. For larger samples use the conservative 10-df bound.
    critical = {3: 4.302653, 5: 2.776446, 7: 2.446912, 9: 2.306005, 11: 2.228139}
    result = {}
    for op in ("put", "get"):
        key = f"runs_{op}_p99_us"
        a, b = base.get(key), cur.get(key)
        if not (_valid_samples(a, runs) and _valid_samples(b, runs)):
            continue
        changes = [100 * (y - x) / x for x, y in zip(a, b)]
        result[op] = {"changes_pct": changes}
        if runs < 3 or runs % 2 == 0:
            continue
        mean = statistics.mean(changes)
        margin = critical[min(runs, 11)] * statistics.stdev(changes) / math.sqrt(runs)
        # A constant sample gives no estimate of run-to-run noise.
        if margin > 0:
            result[op].update(mean_pct=mean, ci95_pct=[mean - margin, mean + margin])
    return result


def run_latency_2d_matrix(
    base_art: BuildArtifact,
    head_art: BuildArtifact,
    bench_cfg: dict[str, Any],
    base_short: str,
    head_short: str,
    work_dir: Path,
    base_port: int,
    existing_profile_summaries: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Run an orthogonal 2D Latency Matrix (Key Scale x Target Offered Load).
    Reuses an already-completed main-gate summary for any exact matching
    (profile, amplify, speed=0) cell so the 2D matrix and main table stay 100% consistent.
    """
    lat_cfg = bench_cfg.get("latency_2d") or {}
    if not lat_cfg.get("enabled", False):
        return None
    scales_cfg = list(lat_cfg.get("scales") or [])
    loads_cfg = list(lat_cfg.get("loads") or [])
    if not scales_cfg or not loads_cfg:
        return None

    profile_name = str(lat_cfg.get("profile", "fast25-toolagent"))
    runs = lat_cfg.get("runs", 3)
    if type(runs) is not int or runs < 1 or runs % 2 == 0:
        raise ValueError("latency_2d.runs must be a positive odd integer")
    ops_per_clone_per_speed = float(lat_cfg["ops_per_clone_per_speed"])
    tolerance = float(lat_cfg.get("target_tolerance_pct", 5.0))
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("target_tolerance_pct must be finite and nonnegative")
    existing = (existing_profile_summaries or {}).get(profile_name)

    cells: list[dict[str, Any]] = []
    valid_load_labels = {str(ld["label"]) for ld in loads_cfg}
    scale_allowed_loads: dict[str, set[str] | None] = {}
    scale_loads_summary: dict[str, list[str]] = {}
    for sc in scales_cfg:
        slabel = str(sc["label"])
        allowed_loads: set[str] | None = None
        if "loads" in sc:
            raw_loads = sc["loads"]
            if (
                not isinstance(raw_loads, list)
                or not raw_loads
                or any(not isinstance(x, str) or not x.strip() for x in raw_loads)
            ):
                raise ValueError(f"latency_2d scale {slabel!r} 'loads' must be a non-empty list of strings")
            unknown = sorted(set(raw_loads) - valid_load_labels)
            if unknown:
                raise ValueError(
                    f"latency_2d scale {slabel!r} lists unknown load label(s): {unknown} "
                    f"(valid: {sorted(valid_load_labels)})"
                )
            allowed_loads = set(raw_loads)
        scale_allowed_loads[slabel] = allowed_loads
        scale_loads_summary[slabel] = [
            str(ld["label"]) for ld in loads_cfg if allowed_loads is None or str(ld["label"]) in allowed_loads
        ]

    port_cursor = base_port

    for sc in scales_cfg:
        slabel = str(sc["label"])
        amp = int(sc["amplify"])
        pcfg = {
            "name": profile_name,
            "amplify": amp,
            "segment_bytes": int(sc["segment_bytes"]),
            "eviction_high_watermark_ratio": float(sc["eviction_high_watermark_ratio"]),
            "allow_eviction": bool(sc.get("allow_eviction", True)),
        }
        allowed_loads = scale_allowed_loads[slabel]
        for ld in loads_cfg:
            llabel = str(ld["label"])
            target_ops = float(ld["target_ops_per_sec"])
            spd = compute_orthogonal_speed(target_ops, amp, ops_per_clone_per_speed)
            if allowed_loads is not None and llabel not in allowed_loads:
                cells.append(
                    {
                        "scale_label": slabel,
                        "amplify": amp,
                        "load_label": llabel,
                        "target_ops_per_sec": int(target_ops),
                        "speed": spd,
                        "status": "skipped",
                    }
                )
                continue

            if (
                spd == 0
                and int(bench_cfg.get("speed", 0)) == 0
                and existing
                and existing.get("runs") == runs
                and existing.get("segment_bytes") == pcfg["segment_bytes"]
                and existing.get("eviction_high_watermark_ratio") == pcfg["eviction_high_watermark_ratio"]
                and int(existing.get("amplify", -1)) == amp
                and bool(existing.get("allow_eviction", True)) == pcfg["allow_eviction"]
            ):
                print(
                    f"[2d] reusing main A/B gate result for ({slabel}, {llabel}, speed=0)",
                    flush=True,
                )
                gs = existing.get("gate_summary") or {}
                b_runs = gs.get("runs_ops_base")
                c_runs = gs.get("runs_ops_cur")
                ev_verdict = gs.get("read_evicted_verdict")
                comparable = ev_verdict in (None, "pass")
                base_op_samples = dict(existing.get("base_op_samples") or {})
                if existing.get("op_samples") is not None:
                    cur_op_samples = dict(existing["op_samples"])
                else:
                    op_metrics = gs.get("op_metrics") or {}
                    cur_op_samples = {
                        op: int(op_metrics[op]["samples"])
                        for op in ("put", "get")
                        if isinstance((op_metrics.get(op) or {}).get("samples"), (int, float))
                        and not isinstance((op_metrics.get(op) or {}).get("samples"), bool)
                    }
                cells.append(
                    {
                        "scale_label": slabel,
                        "amplify": amp,
                        "load_label": llabel,
                        "target_ops_per_sec": int(target_ops),
                        "speed": 0,
                        "status": "ok",
                        "reused_main_gate": True,
                        "comparable": comparable,
                        "read_evicted_verdict": ev_verdict,
                        "base_op_samples": base_op_samples,
                        "op_samples": cur_op_samples,
                        "paired_p99": existing.get("paired_p99", {}),
                        "off_target": False,
                        "worst_target_error_pct": None,
                        "worst_target_error_side": None,
                        "base_target_error_pct": None,
                        "cur_target_error_pct": None,
                        "base_missed_deadlines": None,
                        "cur_missed_deadlines": None,
                        "base_runs_ops_per_sec": [round(float(r), 2) for r in b_runs] if isinstance(b_runs, list) else [],
                        "cur_runs_ops_per_sec": [round(float(r), 2) for r in c_runs] if isinstance(c_runs, list) else [],
                        "base_ops_per_sec": existing.get("base_ops_per_sec"),
                        "cur_ops_per_sec": existing.get("cur_ops_per_sec"),
                        "base_keys_per_sec": existing.get("base_keys_per_sec"),
                        "cur_keys_per_sec": existing.get("cur_keys_per_sec"),
                        "base_put_p50_ms": existing.get("base_put_p50_ms"),
                        "cur_put_p50_ms": existing.get("cur_put_p50_ms"),
                        "base_put_p99_ms": existing.get("base_put_p99_ms"),
                        "cur_put_p99_ms": existing.get("cur_put_p99_ms"),
                        "put_p99_delta_pct": existing.get("put_p99_delta_pct"),
                        "base_get_p50_ms": existing.get("base_get_p50_ms"),
                        "cur_get_p50_ms": existing.get("cur_get_p50_ms"),
                        "base_get_p99_ms": existing.get("base_get_p99_ms"),
                        "cur_get_p99_ms": existing.get("cur_get_p99_ms"),
                        "get_p99_delta_pct": existing.get("get_p99_delta_pct"),
                        "base_exist_p99_ms": existing.get("base_exist_p99_ms"),
                        "cur_exist_p99_ms": existing.get("cur_exist_p99_ms"),
                    }
                )
                continue

            c_port = pick_free_port_base(port_cursor, count=2, metrics_offset=1000)
            port_cursor = c_port + 4
            cell_dir = work_dir / f"{slabel}_{llabel}_spd{spd}"
            print(
                f"[2d] running cell ({slabel}, target={llabel}, amplify={amp}, speed={spd}, runs={runs})...",
                flush=True,
            )
            try:
                verdict, b_json, c_json, gate_json = run_ab_profile(
                    base_art=base_art,
                    head_art=head_art,
                    profile_cfg=pcfg,
                    bench_cfg=bench_cfg,
                    out_dir=cell_dir,
                    base_port=c_port,
                    runs_override=runs,
                    speed_override=spd,
                )
            except Exception as exc:
                print(f"[2d] warning: cell ({slabel}, {llabel}) failed: {exc}", flush=True)
                verdict, b_json, c_json, gate_json = "invalid", {}, {}, {}

            if verdict == "invalid" or not all(
                result and result.get("runs", 1) == runs
                and _valid_samples(result.get("runs_ops_per_second", [result.get("ops_per_second")]), runs)
                and isinstance(result.get("ops_per_second"), (int, float))
                and math.isfinite(result["ops_per_second"]) and result["ops_per_second"] > 0
                for result in (b_json, c_json)
            ):
                print(
                    f"[2d] warning: cell ({slabel}, {llabel}) returned INVALID; marking N/A",
                    flush=True,
                )
                cells.append(
                    {
                        "scale_label": slabel,
                        "amplify": amp,
                        "load_label": llabel,
                        "target_ops_per_sec": int(target_ops),
                        "speed": spd,
                        "status": "invalid",
                    }
                )
                continue

            # Match the main gate. The runner aggregates attempted ops/s across
            # runs, while completed_ops_per_second can come from a single run.
            b_ops = float(b_json["ops_per_second"])
            c_ops = float(c_json["ops_per_second"])
            b_rates = [float(r) for r in b_json.get("runs_ops_per_second", [b_ops])]
            c_rates = [float(r) for r in c_json.get("runs_ops_per_second", [c_ops])]
            candidates = [("base", r) for r in b_rates] + [("cur", r) for r in c_rates]
            worst_side, worst = max(candidates, key=lambda item: abs(item[1] - target_ops))
            off_target = target_ops > 0 and abs(worst - target_ops) * 100 > tolerance * target_ops
            if off_target:
                print(
                    f"[2d] off target ({slabel}, {llabel}): {b_ops:.0f} → {c_ops:.0f} ops/s "
                    f"(worst {worst_side}={worst:.0f})",
                    flush=True,
                )
            b_keys = float(b_json.get("keys_per_second", 0.0))
            c_keys = float(c_json.get("keys_per_second", 0.0))
            b_put50, c_put50 = _lat_ms(b_json, "put", "p50"), _lat_ms(c_json, "put", "p50")
            b_put99, c_put99 = _lat_ms(b_json, "put", "p99"), _lat_ms(c_json, "put", "p99")
            b_get50, c_get50 = _lat_ms(b_json, "get", "p50"), _lat_ms(c_json, "get", "p50")
            b_get99, c_get99 = _lat_ms(b_json, "get", "p99"), _lat_ms(c_json, "get", "p99")
            b_ex99, c_ex99 = _lat_ms(b_json, "exist", "p99"), _lat_ms(c_json, "exist", "p99")
            ev_verdict = gate_json.get("read_evicted_verdict")
            comparable = ev_verdict in (None, "pass")
            base_op_samples = {
                op: int(b_json[f"{op}_ops"])
                for op in ("put", "get")
                if isinstance(b_json.get(f"{op}_ops"), (int, float)) and not isinstance(b_json.get(f"{op}_ops"), bool)
            }
            cur_op_samples = {
                op: int(c_json[f"{op}_ops"])
                for op in ("put", "get")
                if isinstance(c_json.get(f"{op}_ops"), (int, float)) and not isinstance(c_json.get(f"{op}_ops"), bool)
            }
            cells.append(
                {
                    "scale_label": slabel,
                    "amplify": amp,
                    "load_label": llabel,
                    "target_ops_per_sec": int(target_ops),
                    "speed": spd,
                    "status": "ok",
                    "reused_main_gate": False,
                    "comparable": comparable,
                    "read_evicted_verdict": ev_verdict,
                    "base_op_samples": base_op_samples,
                    "op_samples": cur_op_samples,
                    "paired_p99": _paired_p99(b_json, c_json, runs),
                    "off_target": off_target,
                    "worst_target_error_pct": pct_delta(target_ops, worst),
                    "worst_target_error_side": worst_side if target_ops > 0 else None,
                    "base_target_error_pct": pct_delta(target_ops, b_ops),
                    "cur_target_error_pct": pct_delta(target_ops, c_ops),
                    "base_missed_deadlines": b_json.get("missed_deadlines"),
                    "cur_missed_deadlines": c_json.get("missed_deadlines"),
                    "base_runs_ops_per_sec": [round(r, 2) for r in b_rates],
                    "cur_runs_ops_per_sec": [round(r, 2) for r in c_rates],
                    "base_ops_per_sec": round(b_ops, 2),
                    "cur_ops_per_sec": round(c_ops, 2),
                    "base_keys_per_sec": round(b_keys, 1),
                    "cur_keys_per_sec": round(c_keys, 1),
                    "base_put_p50_ms": b_put50,
                    "cur_put_p50_ms": c_put50,
                    "base_put_p99_ms": b_put99,
                    "cur_put_p99_ms": c_put99,
                    "put_p99_delta_pct": pct_delta(b_put99, c_put99),
                    "base_get_p50_ms": b_get50,
                    "cur_get_p50_ms": c_get50,
                    "base_get_p99_ms": b_get99,
                    "cur_get_p99_ms": c_get99,
                    "get_p99_delta_pct": pct_delta(b_get99, c_get99),
                    "base_exist_p99_ms": b_ex99,
                    "cur_exist_p99_ms": c_ex99,
                }
            )

    return {
        "profile": profile_name,
        "base_short": base_short,
        "head_short": head_short,
        "runs_per_cell": runs,
        "ops_per_clone_per_speed": ops_per_clone_per_speed,
        "target_tolerance_pct": tolerance,
        "scales": [str(sc["label"]) for sc in scales_cfg],
        "loads": [str(ld["label"]) for ld in loads_cfg],
        "scale_loads": scale_loads_summary,
        "cells": cells,
    }


def bisect_regression(
    builder: BuildManager,
    base_art: BuildArtifact,
    head_art: BuildArtifact,
    profile_cfg: dict[str, Any],
    bench_cfg: dict[str, Any],
    store_commits: list[dict[str, Any]],
    target_metrics: list[str],
    work_dir: Path,
    base_port: int,
) -> dict[str, Any]:
    """Conservative, evidence-gated binary search across store_commits (newest-first).

    Invariants:
    - Only explicit `pass` or `regression` matching `target_metrics` may shrink [lo, hi].
    - `invalid` or `inconclusive` halts bisect and returns status='unresolved' with suspect_range.
    - Step budget exhaustion with lo < hi returns status='unresolved' (NEVER guesses a culprit).
    - Final candidate requires explicit boundary verification (candidate regresses, and
      preceding boundary passes if distinct from base_art).
    """
    if not store_commits:
        return {
            "status": "unresolved",
            "reason": "no store/common commits in range",
            "suspect_range": f"{base_art.short_sha}..{head_art.short_sha}",
            "steps": 0,
            "evidence": [],
        }

    # Order oldest -> newest
    ordered = list(reversed(store_commits))
    lo, hi = 0, len(ordered) - 1
    max_steps = int(bench_cfg.get("max_bisect_steps", 5))
    formal_runs = int(bench_cfg["runs"])
    steps = 0
    evidence: list[dict[str, Any]] = []
    tested_cache: dict[str, tuple[str, list[str]]] = {}

    class _BudgetExhausted(Exception):
        pass

    def _eval_commit(sha: str, label: str) -> tuple[str, list[str]]:
        nonlocal steps
        if sha == base_art.sha:
            return "pass", []
        if sha in tested_cache:
            return tested_cache[sha]
        if steps >= max_steps:
            raise _BudgetExhausted(f"step budget ({max_steps}) reached")
        steps += 1
        short = sha[:8]
        print(f"[bisect] step {steps}: testing {short} ({label[:60]})", flush=True)
        mid_art = builder.ensure_built(sha, require_bench=False)
        port = pick_free_port_base(base_port + steps * 4, count=2, metrics_offset=1000)
        verdict, _, _, gate = run_ab_profile(
            base_art=base_art,
            head_art=BuildArtifact(
                sha=mid_art.sha,
                short_sha=mid_art.short_sha,
                fingerprint=mid_art.fingerprint,
                master_bin=mid_art.master_bin,
                bench_bin=head_art.bench_bin,
                runner_script=head_art.runner_script,
                gate_script=head_art.gate_script,
                profile_dir=head_art.profile_dir,
                jemalloc_linked=mid_art.jemalloc_linked,
                build_type=mid_art.build_type,
                cxx_flags=mid_art.cxx_flags,
                build_seconds=mid_art.build_seconds,
                from_cache=mid_art.from_cache,
            ),
            profile_cfg=profile_cfg,
            bench_cfg=bench_cfg,
            out_dir=work_dir / f"step-{steps}-{short}",
            base_port=port,
            runs_override=formal_runs,
        )
        metrics = extract_regressed_metrics(gate)
        tested_cache[sha] = (verdict, metrics)
        evidence.append({"step": steps, "sha": short, "verdict": verdict, "metrics": metrics})
        return verdict, metrics

    def _matches_target(verdict: str, metrics: list[str]) -> bool:
        if verdict != "regression":
            return False
        if not target_metrics:
            return True
        return bool(set(target_metrics) & set(metrics))

    while lo < hi and steps < max_steps:
        mid = (lo + hi) // 2
        cand = ordered[mid]
        try:
            verdict, metrics = _eval_commit(cand["sha"], cand["subject"])
        except Exception as exc:
            return {
                "status": "unresolved",
                "reason": f"bisect step failed: {exc}",
                "suspect_range": f"{ordered[lo]['short_sha']}..{ordered[hi]['short_sha']}",
                "steps": steps,
                "evidence": evidence,
            }
        if _matches_target(verdict, metrics):
            hi = mid
        elif verdict == "pass":
            lo = mid + 1
        else:
            return {
                "status": "unresolved",
                "reason": f"non-decisive verdict ({verdict}) at {cand['short_sha']}",
                "suspect_range": f"{ordered[lo]['short_sha']}..{ordered[hi]['short_sha']}",
                "steps": steps,
                "evidence": evidence,
            }

    if lo < hi:
        return {
            "status": "unresolved",
            "reason": f"step budget ({max_steps}) reached before converging",
            "suspect_range": f"{ordered[lo]['short_sha']}..{ordered[hi]['short_sha']}",
            "steps": steps,
            "evidence": evidence,
        }

    # Verify boundary on the single remaining candidate before declaring culprit.
    cand = ordered[lo]
    try:
        c_verdict, c_metrics = _eval_commit(cand["sha"], f"verify candidate: {cand['subject']}")
    except Exception as exc:
        return {
            "status": "unresolved",
            "reason": f"candidate verification failed: {exc}",
            "suspect_range": cand["short_sha"],
            "steps": steps,
            "evidence": evidence,
        }
    if not _matches_target(c_verdict, c_metrics):
        return {
            "status": "unresolved",
            "reason": f"candidate {cand['short_sha']} did not reproduce target regression ({c_verdict})",
            "suspect_range": f"{base_art.short_sha}..{head_art.short_sha}",
            "steps": steps,
            "evidence": evidence,
        }

    # Verify immediate parent passes if parent != base_art.
    try:
        parent_sha = builder.resolve_rev(f"{cand['sha']}~1")
    except Exception as exc:
        return {
            "status": "unresolved",
            "reason": f"failed to resolve parent of {cand['short_sha']}: {exc}",
            "suspect_range": cand["short_sha"],
            "steps": steps,
            "evidence": evidence,
        }
    if parent_sha != base_art.sha:
        try:
            p_verdict, _ = _eval_commit(parent_sha, f"verify parent of {cand['short_sha']}")
        except Exception as exc:
            return {
                "status": "unresolved",
                "reason": f"parent verification failed: {exc}",
                "suspect_range": f"{parent_sha[:8]}..{cand['short_sha']}",
                "steps": steps,
                "evidence": evidence,
            }
        if p_verdict != "pass":
            return {
                "status": "unresolved",
                "reason": f"parent {parent_sha[:8]} did not pass ({p_verdict}); regression predates {cand['short_sha']}",
                "suspect_range": f"{base_art.short_sha}..{cand['short_sha']}",
                "steps": steps,
                "evidence": evidence,
            }

    return {
        "status": "confirmed",
        "culprit_sha": cand["sha"],
        "culprit_short": cand["short_sha"],
        "culprit_subject": cand["subject"],
        "steps": steps,
        "evidence": evidence,
    }


def _extract_profile_summary(
    profile_cfg: dict[str, Any],
    verdict: str,
    confirmed_regression: bool,
    regressed_metrics: list[str],
    base: dict[str, Any],
    cur: dict[str, Any],
    gate: dict[str, Any],
    base_tel: dict[str, Any],
    cur_tel: dict[str, Any],
) -> dict[str, Any]:
    b_ops = float(base.get("ops_per_second", 0.0))
    c_ops = float(cur.get("ops_per_second", 0.0))
    b_keys = float(base.get("keys_per_second", 0.0))
    c_keys = float(cur.get("keys_per_second", 0.0))

    b_put50, c_put50 = _lat_ms(base, "put", "p50"), _lat_ms(cur, "put", "p50")
    b_put99, c_put99 = _lat_ms(base, "put", "p99"), _lat_ms(cur, "put", "p99")
    b_get50, c_get50 = _lat_ms(base, "get", "p50"), _lat_ms(cur, "get", "p50")
    b_get99, c_get99 = _lat_ms(base, "get", "p99"), _lat_ms(cur, "get", "p99")
    b_ex50, c_ex50 = _lat_ms(base, "exist", "p50"), _lat_ms(cur, "exist", "p50")
    b_ex99, c_ex99 = _lat_ms(base, "exist", "p99"), _lat_ms(cur, "exist", "p99")

    b_ra = max(int(base.get("read_attempts", 0)), 1)
    c_ra = max(int(cur.get("read_attempts", 0)), 1)
    b_ev_pct = int(base.get("read_evicted", 0)) / b_ra * 100.0
    c_ev_pct = int(cur.get("read_evicted", 0)) / c_ra * 100.0

    b_bpk = base_tel.get("bytes_per_key")
    c_bpk = cur_tel.get("bytes_per_key")
    b_ev_max = base_tel.get("evict_pass_max_ms")
    c_ev_max = cur_tel.get("evict_pass_max_ms")

    gate_summary = {
        "verdict": gate.get("verdict"),
        "rps_verdict": gate.get("rps_verdict"),
        "rps_spread_pct": gate.get("rps_spread_pct"),
        "read_evicted_verdict": gate.get("read_evicted_verdict"),
        "op_metrics": gate.get("op_metrics", {}),
        "thresholds": {
            "max_rps_drop_pct": gate.get("max_rps_drop_pct"),
            "max_p50_increase_pct": gate.get("max_p50_increase_pct"),
            "max_p99_increase_pct": gate.get("max_p99_increase_pct"),
            "max_read_evicted_pct": gate.get("max_read_evicted_pct"),
        },
        "runs_ops_base": base.get("runs_ops_per_second", []),
        "runs_ops_cur": cur.get("runs_ops_per_second", []),
    }

    base_op_samples = {
        op: int(base[f"{op}_ops"])
        for op in ("put", "get")
        if isinstance(base.get(f"{op}_ops"), (int, float)) and not isinstance(base.get(f"{op}_ops"), bool)
    }
    cur_op_samples = {
        op: int(cur[f"{op}_ops"])
        for op in ("put", "get")
        if isinstance(cur.get(f"{op}_ops"), (int, float)) and not isinstance(cur.get(f"{op}_ops"), bool)
    }

    return {
        "name": profile_cfg["name"],
        "segment_bytes": profile_cfg["segment_bytes"],
        "eviction_high_watermark_ratio": profile_cfg["eviction_high_watermark_ratio"],
        "runs": base.get("runs") if base.get("runs") == cur.get("runs") else None,
        "paired_p99": _paired_p99(base, cur, base.get("runs", 1)),
        "base_op_samples": base_op_samples,
        "op_samples": cur_op_samples,
        "amplify": int(profile_cfg["amplify"]),
        "allow_eviction": bool(profile_cfg["allow_eviction"]),
        "verdict": verdict,
        "confirmed_regression": confirmed_regression,
        "regressed_metrics": regressed_metrics,
        "rps_spread_pct": gate.get("rps_spread_pct"),
        "base_ops_per_sec": round(b_ops, 2),
        "cur_ops_per_sec": round(c_ops, 2),
        "ops_delta_pct": pct_delta(b_ops, c_ops),
        "base_keys_per_sec": round(b_keys, 1),
        "cur_keys_per_sec": round(c_keys, 1),
        "keys_delta_pct": pct_delta(b_keys, c_keys),
        "base_put_p50_ms": b_put50,
        "cur_put_p50_ms": c_put50,
        "put_p50_delta_pct": pct_delta(b_put50, c_put50),
        "base_put_p99_ms": b_put99,
        "cur_put_p99_ms": c_put99,
        "put_p99_delta_pct": pct_delta(b_put99, c_put99),
        "base_get_p50_ms": b_get50,
        "cur_get_p50_ms": c_get50,
        "get_p50_delta_pct": pct_delta(b_get50, c_get50),
        "base_get_p99_ms": b_get99,
        "cur_get_p99_ms": c_get99,
        "get_p99_delta_pct": pct_delta(b_get99, c_get99),
        "base_exist_p50_ms": b_ex50,
        "cur_exist_p50_ms": c_ex50,
        "exist_p50_delta_pct": pct_delta(b_ex50, c_ex50),
        "base_exist_p99_ms": b_ex99,
        "cur_exist_p99_ms": c_ex99,
        "exist_p99_delta_pct": pct_delta(b_ex99, c_ex99),
        "read_evicted_delta_pp": round(c_ev_pct - b_ev_pct, 3),
        "base_peak_rss_gib": base_tel.get("peak_rss_gib"),
        "cur_peak_rss_gib": cur_tel.get("peak_rss_gib"),
        "base_bytes_per_key": b_bpk,
        "cur_bytes_per_key": c_bpk,
        "bpk_delta_pct": pct_delta(b_bpk, c_bpk),
        "base_peak_util_pct": base_tel.get("peak_util_pct"),
        "cur_peak_util_pct": cur_tel.get("peak_util_pct"),
        "base_evict_passes": int(base_tel["evict_passes"]) if base_tel.get("evict_passes") is not None else None,
        "cur_evict_passes": int(cur_tel["evict_passes"]) if cur_tel.get("evict_passes") is not None else None,
        "base_evict_pass_max_ms": b_ev_max,
        "cur_evict_pass_max_ms": c_ev_max,
        "evict_max_delta_pct": pct_delta(b_ev_max, c_ev_max),
        "cur_scan_ratio_avg": cur_tel.get("scan_ratio_avg"),
        "cur_scan_ratio_max": cur_tel.get("scan_ratio_max"),
        "cur_moved_pct_avg": cur_tel.get("moved_pct_avg"),
        "cur_alloc_fail": cur_tel.get("alloc_fail"),
        "cur_partial_alloc": cur_tel.get("partial_alloc"),
        "gate_summary": gate_summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Mooncake Master A/B benchmark tracker")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config" / "bench.yaml")
    parser.add_argument("--base", default=None, help="Explicit base commit SHA/ref")
    parser.add_argument("--head", default=None, help="Explicit head commit SHA/ref")
    parser.add_argument("--dry-run", action="store_true", help="Isolated preview run; never mutates formal history or publishes")
    parser.add_argument("--no-issue", action="store_true", help="Publish tracker artifacts, skip upstream issue")
    parser.add_argument("--target-issue-repo", default=None, help="Override repo for GitHub Issue publishing")
    parser.add_argument("--smoke", action="store_true", help="Isolated 1-profile smoke check; never mutates formal history or publishes")
    parser.add_argument("--skip-latency-2d", action="store_true", help="Skip the orthogonal 2D (Scale x Load) latency matrix sweep")
    args = parser.parse_args()

    cfg = load_config(args.config)
    work_dir = Path(os.path.expanduser(cfg["paths"]["work_dir"])).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    lock_file = work_dir / "daily.lock"

    lock_fd = open(lock_file, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"[daily] ERROR: another run is already holding {lock_file}; exiting.", file=sys.stderr)
        return 2

    def _handle_sigterm(_signum: int, _frame: Any) -> None:
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, _handle_sigterm)

    is_formal = not args.dry_run and not args.smoke
    pending_notif_path = work_dir / "pending_notifications.json"
    token: str | None = None
    if is_formal and not args.no_issue and cfg["issue"].get("enabled", True):
        try:
            token = load_github_token(Path(os.path.expanduser(cfg["paths"]["github_token_file"])))
            _replay_pending_notifications(pending_notif_path, cfg, token)
        except Exception as exc:
            print(f"[daily] warning: pending notification check failed ({exc})", flush=True)

    tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
    t_start = time.monotonic()
    now = datetime.now(tz)
    date_str = now.strftime("%Y-%m-%d")
    month_str = now.strftime("%Y-%m")
    ts_compact = now.strftime("%Y%m%d-%H%M%S")

    builder = BuildManager(cfg)
    builder.sync_upstream()

    history_path = REPO_ROOT / "history" / "history.jsonl"
    committed_history_bytes = (
        _read_git_blob_bytes(REPO_ROOT, "HEAD", "history/history.jsonl") if is_formal else None
    )
    if is_formal and committed_history_bytes is not None:
        if not history_path.is_file() or history_path.read_bytes() != committed_history_bytes:
            raise RuntimeError(
                "Local history/history.jsonl does not match git HEAD:history/history.jsonl; "
                "restore or reconcile the tracker checkout before running a formal publish."
            )
    history_rows = load_history(history_path, max_points=365)

    head_sha = builder.resolve_rev(args.head) if args.head else builder.resolve_head()
    if args.base:
        base_sha = builder.resolve_rev(args.base)
    elif history_rows:
        prev_head = history_rows[-1]["head_sha"]
        if builder.is_ancestor(prev_head, head_sha):
            base_sha = prev_head
        else:
            print(
                f"[daily] warning: previous baseline {prev_head[:8]} is not an ancestor of {head_sha[:8]}; re-anchoring 24h back",
                flush=True,
            )
            base_sha = builder.resolve_commit_hours_ago(24)
    else:
        base_sha = builder.resolve_commit_hours_ago(24)
        if base_sha == head_sha:
            base_sha = builder.resolve_rev(f"{head_sha}~1")

    base_short = base_sha[:8]
    head_short = head_sha[:8]
    run_kind = "smoke" if args.smoke else ("dryrun" if args.dry_run else cfg["schedule_mode"])
    run_id = f"{run_kind}-{ts_compact}-{base_short}_vs_{head_short}"
    run_work_dir = work_dir / "runs" / run_id
    run_work_dir.mkdir(parents=True, exist_ok=True)

    print(f"[daily] run_id={run_id} formal={is_formal} base={base_short} head={head_short}", flush=True)

    all_commits = builder.list_commits(base_sha, head_sha)
    store_commits = builder.list_commits(
        base_sha, head_sha, paths=cfg["upstream"]["store_watch_paths"]
    )
    if (
        cfg["run_policy"].get("skip_when_no_store_change", False)
        and not store_commits
        and base_sha != head_sha
    ):
        print("[daily] no store/common commits and skip_when_no_store_change=true; exiting.", flush=True)
        return 0
    if (
        base_sha == head_sha
        and not cfg["run_policy"].get("run_stability_when_same_commit", True)
    ):
        print("[daily] base == head and run_stability_when_same_commit=false; exiting.", flush=True)
        return 0

    head_art = builder.ensure_built(head_sha, require_bench=True)
    base_art = (
        head_art
        if base_sha == head_sha
        else builder.ensure_built(base_sha, require_bench=False)
    )
    if base_art.jemalloc_linked != head_art.jemalloc_linked:
        raise RuntimeError(
            f"Allocator mismatch between base (jemalloc={base_art.jemalloc_linked}) "
            f"and head (jemalloc={head_art.jemalloc_linked})"
        )

    # Check host load AFTER compiling (64-way build can transiently raise load).
    wait_for_low_load(
        float(cfg["run_policy"].get("max_host_load_1m", 60.0)),
        int(cfg["run_policy"].get("max_load_wait_sec", 900)),
    )

    bench_cfg = dict(cfg["benchmark"])
    profiles = list(bench_cfg["profiles"])
    if args.smoke:
        profiles = profiles[:1]
        bench_cfg["runs"] = 1
        profiles[0] = dict(profiles[0], amplify=1)

    sampler_so = ensure_sampler_built(REPO_ROOT)

    profile_summaries: dict[str, Any] = {}
    verdicts: list[str] = []
    any_confirmed_regression = False
    bisect_result: dict[str, Any] | None = None
    base_port = int(bench_cfg["base_port"])

    for idx, pcfg in enumerate(profiles):
        p_port = pick_free_port_base(base_port + idx * 4, count=2, metrics_offset=1000)
        p_dir = run_work_dir / "ab" / pcfg["name"]
        verdict, base_json, cur_json, gate_json = run_ab_profile(
            base_art=base_art,
            head_art=head_art,
            profile_cfg=pcfg,
            bench_cfg=bench_cfg,
            out_dir=p_dir,
            base_port=p_port,
        )
        if verdict == "invalid":
            raise RuntimeError(
                f"A/B run for profile {pcfg['name']} returned INVALID; inspect {p_dir}"
            )

        confirmed_reg = False
        reg_metrics = extract_regressed_metrics(gate_json) if verdict == "regression" else []

        if (
            verdict == "regression"
            and bench_cfg.get("confirm_regression", True)
            and is_formal
            and base_sha != head_sha
        ):
            print(f"[daily] {pcfg['name']} returned REGRESSION ({reg_metrics}); running confirmation pass...", flush=True)
            confirm_port = pick_free_port_base(p_port + 2, count=2, metrics_offset=1000)
            verdict2, base_json2, cur_json2, gate_json2 = run_ab_profile(
                base_art=base_art,
                head_art=head_art,
                profile_cfg=pcfg,
                bench_cfg=bench_cfg,
                out_dir=run_work_dir / "ab-confirm" / pcfg["name"],
                base_port=confirm_port,
            )
            final_v, confirmed_reg, shared_metrics = resolve_confirmation(
                verdict, gate_json, verdict2, gate_json2
            )
            if final_v == "invalid":
                raise RuntimeError(
                    f"Confirmation pass for {pcfg['name']} returned INVALID"
                )
            verdict = final_v
            reg_metrics = shared_metrics
            if confirmed_reg:
                base_json, cur_json, gate_json = base_json2, cur_json2, gate_json2
                any_confirmed_regression = True
                if bench_cfg.get("auto_bisect", True) and bisect_result is None:
                    bisect_result = bisect_regression(
                        builder=builder,
                        base_art=base_art,
                        head_art=head_art,
                        profile_cfg=pcfg,
                        bench_cfg=bench_cfg,
                        store_commits=store_commits,
                        target_metrics=shared_metrics,
                        work_dir=run_work_dir / "bisect",
                        base_port=base_port + 100,
                    )

        # Clean post-gate telemetry pass WITHOUT LD_PRELOAD so RSS / B/key stay uncontaminated.
        # Handle each side independently so one failure never discards the other side.
        print(f"[telemetry] clean observed pass for {pcfg['name']}", flush=True)
        obs_base_dir = run_work_dir / "obs" / pcfg["name"] / "base"
        obs_cur_dir = run_work_dir / "obs" / pcfg["name"] / "current"
        obs_port = pick_free_port_base(base_port + 200 + idx * 4, count=2, metrics_offset=1000)
        try:
            base_tel = run_observed_pass(
                master_bin=base_art.master_bin,
                bench_bin=head_art.bench_bin,
                profile_dir=head_art.profile_dir,
                profile_cfg=pcfg,
                bench_cfg=bench_cfg,
                out_dir=obs_base_dir,
                rpc_port=obs_port,
                metrics_port=obs_port + 1000,
                sampler_so=None,
            )
        except Exception as exc:
            print(f"[telemetry] warning: base observed pass failed for {pcfg['name']} ({exc}); marking base telemetry N/A", flush=True)
            base_tel = {}
        try:
            cur_tel = run_observed_pass(
                master_bin=head_art.master_bin,
                bench_bin=head_art.bench_bin,
                profile_dir=head_art.profile_dir,
                profile_cfg=pcfg,
                bench_cfg=bench_cfg,
                out_dir=obs_cur_dir,
                rpc_port=obs_port + 1,
                metrics_port=obs_port + 1001,
                sampler_so=None,
            )
        except Exception as exc:
            print(f"[telemetry] warning: current observed pass failed for {pcfg['name']} ({exc}); marking current telemetry N/A", flush=True)
            cur_tel = {}

        verdicts.append(verdict)
        profile_summaries[pcfg["name"]] = _extract_profile_summary(
            pcfg,
            verdict,
            confirmed_reg,
            reg_metrics,
            base_json,
            cur_json,
            gate_json,
            base_tel,
            cur_tel,
        )

    # Separate 99Hz SIGPROF CPU profiling pass on perf_profile (never mixes sampler RSS into telemetry).
    perf_profile_name = bench_cfg.get("perf_profile", profiles[0]["name"])
    perf_pcfg = next((p for p in profiles if p["name"] == perf_profile_name), profiles[0])
    perf_profile = perf_pcfg["name"]
    profiling_data: dict[str, Any] | None = None
    flamegraph_rel_docs: str | None = None
    if sampler_so is not None and sampler_so.is_file():
        print(f"[profiler] isolated 99Hz SIGPROF pass for {perf_profile}", flush=True)
        prof_base_dir = run_work_dir / "prof" / perf_profile / "base"
        prof_cur_dir = run_work_dir / "prof" / perf_profile / "current"
        prof_port = pick_free_port_base(base_port + 400, count=2, metrics_offset=1000)
        try:
            run_observed_pass(
                master_bin=base_art.master_bin,
                bench_bin=head_art.bench_bin,
                profile_dir=head_art.profile_dir,
                profile_cfg=perf_pcfg,
                bench_cfg=bench_cfg,
                out_dir=prof_base_dir,
                rpc_port=prof_port,
                metrics_port=prof_port + 1000,
                sampler_so=sampler_so,
            )
            run_observed_pass(
                master_bin=head_art.master_bin,
                bench_bin=head_art.bench_bin,
                profile_dir=head_art.profile_dir,
                profile_cfg=perf_pcfg,
                bench_cfg=bench_cfg,
                out_dir=prof_cur_dir,
                rpc_port=prof_port + 1,
                metrics_port=prof_port + 1001,
                sampler_so=sampler_so,
            )
            base_folded = symbolize_sampler_dir(prof_base_dir / "sampler")
            cur_folded = symbolize_sampler_dir(prof_cur_dir / "sampler")
            profiling_data = analyze_folded_pair(base_folded, cur_folded)
        except Exception as exc:
            print(f"[profiler] warning: profiling pass failed ({exc}); continuing without CPU profile", flush=True)
            profiling_data = None
            base_folded, cur_folded = None, None
    else:
        base_folded, cur_folded = None, None

    latency_2d_data: dict[str, Any] | None = None
    if not args.smoke and not args.skip_latency_2d and (bench_cfg.get("latency_2d") or {}).get("enabled", False):
        try:
            latency_2d_data = run_latency_2d_matrix(
                base_art=base_art,
                head_art=head_art,
                bench_cfg=bench_cfg,
                base_short=base_short,
                head_short=head_short,
                work_dir=run_work_dir / "latency-2d",
                base_port=base_port + 200,
                existing_profile_summaries=profile_summaries,
            )
        except Exception as exc:
            print(f"[2d] warning: 2D latency matrix failed ({exc}); continuing without 2D charts", flush=True)
            latency_2d_data = None

    timelines = {} if args.smoke else run_timelines(
        builder, head_sha, bench_cfg, run_work_dir / "timeline", base_port + 400
    )
    overall = worst_verdict(verdicts)
    elapsed = round(time.monotonic() - t_start, 1)

    base_meta = builder.commit_info(base_sha)
    head_meta = builder.commit_info(head_sha)
    numa_note = ""
    if shutil.which("numactl") and bench_cfg.get("master_numa_node") is not None:
        numa_note = (
            f", NUMA pinned (master=node{int(bench_cfg['master_numa_node'])}, "
            f"bench=node{int(bench_cfg['bench_numa_node']) if bench_cfg.get('bench_numa_node') is not None else 'any'})"
        )
    mconf = _master_malloc_conf(bench_cfg)
    mconf_note = f", MALLOC_CONF={mconf}" if mconf else ""
    build_summary = (
        f"{head_art.build_type} ({head_art.cxx_flags}), "
        f"jemalloc={'ON' if head_art.jemalloc_linked else 'OFF'} "
        f"(base={base_art.jemalloc_linked}, cur={head_art.jemalloc_linked}{mconf_note}), "
        f"rpc_threads={bench_cfg['rpc_threads']}, speed={bench_cfg['speed']}{numa_note}"
    )
    host_env = host_memory_snapshot(bench_cfg.get("master_numa_node"))

    # Build ALL artifacts (history.jsonl, charts, REPORT.md, summary.json, SVG) inside
    # an isolated staging dir FIRST so formal REPO_ROOT files and baseline history are
    # NEVER mutated until remote GitHub publishing succeeds.
    # Use a collision-free archive key so multiple formal runs on the same calendar date
    # never overwrite an earlier report, FlameGraph, or upstream issue comment.
    existing_same_date = any(
        r.get("date") == date_str and r.get("run_id") != run_id for r in history_rows
    )
    archive_key = f"{date_str}-{now.strftime('%H%M%S')}" if existing_same_date else date_str
    stage_root = run_work_dir / ("stage" if is_formal else "preview")
    shutil.rmtree(stage_root, ignore_errors=True)
    report_dir = stage_root / "reports" / archive_key
    charts_dir = report_dir / "charts"
    report_rel_path = f"reports/{archive_key}/REPORT.md"

    if (
        profiling_data
        and profiling_data.get("base_samples", 0) >= 50
        and profiling_data.get("cur_samples", 0) >= 50
        and base_folded is not None
        and cur_folded is not None
    ):
        svg_name = f"diff-flamegraph-{perf_profile}.svg"
        docs_svg = stage_root / "docs" / archive_key / svg_name
        if render_diff_flamegraph_svg(
            base_folded=base_folded,
            cur_folded=cur_folded,
            title=f"Mooncake Master Diff FlameGraph ({perf_profile}: {base_short} -> {head_short})",
            out_svg=docs_svg,
        ):
            flamegraph_rel_docs = f"{archive_key}/{svg_name}"

    triage_payload = {
        "overall_verdict": overall,
        "base_short": base_short,
        "head_short": head_short,
        "total_commits": len(all_commits),
        "store_commits": store_commits,
        "profiles": profile_summaries,
        "perf_profile": perf_profile,
        "profiling": profiling_data,
        "bisect": bisect_result,
        "diff_stat": builder.diff_stat(base_sha, head_sha, paths=cfg["upstream"]["store_watch_paths"]),
    }
    llm_env_path = Path(os.path.expanduser(cfg["paths"].get("llm_env_file", "")))
    triage_md, triage_source = generate_triage(
        triage_payload, llm_env_file=llm_env_path, dry_run=not is_formal
    )

    run_record: dict[str, Any] = {
        "run_id": run_id,
        "run_kind": run_kind,
        "date": date_str,
        "archive_key": archive_key,
        "comment_key": archive_key,
        "base_date": base_meta["committed_at"][:10],
        "head_date": head_meta["committed_at"][:10],
        "month": month_str,
        "timestamp": now.isoformat(timespec="seconds"),
        "schedule_mode": cfg["schedule_mode"],
        "runs_per_profile": int(bench_cfg["runs"]),
        "upstream_repo": cfg["upstream"]["repo"],
        "tracker_repo": cfg["tracker"]["repo"],
        "tracker_branch": cfg["tracker"]["branch"],
        "base_sha": base_sha,
        "base_short": base_short,
        "head_sha": head_sha,
        "head_short": head_short,
        "build_fingerprint": head_art.fingerprint,
        "overall_verdict": overall,
        "confirmed_regression": any_confirmed_regression,
        "elapsed_seconds": elapsed,
        "total_commits": len(all_commits),
        "store_commits": store_commits,
        "all_commits": all_commits,
        "build_summary": build_summary,
        "host_summary": host_summary(cfg),
        "master_malloc_conf": mconf or None,
        "host_env": host_env,
        "perf_profile": perf_profile,
        "profiles": profile_summaries,
        "latency_2d": latency_2d_data,
        "bisect": bisect_result,
        "triage_source": triage_source,
        "report_rel_path": report_rel_path,
        "flamegraph_rel_docs": flamegraph_rel_docs,
    }

    # Copy authoritative committed history into stage_root and upsert there
    # (zero truncation even if working tree was tampered with, zero formal mutation yet).
    staged_history_path = stage_root / "history" / "history.jsonl"
    staged_history_path.parent.mkdir(parents=True, exist_ok=True)
    if is_formal and committed_history_bytes is not None:
        staged_history_path.write_bytes(committed_history_bytes)
    elif history_path.is_file():
        staged_history_path.write_bytes(history_path.read_bytes())
    updated_history = upsert_history_atomic(staged_history_path, run_record)

    charts = generate_trend_charts(
        staged_history_path,
        charts_dir,
        annotations=bench_cfg.get("trend_annotations"),
    )
    if latency_2d_data:
        charts.update(generate_latency_2d_charts(latency_2d_data, charts_dir))

    for name, data in timelines.items():
        if data["status"] != "ok":
            continue
        try:
            from scripts.timeline import plot

            path = charts_dir / f"timeline-{name}.png"
            plot(data, name, head_short, path)
            charts[f"timeline-{name}"] = path
            detail = charts_dir / f"timeline-detail-{name}.png"
            plot(data, name, head_short, detail, detail=True)
            charts[f"timeline-detail-{name}"] = detail
        except Exception as exc:
            print(f"[timeline] chart unavailable for {name}: {exc}", flush=True)
            key = "detail_failed" if f"timeline-{name}" in charts else "chart_failed"
            data[key] = True

    pages_base = cfg["tracker"]["pages_base_url"].rstrip("/")
    flamegraph_url = f"{pages_base}/{flamegraph_rel_docs}" if flamegraph_rel_docs else None

    chart_rel = {k: f"charts/{p.name}" for k, p in charts.items()}
    archive_md = render_archive_report(
        run_record=run_record,
        triage_md=triage_md,
        profiling=profiling_data,
        chart_rel_paths=chart_rel,
        flamegraph_url=flamegraph_url,
        timelines=timelines,
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(report_dir / "REPORT.md", archive_md)
    atomic_write_text(
        report_dir / "summary.json",
        json.dumps({"run": run_record, "profiling": profiling_data, "timelines": timelines}, indent=2, ensure_ascii=False) + "\n",
    )

    latest_charts = stage_root / "reports" / "latest" / "charts"
    latest_charts.mkdir(parents=True, exist_ok=True)
    for p in charts.values():
        shutil.copy2(p, latest_charts / p.name)

    if not is_formal:
        print(
            f"[daily] preview ({run_kind}) complete under {stage_root}; formal history untouched. "
            f"verdict={overall.upper()} in {elapsed:.1f}s",
            flush=True,
        )
        builder.prune_work_dirs(active_run_id=run_id)
        return 0 if overall in ("pass", "inconclusive") else 1

    # Explicit manifest of staged files to publish atomically via GitHub API.
    artifact_rel_paths = [
        "history/history.jsonl",
        f"reports/{archive_key}/REPORT.md",
        f"reports/{archive_key}/summary.json",
    ]
    new_latest_chart_paths: set[str] = set()
    for p in charts.values():
        artifact_rel_paths.append(f"reports/{archive_key}/charts/{p.name}")
        latest_rel = f"reports/latest/charts/{p.name}"
        artifact_rel_paths.append(latest_rel)
        new_latest_chart_paths.add(latest_rel)
    if flamegraph_rel_docs:
        artifact_rel_paths.append(f"docs/{flamegraph_rel_docs}")

    # Remove stale charts under reports/latest/charts/ that were not generated by this run.
    ls_latest = subprocess.run(
        ["git", "ls-tree", "--name-only", "HEAD", "--", "reports/latest/charts"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    stale_latest_charts = (
        [line.strip() for line in ls_latest.stdout.splitlines() if line.strip() and line.strip() not in new_latest_chart_paths]
        if ls_latest.returncode == 0
        else []
    )

    if token is None:
        token_file = Path(os.path.expanduser(cfg["paths"]["github_token_file"]))
        token = load_github_token(token_file)

    tracker_sha = push_tracker_artifacts(
        repo_root=REPO_ROOT,
        cfg=cfg,
        commit_msg=f"bench({archive_key}): {overall.upper()} {base_short}..{head_short}",
        token=token,
        artifact_paths=artifact_rel_paths,
        source_root=stage_root,
        dry_run=False,
        delete_paths=stale_latest_charts,
    )

    tracker_repo = cfg["tracker"]["repo"]
    raw_prefix = f"https://raw.githubusercontent.com/{tracker_repo}/{tracker_sha}"
    links: dict[str, str] = {
        "report_url": f"https://github.com/{tracker_repo}/blob/{tracker_sha}/{report_rel_path}",
    }
    if flamegraph_url:
        links["flamegraph_url"] = flamegraph_url
    for k, p in charts.items():
        links[f"chart_{k}"] = f"{raw_prefix}/reports/{archive_key}/charts/{p.name}"

    tracking_body = render_tracking_issue_body(
        month_str=month_str,
        latest_run=run_record,
        history_rows=updated_history,
        links=links,
        history_limit=int(cfg["issue"].get("history_table_rows", 14)),
    )
    daily_comment = render_daily_comment(
        run_record=run_record,
        triage_md=triage_md,
        profiling=profiling_data,
        links=links,
    )
    atomic_write_text(run_work_dir / "issue_body.md", tracking_body)
    atomic_write_text(run_work_dir / "issue_comment.md", daily_comment)

    if not args.no_issue and cfg["issue"].get("enabled", True):
        reg_alert = None
        if (
            overall == "regression"
            and any_confirmed_regression
            and base_sha != head_sha
        ):
            reg_alert = render_regression_alert(
                run_record=run_record,
                triage_md=triage_md,
                profiling=profiling_data,
                links=links,
                title_prefix=cfg["issue"].get(
                    "regression_title_prefix", "[Perf Regression] Mooncake Master"
                ),
            )
        alert_marker = f"<!-- mooncake-bench-tracker:alert:{base_sha}..{head_sha} -->"
        # Persist BEFORE external calls so a transient Pages/Issue failure never loses alerts.
        pending_entry = {
            "tracker_sha": tracker_sha,
            "month_str": month_str,
            "comment_key": archive_key,
            "date_str": date_str,
            "tracking_body": tracking_body,
            "daily_comment": daily_comment,
            "regression_alert": list(reg_alert) if reg_alert is not None else None,
            "alert_marker": alert_marker,
            "ensure_pages": bool(flamegraph_rel_docs),
            "target_issue_repo": args.target_issue_repo,
        }
        pending_list = _load_pending_notifications(pending_notif_path)
        pending_list.append(pending_entry)
        _save_pending_notifications(pending_notif_path, pending_list)

        if flamegraph_rel_docs:
            ensure_github_pages(cfg["tracker"]["repo"], token)
        pub = publish_to_upstream_issue(
            cfg=cfg,
            month_str=month_str,
            tracking_body=tracking_body,
            daily_comment=daily_comment,
            token=token,
            regression_alert=reg_alert,
            target_repo_override=args.target_issue_repo,
            date_str=archive_key,
            alert_marker=alert_marker,
        )
        remaining = [
            it for it in _load_pending_notifications(pending_notif_path)
            if it.get("tracker_sha") != tracker_sha or it.get("comment_key") != archive_key
        ]
        _save_pending_notifications(pending_notif_path, remaining)
        print(f"[daily] published upstream issue: {json.dumps(pub)}", flush=True)
    elif flamegraph_rel_docs:
        ensure_github_pages(cfg["tracker"]["repo"], token)
        print(f"[daily] skipped upstream issue publish (no_issue={args.no_issue})", flush=True)
    else:
        print(f"[daily] skipped upstream issue publish (no_issue={args.no_issue})", flush=True)

    builder.prune_work_dirs(active_run_id=run_id)
    print(f"[daily] completed run_id={run_id} verdict={overall.upper()} in {elapsed:.1f}s", flush=True)
    return 0 if overall in ("pass", "inconclusive") else 1


if __name__ == "__main__":
    raise SystemExit(main())
