#!/usr/bin/env python3
"""Main orchestrator for the Mooncake Master Daily/Weekly A/B Benchmark Tracker.

Flow:
1. Acquire flock & wait for clean host load
2. Sync upstream/main & resolve (base, head) commits
3. Build/reuse cached mooncake_master & master_trace_bench (ccache + jemalloc + RelWithDebInfo)
4. Run clean interleaved A/B gate across all configured profiles (reusing upstream master_trace_runner.py)
5. On REGRESSION: re-run to confirm; if confirmed and multiple store commits exist, auto-bisect
6. Run isolated post-gate telemetry & 99Hz SIGPROF CPU profiling pass + Diff FlameGraph SVG
7. Append history/history.jsonl, plot trend charts, run evidence-bound triage, render English Markdown
8. Push artifacts to tracker repo & update/post rolling monthly upstream GitHub Issue
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_manager import BuildArtifact, BuildManager  # noqa: E402
from scripts.llm_triage import generate_triage  # noqa: E402
from scripts.perf_profiler import (  # noqa: E402
    analyze_folded_pair,
    render_diff_flamegraph_svg,
    run_observed_pass,
    symbolize_sampler_dir,
)
from scripts.plot_trends import generate_trend_charts, load_history  # noqa: E402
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

VERDICT_PRIORITY = ("invalid", "regression", "inconclusive", "pass")


def worst_verdict(verdicts: list[str]) -> str:
    for v in VERDICT_PRIORITY:
        if v in verdicts:
            return v
    return "invalid"


def pct_delta(base: float, cur: float) -> float:
    if base <= 0:
        return 0.0
    return round((cur - base) / base * 100.0, 2)


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_free_port_base(start_port: int, count: int = 2, metrics_offset: int = 1000) -> int:
    """Find a starting RPC port p where p..p+count-1 and their +metrics_offset
    metrics ports are all free on 127.0.0.1.
    """
    for candidate in range(start_port, 60000, max(count, 2)):
        ports = [candidate + i for i in range(count)] + [
            candidate + metrics_offset + i for i in range(count)
        ]
        if all(1 <= pt <= 65535 and _port_free(pt) for pt in ports):
            return candidate
    raise RuntimeError(f"Could not find {count} free port pairs starting at {start_port}")


def wait_for_low_load(max_load: float, max_wait_sec: int) -> None:
    if max_load <= 0 or not hasattr(os, "getloadavg"):
        return
    deadline = time.monotonic() + max_wait_sec
    while True:
        load1 = os.getloadavg()[0]
        if load1 <= max_load:
            return
        if time.monotonic() >= deadline:
            print(
                f"[daily] warning: host 1m load is still {load1:.1f} (> {max_load}), proceeding anyway",
                flush=True,
            )
            return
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        print(f"[profiler] warning: failed to build libstack_sampler.so:\n{proc.stderr}", flush=True)
        return None
    return so


def _maybe_numa_wrapper(
    binary: Path, numa_node: int | None, wrapper_dir: Path, label: str
) -> Path:
    """Wrap a binary in `exec numactl --cpunodebind=N --membind=N` when numactl
    is available, so upstream master_trace_runner.py can run NUMA-pinned without
    patching upstream scripts.
    """
    numactl = shutil.which("numactl")
    if not numactl or numa_node is None:
        return binary
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    wrapper = wrapper_dir / f"{label}-numa{numa_node}.sh"
    wrapper.write_text(
        f'#!/usr/bin/env bash\nexec "{numactl}" --cpunodebind={numa_node} --membind={numa_node} "{binary}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper


def run_ab_profile(
    base_art: BuildArtifact,
    head_art: BuildArtifact,
    profile_cfg: dict[str, Any],
    bench_cfg: dict[str, Any],
    out_dir: Path,
    base_port: int,
    runs_override: int | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Run upstream master_trace_runner.py for one profile and return
    (verdict, baseline_json, current_json, gate_json).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    gate_path = out_dir / "gate.json"
    gate_path.unlink(missing_ok=True)
    runs = runs_override if runs_override is not None else int(bench_cfg["runs"])

    wrap_dir = out_dir / "numa-wrappers"
    m_numa = bench_cfg.get("master_numa_node")
    b_numa = bench_cfg.get("bench_numa_node")
    base_master = _maybe_numa_wrapper(base_art.master_bin, m_numa, wrap_dir, "base-master")
    cur_master = _maybe_numa_wrapper(head_art.master_bin, m_numa, wrap_dir, "cur-master")
    bench_exe = _maybe_numa_wrapper(head_art.bench_bin, b_numa, wrap_dir, "bench")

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
        f"--speed={bench_cfg['speed']}",
        f"--clone-spread-us={bench_cfg['clone_spread_us']}",
        f"--segment-bytes={profile_cfg['segment_bytes']}",
        f"--rpc-timeout-ms={bench_cfg['rpc_timeout_ms']}",
        f"--rpc-threads={bench_cfg['rpc_threads']}",
        f"--eviction-worker-threads={bench_cfg['eviction_worker_threads']}",
        f"--eviction-high-watermark-ratio={profile_cfg['eviction_high_watermark_ratio']}",
        f"--runs={runs}",
        f"--base-port={base_port}",
        f"--current-port={base_port + 1}",
        "--allow-eviction" if profile_cfg["allow_eviction"] else "--no-allow-eviction",
    ]
    print(
        f"[bench] A/B {profile_cfg['name']} (amplify={profile_cfg['amplify']}, runs={runs}, ports={base_port}/{base_port+1})",
        flush=True,
    )
    proc = subprocess.run(cmd, check=False)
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
    verdict = gate.get("verdict", "invalid")
    if proc.returncode not in (0, 1, 3) or not gate:
        verdict = "invalid"
    return verdict, baseline, current, gate


def bisect_regression(
    builder: BuildManager,
    base_art: BuildArtifact,
    head_art: BuildArtifact,
    profile_cfg: dict[str, Any],
    bench_cfg: dict[str, Any],
    store_commits: list[dict[str, Any]],
    work_dir: Path,
    base_port: int,
) -> dict[str, Any] | None:
    """Binary-search store_commits (newest-first) to pinpoint the culprit commit."""
    if len(store_commits) <= 1:
        if len(store_commits) == 1:
            c = store_commits[0]
            return {
                "culprit_sha": c["sha"],
                "culprit_short": c["short_sha"],
                "culprit_subject": c["subject"],
                "steps": 0,
            }
        return None

    # Order oldest -> newest
    ordered = list(reversed(store_commits))
    lo, hi = 0, len(ordered) - 1
    max_steps = int(bench_cfg.get("max_bisect_steps", 5))
    steps = 0
    while lo < hi and steps < max_steps:
        mid = (lo + hi) // 2
        cand = ordered[mid]
        steps += 1
        print(
            f"[bisect] step {steps}: testing {cand['short_sha']} ({cand['subject'][:60]})",
            flush=True,
        )
        try:
            mid_art = builder.ensure_built(cand["sha"], require_bench=False)
            verdict, _, _, _ = run_ab_profile(
                base_art=base_art,
                head_art=BuildArtifact(
                    sha=mid_art.sha,
                    short_sha=mid_art.short_sha,
                    master_bin=mid_art.master_bin,
                    bench_bin=head_art.bench_bin,
                    runner_script=head_art.runner_script,
                    gate_script=head_art.gate_script,
                    profile_dir=head_art.profile_dir,
                    jemalloc_linked=mid_art.jemalloc_linked,
                    build_seconds=mid_art.build_seconds,
                    from_cache=mid_art.from_cache,
                ),
                profile_cfg=profile_cfg,
                bench_cfg=bench_cfg,
                out_dir=work_dir / f"bisect-{steps}-{cand['short_sha']}",
                base_port=base_port + 20 + steps * 2,
                runs_override=3,
            )
        except Exception as exc:
            print(f"[bisect] step {steps} failed ({exc}); aborting bisect", flush=True)
            return None
        if verdict == "regression":
            hi = mid
        else:
            lo = mid + 1

    culprit = ordered[lo]
    return {
        "culprit_sha": culprit["sha"],
        "culprit_short": culprit["short_sha"],
        "culprit_subject": culprit["subject"],
        "steps": steps,
    }


def _extract_profile_summary(
    profile_cfg: dict[str, Any],
    verdict: str,
    base: dict[str, Any],
    cur: dict[str, Any],
    gate: dict[str, Any],
    base_tel: dict[str, Any],
    cur_tel: dict[str, Any],
) -> dict[str, Any]:
    def _lat_ms(rep: dict[str, Any], op: str, pct: str) -> float:
        return round(float(rep.get(f"{op}_latency_us", {}).get(pct, 0.0)) / 1000.0, 3)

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

    b_bpk = float(base_tel.get("bytes_per_key", 0.0))
    c_bpk = float(cur_tel.get("bytes_per_key", 0.0))
    b_ev_max = float(base_tel.get("evict_pass_max_ms", 0.0))
    c_ev_max = float(cur_tel.get("evict_pass_max_ms", 0.0))

    return {
        "name": profile_cfg["name"],
        "amplify": int(profile_cfg["amplify"]),
        "allow_eviction": bool(profile_cfg["allow_eviction"]),
        "verdict": verdict,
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
        "base_peak_rss_gib": float(base_tel.get("peak_rss_gib", 0.0)),
        "cur_peak_rss_gib": float(cur_tel.get("peak_rss_gib", 0.0)),
        "base_bytes_per_key": b_bpk,
        "cur_bytes_per_key": c_bpk,
        "bpk_delta_pct": pct_delta(b_bpk, c_bpk),
        "base_peak_util_pct": float(base_tel.get("peak_util_pct", 0.0)),
        "cur_peak_util_pct": float(cur_tel.get("peak_util_pct", 0.0)),
        "base_evict_passes": int(base_tel.get("evict_passes", 0)),
        "cur_evict_passes": int(cur_tel.get("evict_passes", 0)),
        "base_evict_pass_max_ms": b_ev_max,
        "cur_evict_pass_max_ms": c_ev_max,
        "evict_max_delta_pct": pct_delta(b_ev_max, c_ev_max),
        "cur_scan_ratio_avg": float(cur_tel.get("scan_ratio_avg", 0.0)),
        "cur_scan_ratio_max": float(cur_tel.get("scan_ratio_max", 0.0)),
        "cur_moved_pct_avg": float(cur_tel.get("moved_pct_avg", 0.0)),
        "cur_alloc_fail": int(cur_tel.get("alloc_fail", 0)),
        "cur_partial_alloc": int(cur_tel.get("partial_alloc", 0)),
        "gate_summary": gate.get("checks", []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Mooncake Master A/B benchmark tracker")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config" / "bench.yaml")
    parser.add_argument("--base", default=None, help="Explicit base commit SHA/ref")
    parser.add_argument("--head", default=None, help="Explicit head commit SHA/ref")
    parser.add_argument("--dry-run", action="store_true", help="Do not push or post GitHub issues")
    parser.add_argument("--no-issue", action="store_true", help="Push tracker artifacts, skip upstream issue")
    parser.add_argument("--target-issue-repo", default=None, help="Override repo for GitHub Issue publishing")
    parser.add_argument("--smoke", action="store_true", help="Run only first profile with runs=1 for quick verification")
    args = parser.parse_args()

    cfg = load_config(args.config)
    work_dir = Path(os.path.expanduser(cfg["paths"]["work_dir"])).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    lock_file = work_dir / "daily.lock"

    lock_fd = open(lock_file, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"[daily] another run is already holding {lock_file}; exiting.", file=sys.stderr)
        return 0

    t_start = time.monotonic()
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    month_str = now.strftime("%Y-%m")
    ts_compact = now.strftime("%Y%m%d-%H%M%S")

    wait_for_low_load(
        float(cfg["run_policy"].get("max_host_load_1m", 60.0)),
        int(cfg["run_policy"].get("max_load_wait_sec", 900)),
    )

    builder = BuildManager(cfg)
    builder.sync_upstream()

    history_path = REPO_ROOT / "history" / "history.jsonl"
    history_rows = load_history(history_path, max_points=365)

    head_sha = builder.resolve_rev(args.head) if args.head else builder.resolve_head()
    if args.base:
        base_sha = builder.resolve_rev(args.base)
    elif history_rows:
        base_sha = builder.resolve_rev(history_rows[-1]["head_sha"])
    else:
        base_sha = builder.resolve_commit_hours_ago(24)
        if base_sha == head_sha:
            # First ever run: pick parent commit so initial report demonstrates real A/B delta.
            base_sha = builder.resolve_rev(f"{head_sha}~1")

    base_short = base_sha[:8]
    head_short = head_sha[:8]
    run_id = f"{'smoke' if args.smoke else cfg['schedule_mode']}-{ts_compact}-{base_short}_vs_{head_short}"
    run_work_dir = work_dir / "runs" / run_id
    run_work_dir.mkdir(parents=True, exist_ok=True)

    print(f"[daily] run_id={run_id} base={base_short} head={head_short}", flush=True)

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

    bench_cfg = dict(cfg["benchmark"])
    profiles = list(bench_cfg["profiles"])
    if args.smoke:
        profiles = profiles[:1]
        bench_cfg["runs"] = 1
        profiles[0] = dict(profiles[0], amplify=1)

    sampler_so = ensure_sampler_built(REPO_ROOT)

    profile_summaries: dict[str, Any] = {}
    verdicts: list[str] = []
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

        # Confirm regression with an independent retry before raising alert.
        if (
            verdict == "regression"
            and bench_cfg.get("confirm_regression", True)
            and not args.smoke
        ):
            print(f"[daily] {pcfg['name']} returned REGRESSION; running confirmation pass...", flush=True)
            confirm_port = pick_free_port_base(p_port + 2, count=2, metrics_offset=1000)
            verdict2, base_json2, cur_json2, gate_json2 = run_ab_profile(
                base_art=base_art,
                head_art=head_art,
                profile_cfg=pcfg,
                bench_cfg=bench_cfg,
                out_dir=run_work_dir / "ab-confirm" / pcfg["name"],
                base_port=confirm_port,
            )
            verdict, base_json, cur_json, gate_json = verdict2, base_json2, cur_json2, gate_json2
            if (
                verdict == "regression"
                and bench_cfg.get("auto_bisect", True)
                and bisect_result is None
                and len(store_commits) >= 1
            ):
                bisect_port = pick_free_port_base(base_port + 100, count=2, metrics_offset=1000)
                bisect_result = bisect_regression(
                    builder=builder,
                    base_art=base_art,
                    head_art=head_art,
                    profile_cfg=pcfg,
                    bench_cfg=bench_cfg,
                    store_commits=store_commits,
                    work_dir=run_work_dir / "bisect",
                    base_port=bisect_port,
                )

        # Isolated post-gate telemetry pass (RSS, /metrics, eviction logs; no SIGPROF except on perf_profile)
        is_perf_profile = pcfg["name"] == bench_cfg.get("perf_profile", "fast25-toolagent")
        obs_sampler = sampler_so if is_perf_profile else None
        obs_amplify = (
            int(bench_cfg["perf_amplify"])
            if is_perf_profile and "perf_amplify" in bench_cfg and not args.smoke
            else int(pcfg["amplify"])
        )
        print(
            f"[telemetry] observed pass for {pcfg['name']} (sampler={'on' if obs_sampler else 'off'})",
            flush=True,
        )
        obs_base_dir = run_work_dir / "obs" / pcfg["name"] / "base"
        obs_cur_dir = run_work_dir / "obs" / pcfg["name"] / "current"
        obs_port = pick_free_port_base(base_port + 200 + idx * 4, count=2, metrics_offset=1000)
        base_tel = run_observed_pass(
            master_bin=base_art.master_bin,
            bench_bin=head_art.bench_bin,
            profile_dir=head_art.profile_dir,
            profile_cfg=pcfg,
            bench_cfg=bench_cfg,
            out_dir=obs_base_dir,
            rpc_port=obs_port,
            metrics_port=obs_port + 1000,
            sampler_so=obs_sampler,
            amplify_override=obs_amplify,
        )
        cur_tel = run_observed_pass(
            master_bin=head_art.master_bin,
            bench_bin=head_art.bench_bin,
            profile_dir=head_art.profile_dir,
            profile_cfg=pcfg,
            bench_cfg=bench_cfg,
            out_dir=obs_cur_dir,
            rpc_port=obs_port + 1,
            metrics_port=obs_port + 1001,
            sampler_so=obs_sampler,
            amplify_override=obs_amplify,
        )

        verdicts.append(verdict)
        profile_summaries[pcfg["name"]] = _extract_profile_summary(
            pcfg, verdict, base_json, cur_json, gate_json, base_tel, cur_tel
        )

    # Symbolize SIGPROF stacks & build interactive Diff FlameGraph SVG
    perf_profile = bench_cfg.get("perf_profile", profiles[0]["name"])
    if perf_profile not in profile_summaries:
        perf_profile = profiles[0]["name"]
    profiling_data: dict[str, Any] | None = None
    flamegraph_rel_docs: str | None = None
    base_sampler_dir = run_work_dir / "obs" / perf_profile / "base" / "sampler"
    cur_sampler_dir = run_work_dir / "obs" / perf_profile / "current" / "sampler"
    if (base_sampler_dir / "samples.bin").is_file() and (cur_sampler_dir / "samples.bin").is_file():
        print(f"[profiler] symbolizing {perf_profile} base & current stacks...", flush=True)
        base_folded = symbolize_sampler_dir(base_sampler_dir)
        cur_folded = symbolize_sampler_dir(cur_sampler_dir)
        profiling_data = analyze_folded_pair(base_folded, cur_folded)
        if profiling_data["cur_samples"] > 0:
            svg_name = f"diff-flamegraph-{perf_profile}.svg"
            docs_svg = REPO_ROOT / "docs" / date_str / svg_name
            render_diff_flamegraph_svg(
                base_folded=base_folded,
                cur_folded=cur_folded,
                title=f"Mooncake Master Diff FlameGraph ({perf_profile}: {base_short} -> {head_short})",
                out_svg=docs_svg,
            )
            flamegraph_rel_docs = f"{date_str}/{svg_name}"

    overall = worst_verdict(verdicts)
    elapsed = round(time.monotonic() - t_start, 1)

    report_dir = REPO_ROOT / "reports" / date_str
    charts_dir = report_dir / "charts"
    report_rel_path = f"reports/{date_str}/REPORT.md"

    base_meta = builder.commit_info(base_sha)
    head_meta = builder.commit_info(head_sha)
    numa_note = ""
    if shutil.which("numactl") and bench_cfg.get("master_numa_node") is not None:
        numa_note = (
            f", NUMA pinned (master=node{bench_cfg['master_numa_node']}, "
            f"bench=node{bench_cfg.get('bench_numa_node', 'any')})"
        )
    build_summary = (
        f"{cfg['build']['build_type']} ({cfg['build']['cxx_flags']}), "
        f"jemalloc={'ON' if head_art.jemalloc_linked else 'OFF'} "
        f"(base={base_art.jemalloc_linked}, cur={head_art.jemalloc_linked}), "
        f"rpc_threads={bench_cfg['rpc_threads']}, speed={bench_cfg['speed']}{numa_note}"
    )

    run_record: dict[str, Any] = {
        "run_id": run_id,
        "date": date_str,
        "base_date": base_meta["committed_at"][:10],
        "head_date": head_meta["committed_at"][:10],
        "month": month_str,
        "timestamp": now.isoformat(timespec="seconds"),
        "schedule_mode": cfg["schedule_mode"],
        "upstream_repo": cfg["upstream"]["repo"],
        "tracker_repo": cfg["tracker"]["repo"],
        "base_sha": base_sha,
        "base_short": base_short,
        "head_sha": head_sha,
        "head_short": head_short,
        "overall_verdict": overall,
        "elapsed_seconds": elapsed,
        "total_commits": len(all_commits),
        "store_commits": store_commits,
        "all_commits": all_commits,
        "build_summary": build_summary,
        "host_summary": host_summary(cfg),
        "perf_profile": perf_profile,
        "profiles": profile_summaries,
        "bisect": bisect_result,
        "report_rel_path": report_rel_path,
        "flamegraph_rel_docs": flamegraph_rel_docs,
    }

    # Upsert today's record in history.jsonl (replacing if same date & commit range is re-run)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    existing_all = load_history(history_path, max_points=10000)
    replaced = False
    for idx_h, prev in enumerate(existing_all):
        if (
            prev.get("date") == date_str
            and prev.get("base_sha") == base_sha
            and prev.get("head_sha") == head_sha
        ):
            existing_all[idx_h] = run_record
            replaced = True
            break
    if not replaced:
        existing_all.append(run_record)
    history_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in existing_all) + "\n",
        encoding="utf-8",
    )
    updated_history = existing_all[-365:]

    charts = generate_trend_charts(history_path, charts_dir)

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
    triage_md, triage_source = generate_triage(triage_payload, llm_env_file=llm_env_path)
    run_record["triage_source"] = triage_source

    pages_base = cfg["tracker"]["pages_base_url"].rstrip("/")
    flamegraph_url = f"{pages_base}/{flamegraph_rel_docs}" if flamegraph_rel_docs else None

    chart_rel = {
        k: f"charts/{p.name}" for k, p in charts.items()
    }
    archive_md = render_archive_report(
        run_record=run_record,
        triage_md=triage_md,
        profiling=profiling_data,
        chart_rel_paths=chart_rel,
        flamegraph_url=flamegraph_url,
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "REPORT.md").write_text(archive_md, encoding="utf-8")
    (report_dir / "summary.json").write_text(
        json.dumps(
            {"run": run_record, "profiling": profiling_data}, indent=2, ensure_ascii=False
        )
        + "\n",
        encoding="utf-8",
    )

    # Update latest charts copy in reports/latest/ as well
    latest_charts = REPO_ROOT / "reports" / "latest" / "charts"
    latest_charts.mkdir(parents=True, exist_ok=True)
    for p in charts.values():
        shutil.copy2(p, latest_charts / p.name)

    token_file = Path(os.path.expanduser(cfg["paths"]["github_token_file"]))
    token = "" if args.dry_run else load_github_token(token_file)

    tracker_sha = push_tracker_artifacts(
        repo_root=REPO_ROOT,
        cfg=cfg,
        commit_msg=f"bench({date_str}): {overall.upper()} {base_short}..{head_short}",
        token=token,
        dry_run=args.dry_run,
    )
    if not args.dry_run and flamegraph_rel_docs:
        ensure_github_pages(cfg["tracker"]["repo"], token)

    tracker_repo = cfg["tracker"]["repo"]
    raw_prefix = f"https://raw.githubusercontent.com/{tracker_repo}/{tracker_sha}"
    links: dict[str, str] = {
        "report_url": f"https://github.com/{tracker_repo}/blob/{tracker_sha}/{report_rel_path}",
    }
    if flamegraph_url:
        links["flamegraph_url"] = flamegraph_url
    for k, p in charts.items():
        links[f"chart_{k}"] = f"{raw_prefix}/reports/{date_str}/charts/{p.name}"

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
    # Write rendered issue previews to run_work_dir (not committed into reports/
    # so archived markdown never contains pre-push stale commit SHAs).
    (run_work_dir / "issue_body.md").write_text(tracking_body, encoding="utf-8")
    (run_work_dir / "issue_comment.md").write_text(daily_comment, encoding="utf-8")

    if not args.dry_run and not args.no_issue and cfg["issue"].get("enabled", True):
        reg_alert = None
        if overall == "regression":
            reg_alert = render_regression_alert(
                run_record=run_record,
                triage_md=triage_md,
                profiling=profiling_data,
                links=links,
            )
        pub = publish_to_upstream_issue(
            cfg=cfg,
            month_str=month_str,
            tracking_body=tracking_body,
            daily_comment=daily_comment,
            token=token,
            regression_alert=reg_alert,
            target_repo_override=args.target_issue_repo,
            date_str=date_str,
        )
        print(f"[daily] published upstream issue: {json.dumps(pub)}", flush=True)
    else:
        print(f"[daily] skipped upstream issue publish (dry_run={args.dry_run}, no_issue={args.no_issue})", flush=True)

    print(f"[daily] completed run_id={run_id} verdict={overall.upper()} in {elapsed:.1f}s", flush=True)
    return 0 if overall in ("pass", "inconclusive") else 1


if __name__ == "__main__":
    raise SystemExit(main())
