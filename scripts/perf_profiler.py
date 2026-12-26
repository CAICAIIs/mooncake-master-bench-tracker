#!/usr/bin/env python3
"""Isolated post-gate telemetry (synchronized RSS/key-count B/key, Prometheus
/metrics, eviction pass logs) and separate rootless 99Hz SIGPROF CPU hotspot
profiling + interactive Diff FlameGraph SVG.
"""

from __future__ import annotations

import bisect
import html
import http.client
import json
import math
import os
import re
import shutil
import signal
import statistics
import struct
import subprocess
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts.build_manager import sanitized_subprocess_env


SUBSYSTEM_RULES: list[tuple[str, list[str]]] = [
    (
        "Route / Hash / Table",
        [
            "_Hash_bytes",
            "_Hashtable",
            "_Node_iterator",
            "unordered_map",
            "unordered_set",
            "ObjectRoute",
            "KeySlot",
            "SlotHandle",
            "SegmentRoute",
            "wyhash",
            "xxh",
            "absl::",
            "ankerl::",
            "flat_hash",
            "_Prime_rehash",
        ],
    ),
    (
        "Locking & Synchronization",
        [
            "pthread_rwlock",
            "pthread_mutex",
            "__GI___futex",
            "futex",
            "shared_mutex",
            "unique_lock",
            "shared_lock",
            "__lll_lock",
            "__lll_unlock",
            "spin_lock",
            "std::mutex",
        ],
    ),
    (
        "Eviction",
        [
            "eviction::",
            "Evictor",
            "BatchEvict",
            "EvictionIndex",
            "Reclaimer",
            "Evict",
        ],
    ),
    (
        "Allocator & Placement",
        [
            "AllocateReplicas",
            "AllocationStrategy",
            "AllocateForRequest",
            "FilterForFabric",
            "OffsetAllocator",
            "BufferAllocator",
            "AllocatorManager",
        ],
    ),
    (
        "Write Path (PutStart/PutEnd)",
        [
            "PutStart",
            "PutEnd",
            "PutRevoke",
            "InsertMetadata",
            "AllocateAndInsertMetadata",
            "BatchPutStart",
            "BatchPutEnd",
        ],
    ),
    (
        "Read & Exist Path (Exist/Get/Lease)",
        [
            "ExistKey",
            "BatchExistKey",
            "GetReplicaList",
            "BatchGetReplicaList",
            "GrantReadLease",
            "ReadExistence",
            "MetadataAccessor",
        ],
    ),
    (
        "Serialization (struct_pack)",
        [
            "struct_pack",
            "deserialize",
            "serialize",
            "unpacker",
            "packer",
        ],
    ),
    (
        "RPC & Coroutine (coro_rpc/asio)",
        [
            "coro_rpc",
            "coro_io",
            "coro_connection",
            "execute_coro",
            "asio::",
            "async_simple",
            "_Function_handler",
            "PooledHandler",
            "epoll",
            "sendmsg",
            "recvmsg",
            "recv@",
            "send@",
            "socket",
        ],
    ),
    (
        "Metrics & Observability",
        [
            "ylt::metric",
            "MasterMetricManager",
            "basic_static_counter",
            "prometheus",
            "glog",
            "google::LogMessage",
        ],
    ),
    (
        "Memory Allocator & MemOps",
        [
            "jemalloc",
            "je_",
            "malloc",
            "calloc",
            "realloc",
            "free",
            "operator new",
            "operator delete",
            "__memcmp",
            "__memcpy",
            "__memmove",
            "__memset",
            "__strlen",
            "memcmp",
            "memcpy",
            "memmove",
            "memset",
            "~vector",
            "vector<",
            "basic_string",
            "std::string",
        ],
    ),
]


def classify_symbol(sym: str) -> str:
    low = sym.lower()
    for subsys, needles in SUBSYSTEM_RULES:
        for needle in needles:
            if needle.lower() in low:
                return subsys
    return "Other / System"


def shorten_symbol(sym: str, max_len: int = 86) -> str:
    s = re.sub(r"std::__cxx11::basic_string<[^>]+>", "std::string", sym)
    s = re.sub(r"std::vector<([^,>]+),\s*std::allocator<[^>]+>>", r"std::vector<\1>", s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 3] + "..."


def parse_proc_status_rss(pid: int) -> tuple[int, int]:
    """Return (vm_rss_bytes, vm_hwm_bytes) from /proc/<pid>/status."""
    rss = 0
    hwm = 0
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0, 0
    for line in text.splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            if len(parts) >= 2:
                rss = int(parts[1]) * 1024
        elif line.startswith("VmHWM:"):
            parts = line.split()
            if len(parts) >= 2:
                hwm = int(parts[1]) * 1024
    return rss, hwm


def scrape_prometheus_metrics(metrics_port: int) -> dict[str, float] | None:
    """Scrape Mooncake Master /metrics endpoint. Returns None on HTTP or network failure."""
    out: dict[str, float] = {}
    conn = http.client.HTTPConnection("127.0.0.1", metrics_port, timeout=1.0)
    try:
        conn.request("GET", "/metrics")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        if resp.status != 200:
            return None
    except (OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()

    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        raw_name, raw_val = parts[0], parts[1]
        if "{" in raw_name:
            continue
        try:
            parsed_val = float(raw_val)
            if math.isfinite(parsed_val):
                out[raw_name] = parsed_val
        except ValueError:
            continue
    return out


_GLOG_TS_RE = re.compile(r"^[IWEF](?:\d{4})?(\d{4})\s+(\d{2}:\d{2}:\d{2}\.\d{6})")
_EVICT_RESULT_RE = re.compile(
    r"\[EVICT-RESULT\]\s+evicted_count=(\d+),\s+eviction_base=(\d+),\s+"
    r"actual_evict_ratio=([0-9.eE+-]+),\s+visited=(\d+),\s+moved=(\d+),\s+"
    r"busy=(\d+),\s+lease_active=(\d+),\s+scanned_slots=(\d+),\s+"
    r"scan_waves=(\d+),\s+workers=(\d+)"
)


def _parse_glog_ts(line: str, year: int) -> tuple[float, int] | None:
    """Parse glog MMDD HH:MM:SS.uuuuuu with leap-year and Dec 31 -> Jan 1 awareness."""
    m = _GLOG_TS_RE.match(line)
    if not m:
        return None
    mmdd, hms = m.group(1), m.group(2)
    try:
        dt = datetime.strptime(f"{year}{mmdd} {hms}", "%Y%m%d %H:%M:%S.%f")
        return dt.timestamp(), int(mmdd)
    except ValueError:
        return None


def parse_eviction_log(
    log_path: Path, base_year: int | None = None, *, intervals: list | None = None
) -> dict[str, Any]:
    """Parse [EVICT-TRIGGER] -> [EVICT-RESULT] durations and scan stats,
    correctly handling midnight, leap day (02/29), and year rollover (12/31 -> 01/01).
    """
    empty = {
        "evict_passes": 0,
        "evict_timed_passes": 0,
        "evict_pass_avg_ms": None,
        "evict_pass_max_ms": None,
        "scan_ratio_avg": None,
        "scan_ratio_max": None,
        "moved_pct_avg": None,
        "total_evicted_objects": 0,
    }
    if not log_path.is_file():
        return empty

    cur_year = base_year if base_year is not None else datetime.now().year
    last_mmdd: int | None = None
    start_ts: float | None = None
    durations_ms: list[float] = []
    scan_ratios: list[float] = []
    moved_pcts: list[float] = []
    total_evicted = 0
    passes = 0

    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parsed = _parse_glog_ts(line, cur_year)
        ts: float | None = None
        if parsed is not None:
            ts, mmdd = parsed
            if last_mmdd is not None and last_mmdd >= 1201 and mmdd <= 131:
                cur_year += 1
                reparsed = _parse_glog_ts(line, cur_year)
                if reparsed is not None:
                    ts, mmdd = reparsed
            last_mmdd = mmdd

        if "[EVICT-TRIGGER]" in line:
            if ts is not None:
                start_ts = ts
            continue

        m = _EVICT_RESULT_RE.search(line)
        if m:
            passes += 1
            evicted = int(m.group(1))
            visited = int(m.group(4))
            moved = int(m.group(5))
            total_evicted += evicted
            if evicted > 0:
                scan_ratios.append(visited / evicted)
            if visited > 0:
                moved_pcts.append(moved / visited * 100.0)
            if start_ts is not None and ts is not None and ts >= start_ts:
                dur = (ts - start_ts) * 1000.0
                if dur < 3_600_000.0:
                    durations_ms.append(dur)
                    if intervals is not None:
                        intervals.append((start_ts, ts, evicted, visited))
            start_ts = None

    return {
        "evict_passes": passes,
        "evict_timed_passes": len(durations_ms),
        "evict_pass_avg_ms": round(sum(durations_ms) / len(durations_ms), 2) if durations_ms else None,
        "evict_pass_max_ms": round(max(durations_ms), 2) if durations_ms else None,
        "scan_ratio_avg": round(sum(scan_ratios) / len(scan_ratios), 3) if scan_ratios else None,
        "scan_ratio_max": round(max(scan_ratios), 3) if scan_ratios else None,
        "moved_pct_avg": round(sum(moved_pcts) / len(moved_pcts), 2) if moved_pcts else None,
        "total_evicted_objects": total_evicted,
    }


def _health_ready(metrics_port: int) -> bool:
    conn = http.client.HTTPConnection("127.0.0.1", metrics_port, timeout=0.5)
    try:
        conn.request("GET", "/metrics")
        resp = conn.getresponse()
        resp.read()
        return resp.status == 200
    except OSError:
        return False
    finally:
        conn.close()


def _wait_ready(metrics_port: int, proc: subprocess.Popen[Any], timeout_s: float = 60.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"mooncake_master exited early with code {proc.returncode}")
        if _health_ready(metrics_port):
            return
        time.sleep(0.2)
    raise RuntimeError(f"mooncake_master did not become ready on metrics port {metrics_port}")


def _compute_peak_util_pct(
    util_samples: list[tuple[int, int]],
) -> tuple[float | None, float | None, int]:
    """Compute peak utilization % from in-flight ``(alloc_bytes, cap_bytes)`` pairs.

    Filters to full-capacity samples (``cap == max_cap``) so partial mount at
    startup and segment unmount at teardown cannot fabricate >100% ratios from
    non-atomic ``master_allocated_bytes`` / ``master_total_capacity_bytes``
    scrapes. Any genuine steady-state >100% reading is preserved verbatim and
    counted in ``util_over_100_samples``.
    """
    valid = [(alloc, cap) for alloc, cap in util_samples if cap > 0]
    if not valid:
        return None, None, 0
    peak_cap = max(cap for _, cap in valid)
    steady = [alloc / cap * 100.0 for alloc, cap in valid if cap == peak_cap]
    raw_all = [alloc / cap * 100.0 for alloc, cap in valid]
    raw_peak = round(max(raw_all), 2)
    steady_peak = round(max(steady), 2)
    over_100 = sum(1 for v in steady if v > 100.0)
    if over_100 > 0:
        return steady_peak, raw_peak, over_100
    return steady_peak, None, 0


def _compute_sync_bytes_per_key(
    snapshots: list[tuple[int, int, int, int, int, int, int]]
) -> float | None:
    """Compute synchronized Bytes/key from the median of top peak-key snapshots
    (within 98% of peak_keys, up to 5 samples) to suppress sawtooth eviction
    scrape jitter while preserving same-timestamp (rss / key_count) accuracy.
    """
    valid = [(s[0], s[2]) for s in snapshots if s[0] > 0 and s[2] > 0]
    if not valid:
        return None
    peak_keys = max(k for _, k in valid)
    crest_floor = peak_keys * 0.98
    crest = sorted(
        (pair for pair in valid if pair[1] >= crest_floor),
        key=lambda pair: pair[1],
        reverse=True,
    )[:5]
    ratios = [rss / keys for rss, keys in crest]
    return round(float(statistics.median(ratios)), 1)


def run_observed_pass(
    master_bin: Path,
    bench_bin: Path,
    profile_dir: Path,
    profile_cfg: dict[str, Any],
    bench_cfg: dict[str, Any],
    out_dir: Path,
    rpc_port: int,
    metrics_port: int,
    sampler_so: Path | None = None,
    amplify_override: int | None = None,
    bench_timeout: int | None = None,
    timeline: bool = False,
) -> dict[str, Any]:
    """Run one standalone Master + bench pass to collect synchronized RSS/key-count
    telemetry, /metrics, eviction logs, OR (when sampler_so is set) 99Hz SIGPROF stacks.
    """
    eff_bench_timeout = (
        bench_timeout if bench_timeout is not None else int(bench_cfg.get("bench_timeout_sec", 3600))
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    master_log = out_dir / "master.log"
    bench_log = out_dir / "bench.log"
    result_file = out_dir / "bench_result.json"
    sampler_dir = out_dir / "sampler"

    master_cmd = [
        str(master_bin),
        f"--rpc_port={rpc_port}",
        "--rpc_address=127.0.0.1",
        f"--metrics_port={metrics_port}",
        "--metrics_host=127.0.0.1",
        f"--rpc_thread_num={bench_cfg['rpc_threads']}",
        "--memory_allocator=offset",
        f"--eviction_high_watermark_ratio={profile_cfg['eviction_high_watermark_ratio']}",
        f"--eviction_worker_threads={bench_cfg['eviction_worker_threads']}",
        "--allow_evict_soft_pinned_objects=false",
    ]
    numactl = shutil.which("numactl")
    m_numa = bench_cfg.get("master_numa_node")
    b_numa = bench_cfg.get("bench_numa_node")
    if numactl and m_numa is not None:
        master_cmd = [numactl, f"--cpunodebind={int(m_numa)}", f"--membind={int(m_numa)}", *master_cmd]

    env = sanitized_subprocess_env()
    raw_malloc_conf = bench_cfg.get("master_malloc_conf")
    if raw_malloc_conf is not None:
        if not isinstance(raw_malloc_conf, str):
            raise ValueError("master_malloc_conf must be a string or null")
        malloc_conf = raw_malloc_conf.strip()
        if malloc_conf:
            env["MALLOC_CONF"] = malloc_conf
    if sampler_so is not None and sampler_so.is_file():
        sampler_dir.mkdir(parents=True, exist_ok=True)
        for stale in ("done.marker", "done.marker.tmp", "samples.bin", "maps.txt"):
            (sampler_dir / stale).unlink(missing_ok=True)
        prev_preload = env.get("LD_PRELOAD", "")
        env["LD_PRELOAD"] = f"{sampler_so}:{prev_preload}" if prev_preload else str(sampler_so)
        env["STACK_SAMPLER_OUT"] = str(sampler_dir)
        env["STACK_SAMPLER_HZ"] = "99"
        env["STACK_SAMPLER_TARGET"] = master_bin.name

    amplify = amplify_override if amplify_override is not None else int(profile_cfg["amplify"])
    bench_cmd = [
        str(bench_bin),
        f"--master=127.0.0.1:{rpc_port}",
        f"--model={profile_cfg['name']}",
        f"--profile_dir={profile_dir}",
        f"--seed={bench_cfg['seed']}",
        f"--amplify={amplify}",
        f"--speed={bench_cfg['speed']}",
        f"--clone_spread_us={bench_cfg['clone_spread_us']}",
        f"--segment_bytes={profile_cfg['segment_bytes']}",
        f"--rpc_timeout_ms={bench_cfg['rpc_timeout_ms']}",
        f"--allow_eviction={'true' if profile_cfg['allow_eviction'] else 'false'}",
        f"--result_file={result_file}",
    ]
    if numactl and b_numa is not None:
        bench_cmd = [numactl, f"--cpunodebind={int(b_numa)}", f"--membind={int(b_numa)}", *bench_cmd]

    stop_poll = threading.Event()
    # Store synchronized (rss_bytes, hwm_bytes, key_count, alloc_bytes, cap_bytes, alloc_fail, partial_alloc)
    snapshots: list[tuple[int, int, int, int, int, int, int]] = []
    # Keep (alloc, cap) strictly from in-flight snapshots (never post-exit unmount).
    in_flight_util_samples: list[tuple[int, int]] = []
    run_year = datetime.now().year
    points = []
    next_thp = 0.0

    with open(master_log, "w", encoding="utf-8") as mlog:
        mproc = subprocess.Popen(
            master_cmd,
            stdout=mlog,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )

    def _metric_int(metrics: dict[str, float], key: str) -> int:
        val = metrics.get(key, 0.0)
        return int(val) if math.isfinite(val) else 0

    def _capture_snapshot(*, record_util: bool = True) -> None:
        nonlocal next_thp
        rss, hwm = parse_proc_status_rss(mproc.pid)
        metrics = scrape_prometheus_metrics(metrics_port)
        if metrics is None:
            return
        keys = _metric_int(metrics, "master_key_count")
        alloc = _metric_int(metrics, "master_allocated_bytes")
        cap = _metric_int(metrics, "master_total_capacity_bytes")
        af = _metric_int(metrics, "master_put_start_alloc_failures_total")
        pa = _metric_int(metrics, "master_put_start_partial_allocations_total")
        snapshots.append((rss, hwm, keys, alloc, cap, af, pa))
        if record_util and cap > 0:
            in_flight_util_samples.append((alloc, cap))
        if timeline:
            point = {"time": time.time(), "rss_bytes": rss or None, "keys": metrics.get("master_key_count"),
                     "growth": metrics.get("tracker_slot_growth_total")}
            if time.monotonic() >= next_thp:
                # smaps_rollup walks page tables. Limit it to the diagnostic run.
                try:
                    with open(f"/proc/{mproc.pid}/smaps_rollup") as smaps:
                        for line in smaps:
                            if line.startswith("AnonHugePages:"):
                                point["thp_bytes"] = int(line.split()[1]) * 1024
                                break
                except (OSError, ValueError, IndexError):
                    pass
                next_thp = time.monotonic() + 1
            points.append(point)

    poll_errors: list[BaseException] = []

    def _poll_loop() -> None:
        try:
            while not stop_poll.is_set():
                if mproc.poll() is not None:
                    break
                _capture_snapshot()
                stop_poll.wait(0.10)
        except BaseException as exc:
            poll_errors.append(exc)
            stop_poll.set()

    poll_thread = threading.Thread(target=_poll_loop, daemon=True)
    try:
        _wait_ready(metrics_port, mproc, timeout_s=60.0)
        poll_thread.start()
        with open(bench_log, "w", encoding="utf-8") as blog:
            bproc = subprocess.run(
                bench_cmd,
                stdout=blog,
                stderr=subprocess.STDOUT,
                env=sanitized_subprocess_env(),
                text=True,
                timeout=eff_bench_timeout,
                check=False,
            )

        # Stop polling thread FIRST to eliminate any race with final snapshot.
        stop_poll.set()
        poll_thread.join(timeout=5.0)
        if poll_thread.is_alive():
            raise RuntimeError("telemetry sampler did not stop before final snapshot")
        if poll_errors:
            raise RuntimeError(f"telemetry sampler failed during run: {poll_errors[0]}") from poll_errors[0]
        if mproc.poll() is None:
            _capture_snapshot(record_util=False)

        # Flush SIGPROF sampler via SIGUSR1 before terminating master.
        sampler_flushed = False
        if sampler_so is not None and sampler_so.is_file() and mproc.poll() is None:
            try:
                os.kill(mproc.pid, signal.SIGUSR1)
                deadline = time.monotonic() + 30.0
                while time.monotonic() < deadline and not (sampler_dir / "done.marker").is_file():
                    time.sleep(0.05)
                sampler_flushed = (sampler_dir / "done.marker").is_file()
            except ProcessLookupError:
                sampler_flushed = (sampler_dir / "done.marker").is_file()

        if bproc.returncode != 0:
            tail = bench_log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
            raise RuntimeError(
                f"Observed bench run failed ({bproc.returncode}):\n" + "\n".join(tail)
            )
        if sampler_so is not None and sampler_so.is_file() and not sampler_flushed:
            raise RuntimeError(
                f"SIGPROF sampler did not produce done.marker within timeout in {sampler_dir}"
            )
    finally:
        stop_poll.set()
        if poll_thread.is_alive():
            poll_thread.join(timeout=5.0)
        if mproc.poll() is None:
            raw_stop_timeout = bench_cfg.get("stop_timeout_sec", 3)
            stop_timeout = (
                float(raw_stop_timeout)
                if not isinstance(raw_stop_timeout, bool)
                and isinstance(raw_stop_timeout, (int, float))
                and math.isfinite(float(raw_stop_timeout))
                and float(raw_stop_timeout) > 0
                else 3.0
            )
            try:
                os.killpg(mproc.pid, signal.SIGTERM)
                mproc.wait(timeout=stop_timeout)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(mproc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                mproc.wait(timeout=60)

    intervals = [] if timeline else None
    evict = parse_eviction_log(master_log, base_year=run_year, intervals=intervals)
    if snapshots:
        peak_rss = max(s[0] for s in snapshots)
        peak_hwm = max(s[1] for s in snapshots)
        peak_mem = max(peak_rss, peak_hwm)
        peak_keys = max(s[2] for s in snapshots)
        # Synchronized B/key computed as median across the peak-key crest snapshots
        # (same-timestamp RSS / key_count within 98% of peak_keys).
        sync_bpk = _compute_sync_bytes_per_key(snapshots)
        peak_util, peak_util_raw, util_over_100 = _compute_peak_util_pct(in_flight_util_samples)
        alloc_fail = max(s[5] for s in snapshots)
        partial_alloc = max(s[6] for s in snapshots)
    else:
        peak_mem = 0
        peak_keys = 0
        sync_bpk = None
        peak_util = None
        peak_util_raw = None
        util_over_100 = 0
        alloc_fail = None
        partial_alloc = None

    summary: dict[str, Any] = {
        "telemetry_samples": len(snapshots),
        "peak_rss_bytes": peak_mem if snapshots else None,
        "peak_rss_gib": round(peak_mem / (1024**3), 3) if snapshots else None,
        "peak_key_count": peak_keys if snapshots else None,
        "bytes_per_key": sync_bpk,
        "peak_util_pct": peak_util,
        "alloc_fail": alloc_fail,
        "partial_alloc": partial_alloc,
        **evict,
    }
    if util_over_100 > 0:
        summary["util_over_100_samples"] = util_over_100
        summary["peak_util_raw_pct"] = peak_util_raw
    if result_file.is_file():
        summary["bench_result"] = json.loads(result_file.read_text(encoding="utf-8"))
    if timeline:
        from scripts.timeline import align

        summary["timeline"] = align(
            summary["bench_result"],
            points,
            intervals,
            evict_unpaired=max(0, int(evict.get("evict_passes", 0)) - int(evict.get("evict_timed_passes", 0))),
        )
    if sampler_so is not None and (sampler_dir / "samples.bin").is_file():
        summary["sampler_dir"] = str(sampler_dir)
    (out_dir / "telemetry.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


# ---------------------------------------------------------------------------
# Offline Symbolization of SIGPROF Samples + Subsystem Breakdown + Diff SVG
# ---------------------------------------------------------------------------


def _parse_maps(maps_path: Path) -> list[tuple[int, int, int, str]]:
    mappings: list[tuple[int, int, int, str]] = []
    if not maps_path.is_file():
        return mappings
    for line in maps_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split(None, 5)
        if len(parts) < 5:
            continue
        perms = parts[1]
        if "x" not in perms:
            continue
        start_s, end_s = parts[0].split("-")
        start = int(start_s, 16)
        end = int(end_s, 16)
        offset = int(parts[2], 16)
        path = parts[5].strip() if len(parts) >= 6 else "[anon]"
        mappings.append((start, end, offset, path))
    mappings.sort(key=lambda x: x[0])
    return mappings


def _read_samples_bin(bin_path: Path) -> list[list[int]]:
    stacks: list[list[int]] = []
    if not bin_path.is_file():
        return stacks
    data = bin_path.read_bytes()
    pos = 0
    n = len(data)
    while pos < n:
        if pos + 4 > n:
            raise RuntimeError(f"Truncated sample header in {bin_path} at byte {pos}/{n}")
        (depth,) = struct.unpack_from("<I", data, pos)
        pos += 4
        if depth == 0 or depth > 64 or pos + depth * 8 > n:
            raise RuntimeError(
                f"Corrupted or truncated sample record in {bin_path} at byte {pos}/{n} (depth={depth})"
            )
        pcs = list(struct.unpack_from(f"<{depth}Q", data, pos))
        pos += depth * 8
        stacks.append(pcs)
    return stacks


def _elf_is_pie_or_dyn(path: str) -> bool:
    if path.endswith(".so") or ".so." in path:
        return True
    try:
        with open(path, "rb") as f:
            hdr = f.read(18)
        if len(hdr) >= 18 and hdr[:4] == b"\x7fELF":
            e_type = struct.unpack_from("<H", hdr, 16)[0]
            return e_type == 3
    except OSError:
        pass
    return False


def _load_nm_symbols(path: str, dynamic: bool = False) -> tuple[list[int], list[int], list[str]]:
    cmd = ["nm", "-C", "-S", "--defined-only", "-n"]
    if dynamic:
        cmd.insert(1, "-D")
    cmd.append(path)
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return [], [], []
    sym_addrs: list[int] = []
    sym_sizes: list[int] = []
    sym_names: list[str] = []
    for line in proc.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4:
            addr_s, size_s, kind, name = parts
            if kind not in ("t", "T", "w", "W", "u", "i"):
                continue
            try:
                sym_addrs.append(int(addr_s, 16))
                sym_sizes.append(int(size_s, 16))
                sym_names.append(name.strip())
            except ValueError:
                continue
        elif len(parts) == 3:
            addr_s, kind, name = parts
            if kind not in ("t", "T", "w", "W", "u", "i"):
                continue
            try:
                sym_addrs.append(int(addr_s, 16))
                sym_sizes.append(0)
                sym_names.append(name.strip())
            except ValueError:
                continue
    return sym_addrs, sym_sizes, sym_names


def _symbolize_module(path: str, rel_addrs: set[int]) -> dict[int, str]:
    resolved: dict[int, str] = {}
    if not rel_addrs or not os.path.isfile(path):
        return resolved

    addr_list = sorted(rel_addrs)
    for dynamic, fallback_dist in ((False, 0x8000), (True, 0x200)):
        unresolved = [a for a in addr_list if a not in resolved]
        if not unresolved:
            break
        sym_addrs, sym_sizes, sym_names = _load_nm_symbols(path, dynamic=dynamic)
        if not sym_addrs:
            continue
        for addr in unresolved:
            idx = bisect.bisect_right(sym_addrs, addr) - 1
            if idx < 0:
                continue
            dist = addr - sym_addrs[idx]
            sz = sym_sizes[idx]
            if sz > 0:
                if dist < sz:
                    resolved[addr] = sym_names[idx]
            elif dist < fallback_dist:
                resolved[addr] = sym_names[idx]

    base_name = os.path.basename(path)
    for addr in addr_list:
        if addr not in resolved:
            resolved[addr] = f"[{base_name}]"
    return resolved


def _parse_done_marker(marker_path: Path) -> tuple[int, int]:
    """Parse done.marker and return (expected_samples, expected_bytes).
    Raises RuntimeError if missing, malformed, or declaring zero samples/bytes.
    """
    if not marker_path.is_file():
        raise RuntimeError(f"Missing done.marker at {marker_path}; refusing incomplete profile")
    meta: dict[str, int] = {}
    for raw_line in marker_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if "=" in line:
            k, v = line.split("=", 1)
            try:
                meta[k.strip()] = int(v.strip())
            except ValueError as exc:
                raise RuntimeError(f"Malformed done.marker entry '{line}' in {marker_path}") from exc
    if "samples" not in meta or "bytes" not in meta:
        raise RuntimeError(f"Incomplete done.marker in {marker_path}: missing samples/bytes fields")
    expected_samples = meta["samples"]
    expected_bytes = meta["bytes"]
    if expected_samples <= 0 or expected_bytes <= 0:
        raise RuntimeError(
            f"Empty profile recorded in {marker_path} (samples={expected_samples}, bytes={expected_bytes})"
        )
    return expected_samples, expected_bytes


def symbolize_sampler_dir(sampler_dir: Path) -> Counter[str]:
    """Convert raw samples.bin + maps.txt into full-symbol folded stacks.
    Requires done.marker with matching exact sample count and byte length,
    rejecting missing, empty, or whole-record-boundary truncated files.
    """
    expected_samples, expected_bytes = _parse_done_marker(sampler_dir / "done.marker")
    maps_path = sampler_dir / "maps.txt"
    samples_path = sampler_dir / "samples.bin"
    if not samples_path.is_file():
        raise RuntimeError(f"Missing samples.bin in {sampler_dir}")
    actual_bytes = samples_path.stat().st_size
    if actual_bytes == 0 or actual_bytes != expected_bytes:
        raise RuntimeError(
            f"samples.bin byte-length mismatch in {sampler_dir}: "
            f"actual={actual_bytes} != expected={expected_bytes}"
        )
    maps = _parse_maps(maps_path)
    if not maps:
        raise RuntimeError(f"Missing or empty maps.txt in {sampler_dir}")
    raw_stacks = _read_samples_bin(samples_path)
    if len(raw_stacks) != expected_samples:
        raise RuntimeError(
            f"samples.bin record-count mismatch in {sampler_dir}: "
            f"actual={len(raw_stacks)} != expected={expected_samples}"
        )

    starts = [m[0] for m in maps]
    pie_cache: dict[str, bool] = {}

    def _lookup(pc: int) -> tuple[str, int]:
        idx = bisect.bisect_right(starts, pc) - 1
        if idx < 0:
            return "[unknown]", pc
        start, end, offset, path = maps[idx]
        if pc >= end:
            return "[unknown]", pc
        if path.startswith("["):
            return path, 0
        if path not in pie_cache:
            pie_cache[path] = _elf_is_pie_or_dyn(path)
        rel = (pc - start + offset) if pie_cache[path] else pc
        return path, rel

    by_module: dict[str, set[int]] = defaultdict(set)
    mapped_stacks: list[list[tuple[str, int]]] = []
    for pcs in raw_stacks:
        frames = [_lookup(pc) for pc in pcs]
        for path, rel in frames:
            if not path.startswith("["):
                by_module[path].add(rel)
        mapped_stacks.append(frames)

    sym_table: dict[tuple[str, int], str] = {}
    for path, addrs in by_module.items():
        res = _symbolize_module(path, addrs)
        for rel, fn in res.items():
            sym_table[(path, rel)] = fn

    folded: Counter[str] = Counter()
    for frames in mapped_stacks:
        names: list[str] = []
        for path, rel in reversed(frames):
            if path.startswith("["):
                name = path
            else:
                name = sym_table.get((path, rel), f"[{os.path.basename(path)}]")
            names.append(name.replace(";", ":"))
        if names:
            folded[";".join(names)] += 1

    folded_path = sampler_dir / "folded.txt"
    with open(folded_path, "w", encoding="utf-8") as f:
        for stack, cnt in folded.most_common():
            f.write(f"{stack} {cnt}\n")
    return folded


def analyze_folded_pair(
    base_folded: Counter[str], cur_folded: Counter[str]
) -> dict[str, Any]:
    """Compute subsystem breakdown, top self/inclusive hotspots, and A/B deltas
    (in percentage points, pp) using full symbol names before truncating for display.
    """
    base_total = sum(base_folded.values())
    cur_total = sum(cur_folded.values())

    def _stats(folded: Counter[str], total: int) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
        subsys: Counter[str] = Counter()
        self_cnt: Counter[str] = Counter()
        inc_cnt: Counter[str] = Counter()
        if total <= 0:
            return {}, {}, {}
        for stack, cnt in folded.items():
            frames = stack.split(";")
            leaf = frames[-1]
            self_cnt[leaf] += cnt
            subsys[classify_symbol(leaf)] += cnt
            for fn in set(frames):
                inc_cnt[fn] += cnt
        return (
            {k: v / total * 100.0 for k, v in subsys.items()},
            {k: v / total * 100.0 for k, v in self_cnt.items()},
            {k: v / total * 100.0 for k, v in inc_cnt.items()},
        )

    base_sub, base_self, base_inc = _stats(base_folded, base_total)
    cur_sub, cur_self, cur_inc = _stats(cur_folded, cur_total)

    all_subsys = sorted(
        set(base_sub) | set(cur_sub),
        key=lambda k: cur_sub.get(k, 0.0),
        reverse=True,
    )
    subsystem_rows = [
        {
            "subsystem": s,
            "cur_pct": round(cur_sub.get(s, 0.0), 2),
            "base_pct": round(base_sub.get(s, 0.0), 2),
            "delta_pct": round(cur_sub.get(s, 0.0) - base_sub.get(s, 0.0), 2),
        }
        for s in all_subsys
    ]

    top_self = sorted(cur_self.items(), key=lambda x: x[1], reverse=True)[:20]
    top_self_rows = [
        {
            "function": shorten_symbol(fn, max_len=100),
            "self_pct": round(pct, 2),
            "inc_pct": round(cur_inc.get(fn, pct), 2),
            "delta_self_pct": round(pct - base_self.get(fn, 0.0), 2),
        }
        for fn, pct in top_self
    ]

    core_inc = [
        (fn, pct)
        for fn, pct in cur_inc.items()
        if any(
            tok in fn
            for tok in ("mooncake::", "coro_rpc::", "struct_pack::", "libjemalloc", "eviction::")
        )
    ]
    core_inc.sort(key=lambda x: x[1], reverse=True)
    top_inc_rows = [
        {
            "function": shorten_symbol(fn, max_len=100),
            "inc_pct": round(pct, 2),
            "self_pct": round(cur_self.get(fn, 0.0), 2),
            "delta_inc_pct": round(pct - base_inc.get(fn, 0.0), 2),
        }
        for fn, pct in core_inc[:20]
    ]

    all_fns = set(base_self) | set(cur_self)
    deltas = [
        {
            "function": shorten_symbol(fn, max_len=100),
            "base_pct": round(base_self.get(fn, 0.0), 2),
            "cur_pct": round(cur_self.get(fn, 0.0), 2),
            "delta_pct": round(cur_self.get(fn, 0.0) - base_self.get(fn, 0.0), 2),
        }
        for fn in all_fns
    ]
    top_increases = sorted(
        [d for d in deltas if d["delta_pct"] > 0.05],
        key=lambda d: d["delta_pct"],
        reverse=True,
    )[:15]
    top_decreases = sorted(
        [d for d in deltas if d["delta_pct"] < -0.05],
        key=lambda d: d["delta_pct"],
    )[:10]

    return {
        "base_samples": base_total,
        "cur_samples": cur_total,
        "subsystems": subsystem_rows,
        "top_self": top_self_rows,
        "top_inclusive": top_inc_rows,
        "top_increases": top_increases,
        "top_decreases": top_decreases,
    }


def _diff_color(delta_pp: float) -> str:
    if abs(delta_pp) < 0.05:
        return "rgb(238,238,238)"
    mag = min(abs(delta_pp) / 5.0, 1.0)
    shade = int(235 - mag * 155)
    if delta_pp > 0:
        return f"rgb(245,{shade},{shade})"
    return f"rgb({shade},{shade},245)"


def render_diff_flamegraph_svg(
    base_folded: Counter[str],
    cur_folded: Counter[str],
    title: str,
    out_svg: Path,
    width: int = 1280,
) -> bool:
    """Render a self-contained interactive Diff FlameGraph SVG with click-to-zoom.
    Returns False if either side lacks sufficient samples.
    """
    base_total = sum(base_folded.values())
    cur_total = sum(cur_folded.values())
    if base_total == 0 or cur_total == 0:
        return False

    node_base: defaultdict[tuple[str, ...], float] = defaultdict(float)
    node_cur: defaultdict[tuple[str, ...], float] = defaultdict(float)
    children: defaultdict[tuple[str, ...], set[tuple[str, ...]]] = defaultdict(set)

    for stack, cnt in cur_folded.items():
        pct = cnt / cur_total * 100.0
        parts = stack.split(";")
        prefix: tuple[str, ...] = ()
        node_cur[prefix] += pct
        for part in parts:
            nxt = prefix + (part,)
            children[prefix].add(nxt)
            node_cur[nxt] += pct
            prefix = nxt

    for stack, cnt in base_folded.items():
        pct = cnt / base_total * 100.0
        parts = stack.split(";")
        prefix = ()
        node_base[prefix] += pct
        for part in parts:
            nxt = prefix + (part,)
            if nxt in node_cur:
                node_base[nxt] += pct
            prefix = nxt

    rects: list[tuple[int, float, float, str, float, float]] = []
    max_depth = 0
    pad_x = 12.0
    usable_w = width - 2 * pad_x

    def _walk(node: tuple[str, ...], depth: int, x0: float, w: float) -> None:
        nonlocal max_depth
        if depth > max_depth:
            max_depth = depth
        cur_p = node_cur.get(node, 0.0)
        base_p = node_base.get(node, 0.0)
        label = "all" if not node else shorten_symbol(node[-1], max_len=110)
        rects.append((depth, x0, w, label, cur_p, cur_p - base_p))

        kids = sorted(children.get(node, set()), key=lambda k: k[-1])
        cursor = x0
        for kid in kids:
            kid_pct = node_cur.get(kid, 0.0)
            if kid_pct < 0.15:
                continue
            kw = usable_w * (kid_pct / 100.0)
            if kw < 1.2:
                continue
            _walk(kid, depth + 1, cursor, kw)
            cursor += kw

    _walk((), 0, pad_x, usable_w)

    row_h = 17
    top_margin = 52
    bottom_margin = 28
    height = top_margin + (max_depth + 2) * row_h + bottom_margin

    svg_lines = [
        '<?xml version="1.0" standalone="no"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace">',
        "<style>",
        "  .frame rect { stroke: #ffffff; stroke-width: 0.5; cursor: pointer; }",
        "  .frame:hover rect { stroke: #222222; stroke-width: 1.1; }",
        "  .frame text { font-size: 11px; fill: #1a1a1a; pointer-events: none; }",
        "  .title { font-size: 15px; font-weight: 700; fill: #111827; }",
        "  .subtitle { font-size: 11px; fill: #4b5563; }",
        "  #status { font-size: 12px; fill: #111827; }",
        "</style>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#fafafa"/>',
        f'<text class="title" x="{pad_x}" y="22">{html.escape(title)}</text>',
        f'<text class="subtitle" x="{pad_x}" y="39">'
        f"Width = current CPU% ({cur_total} samples) | "
        f"Color = delta vs base ({base_total} samples, in pp): "
        f"red = increased, blue = decreased</text>",
    ]

    for depth, x0, w, label, cur_p, delta_pp in rects:
        y = height - bottom_margin - (depth + 1) * row_h
        fill = _diff_color(delta_pp)
        sign = "+" if delta_pp >= 0 else ""
        tip = f"{label} — cur {cur_p:.2f}% ({sign}{delta_pp:.2f}pp vs base)"
        max_chars = int((w - 6) / 6.6)
        short = ""
        if max_chars >= 4:
            short = label if len(label) <= max_chars else label[: max_chars - 2] + ".."
        svg_lines.append(
            f'<g class="frame" data-info="{html.escape(tip, quote=True)}">'
            f"<title>{html.escape(tip)}</title>"
            f'<rect x="{x0:.1f}" y="{y:.1f}" width="{w:.1f}" height="{row_h - 1}" rx="1.5" fill="{fill}"/>'
            + (
                f'<text x="{x0 + 3:.1f}" y="{y + row_h - 5:.1f}">{html.escape(short)}</text>'
                if short
                else ""
            )
            + "</g>"
        )

    svg_lines.extend(
        [
            f'<text id="status" x="{pad_x}" y="{height - 8}">Hover any frame to inspect | Click a frame to zoom | Click here to reset zoom</text>',
            "<script><![CDATA[",
            f"const padX = {pad_x}, usableW = {usable_w};",
            "const st = document.getElementById('status');",
            "const frames = Array.from(document.querySelectorAll('.frame')).map(g => {",
            "  const r = g.querySelector('rect');",
            "  const t = g.querySelector('text');",
            "  return { g, r, t, x: +r.getAttribute('x'), w: +r.getAttribute('width'), y: +r.getAttribute('y'), full: g.dataset.info.split(' — ')[0] };",
            "});",
            "function updateView(zx, zw, zy) {",
            "  const scale = usableW / Math.max(zw, 1);",
            "  frames.forEach(f => {",
            "    if (f.y <= zy && (f.x + f.w <= zx + 0.01 || f.x >= zx + zw - 0.01)) { f.g.style.display = 'none'; return; }",
            "    f.g.style.display = '';",
            "    const nx = padX + Math.max(0, f.x - zx) * scale;",
            "    const nx2 = padX + Math.min(zw, f.x + f.w - zx) * scale;",
            "    const nw = Math.max(0.5, nx2 - nx);",
            "    f.r.setAttribute('x', nx.toFixed(1));",
            "    f.r.setAttribute('width', nw.toFixed(1));",
            "    if (f.t) {",
            "      f.t.setAttribute('x', (nx + 3).toFixed(1));",
            "      const mc = Math.floor((nw - 6) / 6.6);",
            "      f.t.textContent = mc >= 4 ? (f.full.length <= mc ? f.full : f.full.slice(0, mc - 2) + '..') : '';",
            "    }",
            "  });",
            "}",
            "frames.forEach(f => {",
            "  f.g.addEventListener('mouseenter', () => { st.textContent = f.g.dataset.info; });",
            "  f.g.addEventListener('click', () => { updateView(f.x, f.w, f.y); });",
            "});",
            "st.style.cursor = 'pointer';",
            "st.addEventListener('click', () => { updateView(padX, usableW, 1e9); st.textContent = 'Zoom reset. Hover any frame to inspect | Click a frame to zoom'; });",
            "]]></script>",
            "</svg>",
        ]
    )
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text("\n".join(svg_lines) + "\n", encoding="utf-8")
    return True
