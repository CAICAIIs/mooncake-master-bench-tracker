#!/usr/bin/env python3
"""Render English Markdown artifacts:
1. Full archived REPORT.md in the tracker repository
2. Rolling monthly upstream GitHub Issue Body (live dashboard + trend charts)
3. Daily/Weekly upstream GitHub Issue Comment (concise A/B tables + collapsible perf details)
4. Standalone Regression Alert Issue Body (only on confirmed formal REGRESSION)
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
    if abs(val) < 0.005:
        val = 0.0
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def _pp(val: float | None) -> str:
    if val is None:
        return "N/A"
    if abs(val) < 0.005:
        val = 0.0
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}pp"


def _num(val: float | None, fmt: str = "{:.2f}") -> str:
    if val is None:
        return "N/A"
    return fmt.format(val)


def _esc_md(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _ab_tables(profiles: dict[str, Any]) -> str:
    lines = [
        "### A/B Throughput & Latency (`base → current`)",
        "",
        "| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    for name, p in profiles.items():
        v = p["verdict"]
        badge = f"{VERDICT_ICON.get(v, '')} {VERDICT_BADGE.get(v, v.upper())}"
        spread_s = f", ±{p['rps_spread_pct']:.1f}%" if p.get("rps_spread_pct") is not None else ""
        lines.append(
            f"| `{name}` | {p['amplify']} | {badge} | "
            f"{p['base_ops_per_sec']:.1f} → {p['cur_ops_per_sec']:.1f} ({_pct(p['ops_delta_pct'])}{spread_s}) | "
            f"{p['base_keys_per_sec']:.0f} → {p['cur_keys_per_sec']:.0f} ({_pct(p['keys_delta_pct'])}) | "
            f"{_num(p.get('cur_put_p50_ms'))} / {_num(p.get('cur_put_p99_ms'))} ({_pct(p['put_p50_delta_pct'])} / {_pct(p['put_p99_delta_pct'])}) | "
            f"{_num(p.get('cur_get_p50_ms'))} / {_num(p.get('cur_get_p99_ms'))} ({_pct(p['get_p50_delta_pct'])} / {_pct(p['get_p99_delta_pct'])}) | "
            f"{_num(p.get('cur_exist_p50_ms'))} / {_num(p.get('cur_exist_p99_ms'))} ({_pct(p['exist_p50_delta_pct'])} / {_pct(p['exist_p99_delta_pct'])}) |"
        )

    lines.extend(
        [
            "",
            "### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)",
            "",
            "| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |",
            "| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |",
        ]
    )
    for name, p in profiles.items():
        if p.get("allow_eviction", True):
            if p.get("cur_evict_pass_max_ms") is not None or p.get("base_evict_pass_max_ms") is not None:
                ev_cell = (
                    f"{_num(p.get('base_evict_pass_max_ms'), '{:.1f}')} → "
                    f"{_num(p.get('cur_evict_pass_max_ms'), '{:.1f}')} "
                    f"({_pct(p.get('evict_max_delta_pct'))})"
                )
            elif p.get("cur_evict_passes") == 0:
                ev_cell = "0 passes"
            else:
                ev_cell = "N/A"
            scan_cell = (
                f"{p['cur_scan_ratio_avg']:.2f}x / {p['cur_scan_ratio_max']:.2f}x"
                if p.get("cur_scan_ratio_avg") is not None and p.get("cur_scan_ratio_max") is not None
                else "N/A"
            )
        else:
            ev_cell = "N/A (no-evict)"
            scan_cell = "N/A"

        rss_cell = f"{_num(p.get('base_peak_rss_gib'), '{:.3f}')} → {_num(p.get('cur_peak_rss_gib'), '{:.3f}')}"
        bpk_cell = (
            f"{_num(p.get('base_bytes_per_key'), '{:.1f}')} → "
            f"{_num(p.get('cur_bytes_per_key'), '{:.1f}')} ({_pct(p.get('bpk_delta_pct'))})"
        )
        util_cell = (
            f"{_num(p.get('base_peak_util_pct'), '{:.1f}%')} → "
            f"{_num(p.get('cur_peak_util_pct'), '{:.1f}%')}"
        )
        af_cell = str(p["cur_alloc_fail"]) if p.get("cur_alloc_fail") is not None else "N/A"
        lines.append(
            f"| `{name}` | {rss_cell} | {bpk_cell} | {util_cell} | "
            f"{ev_cell} | {scan_cell} | {af_cell} | {_pp(p.get('read_evicted_delta_pp'))} |"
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
            f"(red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)"
        )
        inner.append("")

    inner.extend(
        [
            f"#### CPU Subsystem Breakdown (`{perf_profile}`, 99Hz SIGPROF, base={profiling['base_samples']} / cur={profiling['cur_samples']} samples)",
            "",
            "| Subsystem | Current CPU% | Base CPU% | Δpp |",
            "| :--- | :---: | :---: | :---: |",
        ]
    )
    for row in profiling.get("subsystems", []):
        inner.append(
            f"| {row['subsystem']} | **{row['cur_pct']:.2f}%** | {row['base_pct']:.2f}% | {_pp(row['delta_pct'])} |"
        )

    inner.extend(
        [
            "",
            "#### Top 15 Leaf (Self) CPU Hotspots",
            "",
            "```text",
            f"{'Self%':>7} {'Inc%':>7} {'Δpp':>8}  Function",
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
                f"{'Inc%':>7} {'Self%':>7} {'Δpp':>8}  Function",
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
                "#### A/B Top Self CPU Increases (`current - base`, in pp)",
                "",
                "```text",
                f"{'Δpp':>8} {'Base%':>7} {'Cur%':>7}  Function",
            ]
        )
        for row in profiling["top_increases"][:10]:
            inner.append(
                f"{row['delta_pct']:+8.2f} {row['base_pct']:7.2f} {row['cur_pct']:7.2f}  {row['function']}"
            )
        inner.append("```")

    if profiling.get("top_decreases"):
        inner.extend(
            [
                "",
                "#### A/B Top Self CPU Decreases (`current - base`, in pp)",
                "",
                "```text",
                f"{'Δpp':>8} {'Base%':>7} {'Cur%':>7}  Function",
            ]
        )
        for row in profiling["top_decreases"][:8]:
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


def _latency_2d_section(
    latency_2d: dict[str, Any] | None,
    collapsible: bool = True,
) -> str:
    if not latency_2d or not latency_2d.get("cells"):
        return ""
    profile = latency_2d.get("profile", "fast25-toolagent")
    scales = latency_2d.get("scales") or []
    loads = latency_2d.get("loads") or []
    if "scale_loads" in latency_2d and isinstance(latency_2d["scale_loads"], dict):
        desc = "; ".join(f"{s}: {', '.join(ls)}" for s, ls in latency_2d["scale_loads"].items())
        header_line = (
            f"`{profile}` runs at {desc}. "
            "Both builds use the same replay speed. Max runs unpaced."
        )
    else:
        header_line = (
            f"`{profile}` runs at {', '.join(scales)} keys and {', '.join(loads)} target loads. "
            "Both builds use the same replay speed. Max runs unpaced."
        )
    rows = [
        header_line,
        "",
        "| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    if "target_tolerance_pct" in latency_2d:
        rows[0] += (
            f" **Off target** means attempted ops/s differed from the target by more than "
            f"{latency_2d['target_tolerance_pct']:g}% in any run. Gray cells keep the measured latency."
        )
    paired = any("paired_p99" in c for c in latency_2d["cells"])
    if paired:
        rows[0] += (
            f" Each cell uses {latency_2d['runs_per_cell']} A/B pairs. "
            "Latencies are medians across runs. The second line shows the mean paired P99 change "
            "and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain."
        )
    for c in latency_2d["cells"]:
        slabel = c.get("scale_label", "?")
        llabel = c.get("load_label", "?")
        spd = c.get("speed", 0)
        if c.get("status") == "skipped":
            continue
        if c.get("status") != "ok":
            rows.append(f"| `{slabel}` (`amplify={c.get('amplify')}`) | `{llabel}` | `{spd}` | INVALID | N/A | N/A | N/A | N/A |")
            continue
        b_ops = _num(c.get("base_ops_per_sec"), "{:,.0f}")
        c_ops = _num(c.get("cur_ops_per_sec"), "{:,.0f}")
        error = "—"
        if c.get("base_target_error_pct") is not None:
            error = f"{_pct(c['base_target_error_pct'])} → {_pct(c['cur_target_error_pct'])}"
            if c.get("off_target"):
                error += " **Off target**"
                if "worst_target_error_pct" in c:
                    error += f" (worst {_pct(c['worst_target_error_pct'])})"
                    if c.get("worst_target_error_side"):
                        error += f" [{c['worst_target_error_side']}]"
        def _fmt_count(val: Any) -> str:
            if val is None or isinstance(val, bool):
                return "—"
            n = float(val)
            if n >= 1_000_000:
                return f"{n / 1_000_000:.2f}M"
            if n >= 1_000:
                return f"{n / 1_000:.0f}k"
            return f"{int(n)}"
        b_md, c_md = c.get("base_missed_deadlines"), c.get("cur_missed_deadlines")
        missed = "—" if (b_md is None and c_md is None) else f"{_fmt_count(b_md)} → {_fmt_count(c_md)}"
        put_s = f"{_num(c.get('cur_put_p50_ms'), '{:.2f}')} / {_num(c.get('cur_put_p99_ms'), '{:.2f}')} ({_pct(c.get('put_p99_delta_pct'))})"
        get_s = f"{_num(c.get('cur_get_p50_ms'), '{:.2f}')} / {_num(c.get('cur_get_p99_ms'), '{:.2f}')} ({_pct(c.get('get_p99_delta_pct'))})"
        if paired:
            def interval(op: str) -> str:
                stats = c.get("paired_p99", {}).get(op, {})
                if "ci95_pct" not in stats:
                    return "<br>CI unavailable"
                lo, hi = stats["ci95_pct"]
                return f"<br>{_pct(stats['mean_pct'])} [{_pct(lo)}, {_pct(hi)}]"
            put_s += interval("put")
            get_s += interval("get")
        rows.append(
            f"| `{slabel}` (`amplify={c.get('amplify')}`) | `{llabel}` | `{spd}` | "
            f"{b_ops} → {c_ops} | {error} | {put_s} | {get_s} | {missed} |"
        )
    body = "\n".join(rows)
    if not collapsible:
        return body
    return (
        f"<details>\n<summary><strong>2D Latency Matrix Table — Scale × Offered Load ({profile})</strong></summary>\n\n"
        f"{body}\n\n</details>"
    )


def _format_host_env(host_env: dict[str, Any] | None) -> str:
    if not isinstance(host_env, dict):
        return ""
    parts: list[str] = []
    if host_env.get("jemalloc_version"):
        parts.append(f"jemalloc {host_env['jemalloc_version']}")
    thp_en = host_env.get("thp_enabled")
    thp_df = host_env.get("thp_defrag")
    if thp_en or thp_df:
        parts.append(f"THP={thp_en or '?'}/{thp_df or '?'}")
    node = host_env.get("master_numa_node")
    o9 = host_env.get("node_order9_plus_gib")
    nf = host_env.get("node_free_gib")
    if (
        isinstance(node, int)
        and not isinstance(node, bool)
        and isinstance(o9, (int, float))
        and not isinstance(o9, bool)
    ):
        if isinstance(nf, (int, float)) and not isinstance(nf, bool):
            parts.append(f"node{node} >=2MiB={o9:.1f}/{nf:.1f} GiB")
        else:
            parts.append(f"node{node} >=2MiB={o9:.1f} GiB")
    return ", ".join(parts)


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
    mode_label = str(run_record.get("schedule_mode", "daily")).capitalize()
    compare_url = (
        f"https://github.com/{upstream}/compare/{run_record['base_sha']}...{run_record['head_sha']}"
    )
    comment_key = run_record.get("comment_key") or run_record.get("archive_key") or run_record["date"]
    marker = f"<!-- mooncake-bench-tracker:daily:{comment_key} -->"

    header = [
        marker,
        f"## {icon} {mode_label} A/B Report — `{run_record['date']}` (`{badge}`)",
        "",
        f"- **Commits**: [`{base_short}...{head_short}`]({compare_url}) "
        f"(`{run_record['total_commits']}` total, **{len(run_record['store_commits'])}** in `mooncake-store/` + `mooncake-common/`)",
        f"- **Run ID**: `{run_record['run_id']}` | **Elapsed**: `{run_record['elapsed_seconds']:.1f}s` | "
        f"**Build**: `{run_record['build_summary']}`",
        f"- **Host**: `{run_record['host_summary']}" + (f" ({_format_host_env(run_record.get('host_env'))})" if _format_host_env(run_record.get('host_env')) else "") + "` | **Artifacts**: "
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

    lat2d_sec = _latency_2d_section(run_record.get("latency_2d"), collapsible=True)
    if lat2d_sec:
        header.extend(["", lat2d_sec])

    if run_record.get("all_commits"):
        c_lines = [
            f"- [`{c['short_sha']}`](https://github.com/{upstream}/commit/{c['sha']}) "
            f"{_esc_md(c['subject'])} (*{_esc_md(c['author'])}*)"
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
    timelines: dict[str, Any] | None = None,
) -> str:
    v = run_record["overall_verdict"]
    icon = VERDICT_ICON.get(v, "")
    badge = VERDICT_BADGE.get(v, v.upper())
    upstream = run_record["upstream_repo"]
    mode_label = str(run_record.get("schedule_mode", "daily")).capitalize()
    compare_url = (
        f"https://github.com/{upstream}/compare/{run_record['base_sha']}...{run_record['head_sha']}"
    )
    lines = [
        f"# Mooncake Master {mode_label} Benchmark Report — {run_record['date']} ({icon} {badge})",
        "",
        f"- **Verdict**: {icon} **{badge}**",
        f"- **Range**: [`{run_record['base_short']} → {run_record['head_short']}`]({compare_url})",
        f"- **Run ID**: `{run_record['run_id']}` | **Timestamp**: `{run_record['timestamp']}` | **Duration**: `{run_record['elapsed_seconds']:.1f}s`",
        f"- **Build & Runtime**: `{run_record['build_summary']}` | `{run_record['host_summary']}" + (f" ({_format_host_env(run_record.get('host_env'))})" if _format_host_env(run_record.get('host_env')) else "") + "`",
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

    lat2d = run_record.get("latency_2d")
    if lat2d and lat2d.get("cells"):
        lines.extend(["## 4. 2D Latency Matrix (Scale × Offered Load)", ""])
        if chart_rel_paths.get("latency_2d_curves"):
            lines.extend([f"![2D Latency vs Offered Load]({chart_rel_paths['latency_2d_curves']})", ""])
        if chart_rel_paths.get("latency_2d_heatmap"):
            lines.extend([f"![2D Scale x Load Heatmap]({chart_rel_paths['latency_2d_heatmap']})", ""])
        lines.extend([_latency_2d_section(lat2d, collapsible=False), ""])

    prof_sec = _profiling_section(
        profiling,
        run_record.get("perf_profile", "fast25-toolagent"),
        flamegraph_url,
        collapsible=False,
    )
    if prof_sec:
        sec_no = 5 if (lat2d and lat2d.get("cells")) else 4
        lines.extend([f"## {sec_no}. CPU Profiling & Diff FlameGraph", "", prof_sec, ""])

    if timelines:
        lines.extend(["## Diagnostic timelines", "",
                      "The headline compares the highest one-second P99 with the median of that operation’s "
                      "one-second P99s in the same diagnostic replay. Event overlap does not establish cause. "
                      "[Window counts and observations](summary.json) are under `timelines`.", ""])
        for name, data in timelines.items():
            chart = chart_rel_paths.get(f"timeline-{name}")
            if chart:
                lines.extend([f"![{name} timeline]({chart})", ""])
                detail = chart_rel_paths.get(f"timeline-detail-{name}")
                if detail:
                    lines.extend(["<details>", f"<summary>{name} · Memory, resident keys and growth counts</summary>",
                                  "", f"![{name} diagnostic details]({detail})", "", "</details>", ""])
                elif data.get("detail_failed"):
                    lines.extend(["Detailed chart unavailable. See the raw observations above.", ""])
            else:
                reason = "chart_failed" if data.get("chart_failed") else data["status"]
                lines.extend([f"`{name}` timeline unavailable (`{reason}`).", ""])

    return "\n".join(lines) + "\n"


def render_tracking_issue_body(
    month_str: str,
    latest_run: dict[str, Any],
    history_rows: list[dict[str, Any]],
    links: dict[str, str],
    history_limit: int = 14,
) -> str:
    v = latest_run["overall_verdict"]
    icon = VERDICT_ICON.get(v, "")
    badge = VERDICT_BADGE.get(v, v.upper())
    upstream = latest_run["upstream_repo"]
    tracker = latest_run["tracker_repo"]
    tracker_branch = latest_run.get("tracker_branch", "main")
    runs_per_profile = latest_run.get("runs_per_profile", 3)
    compare_url = (
        f"https://github.com/{upstream}/compare/{latest_run['base_sha']}...{latest_run['head_sha']}"
    )
    marker = f"<!-- mooncake-bench-tracker:monthly:{month_str} -->"

    scale_parts = [
        f"`{n}` (`amplify={p['amplify']}`, {'eviction' if p.get('allow_eviction', True) else 'no-evict'})"
        for n, p in latest_run.get("profiles", {}).items()
    ]
    scale_summary = ", ".join(scale_parts) if scale_parts else "N/A"

    lines = [
        marker,
        f"# Mooncake Master Automated Benchmark Tracker ({month_str})",
        "",
        "Automated A/B performance regression tracking for `mooncake_master` using upstream "
        "[`master_trace_bench`](https://github.com/kvcache-ai/Mooncake/pull/5893). "
        "Each run compares the previous benchmarked `main` commit against the latest `main` HEAD "
        "via interleaved `master_trace_runner.py` + `master_trace_gate.py`, followed by an isolated "
        "memory/eviction observation pass and a separate 99Hz CPU profiling pass.",
        "",
        f"> **Latest Status ({latest_run['date']})**: {icon} **{badge}** · "
        f"[`{latest_run['base_short']}...{latest_run['head_short']}`]({compare_url}) · "
        f"[Tracker Archive](https://github.com/{tracker})"
        + (f" · [Latest Diff FlameGraph]({links['flamegraph_url']})" if links.get("flamegraph_url") else ""),
        "",
        "### Benchmark Methodology",
        f"- **Scale**: {scale_summary}",
        f"- **Build**: `{latest_run['build_summary']}`",
        f"- **Host**: `{latest_run['host_summary']}" + (f" ({_format_host_env(latest_run.get('host_env'))})" if _format_host_env(latest_run.get('host_env')) else "") + "`",
        f"- **Gate**: Noise-aware interleaved A/B (`runs={runs_per_profile}` per profile); confirmed regressions trigger independent re-verification and bounded `git bisect` across `mooncake-store/` commits.",
        "- **Issue Hygiene**: Scheduled reports are posted as comments below this rolling monthly issue; standalone alert issues are opened only on confirmed regressions.",
        "",
        "## Trend Charts (200M-Key Saturation Baseline)",
        "",
    ]

    if links.get("chart_throughput"):
        lines.extend(["### Throughput (`Ops/s` & `Keys/s`)", f"![Throughput Trend]({links['chart_throughput']})", ""])
    if links.get("chart_latency"):
        lines.extend(["### Latency (`Put p99`, `Put p50` & `Get p99`)", f"![Latency Trend]({links['chart_latency']})", ""])
    if links.get("chart_memory_eviction"):
        lines.extend(["### Memory & Eviction Health (`B/key`, `Peak RSS`, `Eviction Max`)", f"![Memory & Eviction Health]({links['chart_memory_eviction']})", ""])

    lat2d = latest_run.get("latency_2d")
    if lat2d and lat2d.get("cells") and (links.get("chart_latency_2d_curves") or links.get("chart_latency_2d_heatmap")):
        lines.extend(
            [
                "## 2D Latency Matrix (Scale × Offered Load)",
                "",
                "> Kept strictly separate from the 200M saturation trend charts above so different test standards are never mixed on the same plot.",
                "",
            ]
        )
        if links.get("chart_latency_2d_curves"):
            lines.extend(["### Throughput–Latency Curves by Key Scale", f"![2D Latency vs Offered Load]({links['chart_latency_2d_curves']})", ""])
        if links.get("chart_latency_2d_heatmap"):
            lines.extend(["### Scale × Target Load Latency Heatmap (`Put p99` & `Get p99`)", f"![2D Scale x Load Heatmap]({links['chart_latency_2d_heatmap']})", ""])
        lines.extend([_latency_2d_section(lat2d, collapsible=True), ""])

    lines.extend(["## Latest Snapshot", "", _ab_tables(latest_run["profiles"]), ""])

    recent = list(reversed(history_rows[-history_limit:]))
    date_counts: dict[str, int] = {}
    for r in recent:
        d_key = str(r.get("date") or "")
        date_counts[d_key] = date_counts.get(d_key, 0) + 1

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
        bpk = f"{p0['cur_bytes_per_key']:.1f}" if p0 and p0.get("cur_bytes_per_key") is not None else "N/A"
        rep_rel = r.get("report_rel_path", "")
        rep_link = (
            f"[REPORT.md](https://github.com/{tracker}/blob/{tracker_branch}/{rep_rel})" if rep_rel else "—"
        )
        run_date = str(r["date"])
        date_label = run_date
        if date_counts.get(run_date, 0) > 1:
            ts = str(r.get("timestamp") or "")
            if "T" in ts and len(ts) >= 16:
                date_label = f"{run_date} {ts[11:16]}"
            elif r.get("archive_key") and str(r["archive_key"]) != run_date:
                date_label = str(r["archive_key"])
        head_date = str(r.get("head_date") or "")
        date_cell = f"`{date_label}`"
        if head_date and head_date != run_date and len(head_date) >= 10:
            date_cell += f" (head `{head_date[5:10]}`)"
        lines.append(
            f"| {date_cell} | [`{r['base_short']}..{r['head_short']}`]({cmp_u}) | "
            f"{len(r.get('store_commits', []))} | {rbadge} | {ops_d} | {p99_d} | {bpk} | {rep_link} |"
        )

    lines.extend(["", "---", "*Detailed per-run reports are posted as comments below.*"])
    return "\n".join(lines) + "\n"


def render_regression_alert(
    run_record: dict[str, Any],
    triage_md: str,
    profiling: dict[str, Any] | None,
    links: dict[str, str],
    tracking_issue_url: str | None = None,
    title_prefix: str = "[Perf Regression] Mooncake Master",
) -> tuple[str, str]:
    """Build a standalone regression alert issue. Requires a confirmed formal
    regression on distinct commits.
    """
    if run_record.get("overall_verdict") != "regression":
        raise ValueError("render_regression_alert requires overall_verdict == 'regression'")
    if run_record.get("base_sha") == run_record.get("head_sha"):
        raise ValueError("render_regression_alert cannot be called on a same-commit stability check")

    regressed = [n for n, p in run_record["profiles"].items() if p["verdict"] == "regression"]
    if not regressed:
        raise ValueError("render_regression_alert requires at least one regressed profile")

    primary = regressed[0]
    p = run_record["profiles"][primary]
    title = (
        f"{title_prefix} on `{primary}` "
        f"(Ops/s {_pct(p['ops_delta_pct'])}, Put p99 {_pct(p['put_p99_delta_pct'])}) "
        f"[{run_record['base_short']}..{run_record['head_short']}]"
    )
    marker = (
        f"<!-- mooncake-bench-tracker:alert:{run_record['base_sha']}..{run_record['head_sha']} -->"
    )
    body_lines = [
        marker,
        f"Automated regression alert confirmed after independent re-verification by "
        f"[Mooncake Master Benchmark Tracker](https://github.com/{run_record['tracker_repo']}).",
        "",
    ]
    if tracking_issue_url:
        body_lines.append(f"- **Monthly Tracker**: {tracking_issue_url}")
    b = run_record.get("bisect")
    if b:
        if b.get("status") == "confirmed" and b.get("culprit_sha"):
            body_lines.append(
                f"- **Automated `git bisect` Culprit** (verified in {b.get('steps', 0)} step(s)): "
                f"[`{b['culprit_short']}`](https://github.com/{run_record['upstream_repo']}/commit/{b['culprit_sha']}) "
                f"— {_esc_md(b.get('culprit_subject', ''))}"
            )
        elif b.get("suspect_range"):
            body_lines.append(
                f"- **Automated `git bisect` Suspect Range** (`{b.get('status', 'unresolved')}`): "
                f"`{b['suspect_range']}` — {_esc_md(b.get('reason', ''))}"
            )
    body_lines.extend(["", render_daily_comment(run_record, triage_md, profiling, links)])
    return title, "\n".join(body_lines)
