#!/usr/bin/env python3
"""Render English Markdown artifacts:
1. Full archived REPORT.md in the tracker repository
2. Rolling monthly upstream GitHub Issue Body (live dashboard + trend charts)
3. Daily upstream GitHub Issue Comment (concise A/B tables + collapsible perf details)
4. Standalone Regression Alert Issue Body (only on confirmed REGRESSION)
"""

from __future__ import annotations

from typing import Any


VERDICT_BADGE = {
    "pass": "PASS",
    "regression": "REGRESSION",
    "inconclusive": "INCONCLUSIVE",
    "invalid": "INVALID",
}

VERDICT_ICON = {
    "pass": "✅",
    "regression": "❌",
    "inconclusive": "⚠️",
    "invalid": "🚫",
}


def _pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def _pp(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}pp"


def _ab_tables(profiles: dict[str, Any]) -> str:
    lines = [
        "### A/B Throughput & Latency (`base → current`)",
        "",
        "| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    for name, p in profiles.items():
        v = p["verdict"]
        badge = f"{VERDICT_ICON.get(v, '')} {VERDICT_BADGE.get(v, v.upper())}"
        lines.append(
            f"| `{name}` | {p['amplify']} | {badge} | "
            f"{p['base_ops_per_sec']:.1f} → {p['cur_ops_per_sec']:.1f} ({_pct(p['ops_delta_pct'])}) | "
            f"{p['base_keys_per_sec']:.0f} → {p['cur_keys_per_sec']:.0f} ({_pct(p['keys_delta_pct'])}) | "
            f"{p['cur_put_p50_ms']:.2f} / {p['cur_put_p99_ms']:.2f} ({_pct(p['put_p50_delta_pct'])} / {_pct(p['put_p99_delta_pct'])}) | "
            f"{p['cur_get_p50_ms']:.2f} / {p['cur_get_p99_ms']:.2f} ({_pct(p['get_p50_delta_pct'])} / {_pct(p['get_p99_delta_pct'])}) | "
            f"{p['cur_exist_p50_ms']:.2f} / {p['cur_exist_p99_ms']:.2f} ({_pct(p['exist_p50_delta_pct'])} / {_pct(p['exist_p99_delta_pct'])}) |"
        )

    lines.extend(
        [
            "",
            "### Memory & Eviction Health (`jemalloc`, observed pass)",
            "",
            "| Profile | Peak RSS (base → cur GiB) | Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |",
            "| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |",
        ]
    )
    for name, p in profiles.items():
        if p.get("allow_eviction", True):
            ev_cell = (
                f"{p['base_evict_pass_max_ms']:.1f} → {p['cur_evict_pass_max_ms']:.1f} "
                f"({_pct(p['evict_max_delta_pct'])})"
                if (p.get("base_evict_passes", 0) > 0 or p.get("cur_evict_passes", 0) > 0)
                else "0 passes"
            )
            scan_cell = (
                f"{p['cur_scan_ratio_avg']:.2f}x / {p['cur_scan_ratio_max']:.2f}x"
                if p.get("cur_evict_passes", 0) > 0
                else "N/A"
            )
        else:
            ev_cell = "N/A (no-evict)"
            scan_cell = "N/A"
        lines.append(
            f"| `{name}` | {p['base_peak_rss_gib']:.3f} → {p['cur_peak_rss_gib']:.3f} | "
            f"{p['base_bytes_per_key']:.1f} → {p['cur_bytes_per_key']:.1f} ({_pct(p['bpk_delta_pct'])}) | "
            f"{p['base_peak_util_pct']:.1f}% → {p['cur_peak_util_pct']:.1f}% | "
            f"{ev_cell} | {scan_cell} | {p['cur_alloc_fail']} | {_pp(p['read_evicted_delta_pp'])} |"
        )
    return "\n".join(lines)


def _profiling_section(
    profiling: dict[str, Any] | None,
    perf_profile: str,
    flamegraph_url: str | None,
    collapsible: bool = True,
) -> str:
    if not profiling or profiling.get("cur_samples", 0) == 0:
        return ""

    inner: list[str] = []
    if flamegraph_url:
        inner.append(
            f"**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `{perf_profile}`]({flamegraph_url}) "
            f"(red = CPU% increased vs base, blue = decreased; hover any frame to inspect)"
        )
        inner.append("")

    inner.extend(
        [
            f"#### CPU Subsystem Breakdown (`{perf_profile}`, 99Hz SIGPROF, base={profiling['base_samples']} / cur={profiling['cur_samples']} samples)",
            "",
            "| Subsystem | Current CPU% | Base CPU% | Δ% |",
            "| :--- | :---: | :---: | :---: |",
        ]
    )
    for row in profiling.get("subsystems", []):
        inner.append(
            f"| {row['subsystem']} | **{row['cur_pct']:.2f}%** | {row['base_pct']:.2f}% | {_pct(row['delta_pct'])} |"
        )

    inner.extend(
        [
            "",
            "#### Top 15 Leaf (Self) CPU Hotspots",
            "",
            "```text",
            f"{'Self%':>7} {'Inc%':>7} {'Delta%':>8}  Function",
        ]
    )
    for row in profiling.get("top_self", [])[:15]:
        inner.append(
            f"{row['self_pct']:7.2f} {row['inc_pct']:7.2f} {row['delta_self_pct']:+8.2f}  {row['function']}"
        )
    inner.append("```")

    if profiling.get("top_inclusive"):
        inner.extend(
            [
                "",
                "#### Top 15 Mooncake / Core Inclusive Hotspots",
                "",
                "```text",
                f"{'Inc%':>7} {'Self%':>7} {'Delta%':>8}  Function",
            ]
        )
        for row in profiling["top_inclusive"][:15]:
            inner.append(
                f"{row['inc_pct']:7.2f} {row['self_pct']:7.2f} {row['delta_inc_pct']:+8.2f}  {row['function']}"
            )
        inner.append("```")

    if profiling.get("top_increases"):
        inner.extend(
            [
                "",
                "#### A/B Top Self CPU% Increases (`current - base`)",
                "",
                "```text",
                f"{'Delta%':>8} {'Base%':>7} {'Cur%':>7}  Function",
            ]
        )
        for row in profiling["top_increases"][:12]:
            inner.append(
                f"{row['delta_pct']:+8.2f} {row['base_pct']:7.2f} {row['cur_pct']:7.2f}  {row['function']}"
            )
        inner.append("```")

    body = "\n".join(inner)
    if not collapsible:
        return f"### CPU Hotspot Profiling (`{perf_profile}`)\n\n{body}"
    return (
        f"<details>\n<summary><strong>CPU Hotspot Breakdown &amp; A/B Profiling Diff ({perf_profile})</strong></summary>\n\n"
        f"{body}\n\n</details>"
    )


def render_daily_comment(
    run_record: dict[str, Any],
    triage_md: str,
    profiling: dict[str, Any] | None,
    links: dict[str, str],
) -> str:
    v = run_record["overall_verdict"]
    icon = VERDICT_ICON.get(v, "")
    badge = VERDICT_BADGE.get(v, v.upper())
    upstream = run_record["upstream_repo"]
    base_short = run_record["base_short"]
    head_short = run_record["head_short"]
    compare_url = (
        f"https://github.com/{upstream}/compare/{run_record['base_sha']}...{run_record['head_sha']}"
    )

    header = [
        f"## {icon} Daily A/B Report — `{run_record['date']}` (`{badge}`)",
        "",
        f"- **Commits**: [`{base_short}...{head_short}`]({compare_url}) "
        f"(`{run_record['total_commits']}` total, **{len(run_record['store_commits'])}** in `mooncake-store/` + `mooncake-common/`)",
        f"- **Run ID**: `{run_record['run_id']}` | **Elapsed**: `{run_record['elapsed_seconds']:.1f}s` | "
        f"**Build**: `{run_record['build_summary']}`",
        f"- **Host**: `{run_record['host_summary']}` | **Artifacts**: "
        + (f"[Full Report]({links['report_url']})" if links.get("report_url") else "local")
        + (f" · [Interactive Diff FlameGraph]({links['flamegraph_url']})" if links.get("flamegraph_url") else ""),
        "",
        triage_md,
        "",
        _ab_tables(run_record["profiles"]),
    ]

    prof_sec = _profiling_section(
        profiling,
        run_record.get("perf_profile", "fast25-toolagent"),
        links.get("flamegraph_url"),
        collapsible=True,
    )
    if prof_sec:
        header.extend(["", prof_sec])

    # Include commit list if any
    if run_record.get("all_commits"):
        c_lines = [
            f"- [`{c['short_sha']}`](https://github.com/{upstream}/commit/{c['sha']}) {c['subject']} (*{c['author']}*)"
            for c in run_record["all_commits"][:25]
        ]
        if len(run_record["all_commits"]) > 25:
            c_lines.append(f"- ... and {len(run_record['all_commits']) - 25} more.")
        header.extend(
            [
                "",
                f"<details>\n<summary><strong>All Commits in Range ({len(run_record['all_commits'])})</strong></summary>\n\n"
                + "\n".join(c_lines)
                + "\n\n</details>",
            ]
        )

    return "\n".join(header) + "\n"


def render_archive_report(
    run_record: dict[str, Any],
    triage_md: str,
    profiling: dict[str, Any] | None,
    chart_rel_paths: dict[str, str],
    flamegraph_url: str | None,
) -> str:
    v = run_record["overall_verdict"]
    icon = VERDICT_ICON.get(v, "")
    badge = VERDICT_BADGE.get(v, v.upper())
    upstream = run_record["upstream_repo"]
    compare_url = (
        f"https://github.com/{upstream}/compare/{run_record['base_sha']}...{run_record['head_sha']}"
    )
    lines = [
        f"# Mooncake Master Daily Benchmark Report — {run_record['date']} ({icon} {badge})",
        "",
        f"- **Verdict**: {icon} **{badge}**",
        f"- **Range**: [`{run_record['base_short']} → {run_record['head_short']}`]({compare_url})",
        f"- **Run ID**: `{run_record['run_id']}` | **Timestamp**: `{run_record['timestamp']}` | **Duration**: `{run_record['elapsed_seconds']:.1f}s`",
        f"- **Build & Runtime**: `{run_record['build_summary']}` | `{run_record['host_summary']}`",
        "",
        "## 1. Triage & Engineering Analysis",
        "",
        triage_md,
        "",
        "## 2. Historical Trend Charts",
        "",
    ]
    if chart_rel_paths.get("throughput"):
        lines.append(f"![Throughput Trend]({chart_rel_paths['throughput']})")
        lines.append("")
    if chart_rel_paths.get("latency"):
        lines.append(f"![Latency Trend]({chart_rel_paths['latency']})")
        lines.append("")
    if chart_rel_paths.get("memory_eviction"):
        lines.append(f"![Memory & Eviction Health]({chart_rel_paths['memory_eviction']})")
        lines.append("")

    lines.extend(["## 3. Per-Profile A/B Metrics", "", _ab_tables(run_record["profiles"]), ""])

    prof_sec = _profiling_section(
        profiling,
        run_record.get("perf_profile", "fast25-toolagent"),
        flamegraph_url,
        collapsible=False,
    )
    if prof_sec:
        lines.extend(["## 4. CPU Profiling & Diff FlameGraph", "", prof_sec, ""])

    return "\n".join(lines) + "\n"


def render_tracking_issue_body(
    month_str: str,
    latest_run: dict[str, Any],
    history_rows: list[dict[str, Any]],
    links: dict[str, str],
    history_limit: int = 14,
) -> str:
    """Render the top-level rolling monthly Tracking Issue body."""
    v = latest_run["overall_verdict"]
    icon = VERDICT_ICON.get(v, "")
    badge = VERDICT_BADGE.get(v, v.upper())
    upstream = latest_run["upstream_repo"]
    tracker = latest_run["tracker_repo"]
    compare_url = (
        f"https://github.com/{upstream}/compare/{latest_run['base_sha']}...{latest_run['head_sha']}"
    )

    lines = [
        f"# Mooncake Master Automated Benchmark Tracker ({month_str})",
        "",
        "Automated A/B performance regression tracking for `mooncake_master` using upstream "
        "[`master_trace_bench`](https://github.com/kvcache-ai/Mooncake/pull/5893). "
        "Each run compares the previous benchmarked `main` commit against the latest `main` HEAD "
        "via interleaved `master_trace_runner.py` + `master_trace_gate.py`, followed by an isolated "
        "telemetry & 99Hz CPU profiling pass.",
        "",
        f"> **Latest Status ({latest_run['date']})**: {icon} **{badge}** · "
        f"[`{latest_run['base_short']}...{latest_run['head_short']}`]({compare_url}) · "
        f"[Tracker Archive](https://github.com/{tracker})"
        + (f" · [Latest Diff FlameGraph]({links['flamegraph_url']})" if links.get("flamegraph_url") else ""),
        "",
        "### Benchmark Methodology",
        f"- **Build**: `{latest_run['build_summary']}`",
        f"- **Host**: `{latest_run['host_summary']}`",
        "- **Gate**: Noise-aware interleaved A/B (`runs=3` per profile); confirmed regressions trigger automatic re-verification and `git bisect` across `mooncake-store/` commits.",
        "- **Issue Hygiene**: Daily reports are posted as comments below this rolling monthly issue; standalone alert issues are opened only on confirmed regressions.",
        "",
        "## Trend Charts",
        "",
    ]

    if links.get("chart_throughput"):
        lines.extend(["### Throughput (`Ops/s` & `Keys/s`)", f"![Throughput Trend]({links['chart_throughput']})", ""])
    if links.get("chart_latency"):
        lines.extend(["### Latency (`Put p99`, `Put p50` & `Get p99`)", f"![Latency Trend]({links['chart_latency']})", ""])
    if links.get("chart_memory_eviction"):
        lines.extend(["### Memory & Eviction Health (`B/key`, `Peak RSS`, `Eviction Max`)", f"![Memory & Eviction Health]({links['chart_memory_eviction']})", ""])

    lines.extend(["## Latest Snapshot", "", _ab_tables(latest_run["profiles"]), ""])

    # Recent runs history table
    recent = list(reversed(history_rows[-history_limit:]))
    lines.extend(
        [
            f"## Recent Runs (Last {len(recent)})",
            "",
            "| Date | Range | Store Commits | Verdict | `fast25-toolagent` Ops/s Δ | Put p99 Δ | `B/key` | Archive |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
    )
    for r in recent:
        rv = r["overall_verdict"]
        rbadge = f"{VERDICT_ICON.get(rv, '')} {VERDICT_BADGE.get(rv, rv.upper())}"
        cmp_u = f"https://github.com/{upstream}/compare/{r['base_sha']}...{r['head_sha']}"
        p0 = r.get("profiles", {}).get("fast25-toolagent") or next(iter(r.get("profiles", {}).values()), {})
        ops_d = _pct(p0.get("ops_delta_pct")) if p0 else "N/A"
        p99_d = _pct(p0.get("put_p99_delta_pct")) if p0 else "N/A"
        bpk = f"{p0['cur_bytes_per_key']:.1f}" if p0 and p0.get("cur_bytes_per_key") else "N/A"
        rep_rel = r.get("report_rel_path", "")
        rep_link = (
            f"[REPORT.md](https://github.com/{tracker}/blob/main/{rep_rel})" if rep_rel else "—"
        )
        lines.append(
            f"| `{r['date']}` | [`{r['base_short']}..{r['head_short']}`]({cmp_u}) | "
            f"{len(r.get('store_commits', []))} | {rbadge} | {ops_d} | {p99_d} | {bpk} | {rep_link} |"
        )

    lines.extend(["", "---", "*Detailed daily reports are posted as comments below.*"])
    return "\n".join(lines) + "\n"


def render_regression_alert(
    run_record: dict[str, Any],
    triage_md: str,
    profiling: dict[str, Any] | None,
    links: dict[str, str],
    tracking_issue_url: str | None = None,
) -> tuple[str, str]:
    regressed = [n for n, p in run_record["profiles"].items() if p["verdict"] == "regression"]
    primary = regressed[0] if regressed else next(iter(run_record["profiles"]))
    p = run_record["profiles"][primary]
    title = (
        f"[Perf Regression] Mooncake Master on `{primary}` "
        f"(Ops/s {_pct(p['ops_delta_pct'])}, Put p99 {_pct(p['put_p99_delta_pct'])}) "
        f"[{run_record['base_short']}..{run_record['head_short']}]"
    )
    body_lines = [
        f"Automated regression alert confirmed after re-verification by "
        f"[Mooncake Master Benchmark Tracker](https://github.com/{run_record['tracker_repo']}).",
        "",
    ]
    if tracking_issue_url:
        body_lines.append(f"- **Monthly Tracker**: {tracking_issue_url}")
    if run_record.get("bisect") and run_record["bisect"].get("culprit_sha"):
        b = run_record["bisect"]
        body_lines.append(
            f"- **Automated `git bisect` Culprit**: "
            f"[`{b['culprit_short']}`](https://github.com/{run_record['upstream_repo']}/commit/{b['culprit_sha']}) "
            f"— {b.get('culprit_subject', '')}"
        )
    body_lines.extend(["", render_daily_comment(run_record, triage_md, profiling, links)])
    return title, "\n".join(body_lines)
