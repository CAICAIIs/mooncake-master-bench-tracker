"""Join one diagnostic replay's completion windows and Master observations."""
from __future__ import annotations

import math
from pathlib import Path


def align(bench: dict, points: list, intervals: list, *, evict_unpaired: int = 0) -> dict:
    start = bench["timeline_epoch_us"] / 1_000_000
    duration = bench["seconds"]
    windows = bench["timeline"]
    if not windows or duration <= 0:
        raise ValueError("empty diagnostic replay")
    for op in ("put", "get", "exist"):
        count = sum((w or {}).get(op, {}).get("count", 0) for w in windows)
        if count != bench[f"{op}_ops"]:
            raise ValueError(f"incomplete {op} timeline: {count} samples")

    # Event times stay relative to replay start. A counter increment can only
    # be located between scrapes, never at an exact insertion timestamp.
    samples, growth = [], []
    previous = None
    for point in points:
        t = point["time"] - start
        if previous is not None and point["growth"] is not None:
            delta = point["growth"] - previous["growth"]
            if delta > 0 and t >= 0 and previous["time"] <= start + duration:
                growth.append([round(previous["time"] - start, 4), round(t, 4), int(delta)])
        if point["growth"] is not None:
            previous = point
        if 0 <= t <= duration:
            samples.append([round(t, 4), point["keys"], point["rss_bytes"], point.get("thp_bytes")])
    evictions = [
        [round(a - start, 4), round(b - start, 4), evicted, visited]
        for a, b, evicted, visited in intervals if b >= start and a <= start + duration
    ]
    return {
        "duration_s": duration, "windows": windows,
        "sample_columns": ["elapsed_s", "keys", "rss_bytes", "anon_huge_pages_bytes"],
        "samples": samples, "growth_intervals": growth,
        "growth_available": sum(p["growth"] is not None for p in points) >= 2,
        "eviction_intervals": evictions,
        "eviction_unpaired_count": int(evict_unpaired),
    }


def _p99_ms(window: dict | None, op: str) -> float:
    stats = (window or {}).get(op) or {}
    value = stats.get("p99_us")
    if (stats.get("count") or 0) <= 0 or not isinstance(value, (float, int)) or not math.isfinite(value):
        return math.nan
    return value / 1000


def _peak_window(data: dict):
    """Find the largest per-operation P99, retaining its actual sample count."""
    return max(
        ((value, second, op, window[op]["count"])
         for second, window in enumerate(data["windows"])
         for op in ("put", "get", "exist")
         if math.isfinite(value := _p99_ms(window, op))),
        default=None, key=lambda item: item[0],
    )


def _overview(fig, data, duration, peak, span, focus, profile, sha, colors, zh):
    """One question for the inline report: what stood out, and when?"""
    import statistics
    from matplotlib.ticker import MaxNLocator, FuncFormatter

    ink, muted = "#102844", "#50657a"
    growth, evictions = data["growth_intervals"], data["eviction_intervals"]

    def label(x, y, text, color=muted, size=11, bold=False, **kw):
        fig.text(x, y, text, va="center", color=color, fontsize=size,
                 weight="bold" if bold else "normal", **kw)

    series = {op: [_p99_ms(w, op) for w in data["windows"]] for op in colors}
    label(.043, .942, "DIAGNOSTIC REPLAY (SINGLE RUN, PROBES)  ·  NOT A/B GATE" if not zh else "单次诊断回放（含探针）· 非 A/B 门禁", "#2058ba", 9.0, True)
    label(.957, .942, f"{profile}    ·    {sha}", ha="right", size=10)
    if peak:
        value, sec, op, count = peak
        valid = [v for v in series[op] if math.isfinite(v)]
        median = statistics.median(valid)
        title = f"{span}     {op.title()} P99   {value:.2f} ms"
        if len(valid) >= 3 and median > 0:
            ratio = value / median
            title = (f"{span[:-2]} 秒，{op.title()} 1s P99 达 {value:.2f} ms（中位 {ratio:.1f}×）" if zh else
                     f"{span}    {op.title()} 1s P99 peaked at {value:.2f} ms ({ratio:.1f}× median)")
            notes = [
                f"每秒 P99 中位 {median:.2f} ms · 共 {len(data['windows'])} 窗"
                if zh else
                f"Median 1s {op.title()} P99: {median:.2f} ms ({len(data['windows'])} windows, n={count:,})"
            ]
        else:
            notes = []
        end = min(sec + 1, duration)
        if any(a < end and b > sec for a, b, _ in growth):
            notes.append("同期见 SlotMap 扩容（非因果）" if zh else "SlotMap growth overlap (non-causal)")
        if any(a < end and b > sec for a, b, *_ in evictions):
            notes.append("同期有驱逐" if zh else "Eviction overlapped")
        elif evictions or data.get("eviction_unpaired_count", 0):
            unpaired = int(data.get("eviction_unpaired_count", 0))
            if evictions and all(a >= end for a, *_ in evictions):
                noun = "pass" if len(evictions) == 1 else "passes"
                note = f"峰值早于 {len(evictions)} 次驱逐" if zh else f"Peak precedes {len(evictions)} eviction {noun}"
            else:
                note = "热点窗口未见已计时驱逐" if zh else "No timed eviction overlap"
            if unpaired > 0:
                note += f"（{unpaired} 轮未配对）" if zh else f" ({unpaired} unpaired)"
            notes.append(note)
        if count < 100:
            notes.append(f"仅 {count} 个样本" if zh else f"Small sample (n={count})")
        label(.043, .855, title, ink, 16.5, True)
        label(.043, .778, "  ·  ".join(notes), size=9.8)
    else:
        label(.043, .855, "无有效样本" if zh else "No latency samples", ink, 19, True)

    ax = fig.add_axes([.113, .293, .759, .404])
    events = fig.add_axes([.113, .125, .759, .126], sharex=ax)
    ax.set_xlim(0, duration)
    ymax = max(peak[0] * 1.26, .01) if peak else 1
    ax.set_ylim(0, ymax)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:g} ms"))
    ax.set_ylabel("1s P99 latency", fontsize=9.5, color=muted, labelpad=6)
    ax.grid(axis="y", color="#dce4ee", linewidth=.8)
    ax.set_axisbelow(True)
    ax.tick_params(labelbottom=False)
    for panel in (ax, events):
        panel.spines[:].set_visible(False)
        panel.tick_params(length=0, labelsize=10, pad=7, colors=muted)
        if peak:
            panel.axvline(focus, color="#70839a", ls=(0, (3, 3)), lw=1, zorder=1)
    events.xaxis.set_major_locator(MaxNLocator(nbins=8))
    events.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}s"))
    events.set_ylim(0, 2)
    events.set_yticks([1.5, .5], ["SlotMap 扩容", "驱逐"] if zh else ["SlotMap\ngrowth", "Eviction"])
    for y in (.5, 1.5):
        events.axhspan(y - .27, y + .27, color="#eef2f7", lw=0, zorder=0)
    for a, b, _ in growth:
        events.axvspan(a, b, ymin=.59, ymax=.91, color="#d74538", lw=2)
    for a, b, *_ in evictions:
        events.axvspan(a, b, ymin=.10, ymax=.40, color="#dd8b16", lw=1)
        ax.axvspan(a, b, color="#fff1d4", lw=0, zorder=0)
    if evictions:
        ev_start = min(a for a, *_ in evictions)
        ax.text(ev_start + duration * 0.015, ymax * 0.94, "驱逐阶段" if zh else "Eviction passes",
                fontsize=8.5, color="#b45309", weight="bold", va="top", ha="left")
    if not growth and not data["growth_available"]:
        events.text(duration / 2, 1.5, "缺测" if zh else "Unavailable", ha="center", va="center", color=muted)
    if not evictions:
        events.text(duration / 2, .5, "无已记录区间" if zh else "No timed passes", ha="center", va="center", color=muted)
    else:
        events.text(.012, .50, f"{len(evictions)} 次" if zh else f"{len(evictions)} timed",
                    transform=events.get_yaxis_transform(), ha="left", va="center",
                    fontsize=8.5, color="#92400e", weight="bold")
    label(.113, .026, "回放时间（秒）" if zh else "Replay time (seconds)", size=10)
    label(.872, .026, "色块标记事件发生的时段" if zh else "Colored marks show event intervals", size=10, ha="right")

    # Keep names readable even when the lines finish at almost the same value.
    ends = []
    for op, values in series.items():
        valid = [i for i, v in enumerate(values) if math.isfinite(v)]
        if not valid:
            continue
        color = colors[op]
        ax.step(range(len(values) + 1), values + [values[-1]], where="post", lw=2.25, color=color)
        ends.append((values[valid[-1]] / ymax, op, valid[-1]))
        y = values[peak[1]]
        if math.isfinite(y):
            ax.scatter(focus, y, color=color, edgecolors="white", linewidth=1.5, s=74, zorder=4)
    floor = .04
    for i, (y, op, last) in enumerate(sorted(ends)):
        pos = min(max(y, floor), .96 - .13 * (len(ends) - 1 - i))
        floor = pos + .13
        if last == len(series[op]) - 1:
            ax.plot([1, 1.025], [y, pos], transform=ax.transAxes, color="#9aabbd", lw=1, ls="--", clip_on=False)
        ax.text(1.03, pos, f"{op.title()} P99", transform=ax.transAxes, va="center", fontsize=10.5,
                color=colors[op], weight="bold")
    if peak:
        value, _, op, _ = peak
        right = focus < duration / 2
        # Label concurrent readings only when they clear the other markers.
        marked = []
        readings = [(vals[peak[1]], name) for name, vals in series.items() if math.isfinite(vals[peak[1]])]
        for y, name in sorted(readings, key=lambda item: -item[0]):
            if any(abs(y - prev) < .145 * ymax for prev in marked):
                continue
            marked.append(y)
            primary = name == op
            xoff = 10 if primary else 27
            ax.annotate(f"{y:.2f} ms", (focus, y), xytext=(xoff if right else -xoff, 8),
                        textcoords="offset points", ha="left" if right else "right",
                        color=colors[name], weight="bold", fontsize=13 if primary else 11,
                        bbox=dict(facecolor="white", edgecolor="none", pad=1.5))


def plot(data: dict, profile: str, sha: str, path: Path, *, zh: bool = False, detail: bool = False) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    ink, muted, grid = "#142c46", "#526981", "#dfe7f0"
    colors = {"put": "#175de3", "get": "#038777", "exist": "#8852b8"}
    red, amber = "#d44937", "#d58a19"
    duration = data["duration_s"]
    # Rounded runtime can end at the start of a populated final bin.
    if duration <= len(data["windows"]) - 1:
        duration = len(data["windows"])
    peak = _peak_window(data)
    evictions = data["eviction_intervals"]
    events = data["growth_intervals"]
    span, focus = "", None
    if peak:
        value, sec, peak_op, count = peak
        end = min(sec + 1, duration)
        span = f"{sec}–{end:.3f}".rstrip("0").rstrip(".") + " s"
        focus = (sec + end) / 2
    if not detail:
        fig = plt.figure(figsize=(10, 5.7), facecolor="white")
        try:
            _overview(fig, data, duration, peak, span, focus, profile, sha, colors, zh)
            path.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(path, dpi=160)
        finally:
            plt.close(fig)
        return
    fig = plt.figure(figsize=(12.8, 7.8), facecolor="white")
    try:
        def text(x, y, label, size=10, color=muted, weight="normal", **kwargs):
            fig.text(x, y, label, fontsize=size, color=color, weight=weight, va="center", **kwargs)

        text(.035, .955, "MOONCAKE    /    MASTER TRACE", 10, "#175de3", "bold")
        text(.967, .955, f"{profile}    /    {sha}", 10, ha="right")
        title = "没有延迟样本" if zh else "No latency samples"
        if peak:
            title = (f"{span}    {peak_op.title()} P99 达到峰值 {value:.2f} ms" if zh else
                     f"{peak_op.title()} P99 peaked at {value:.2f} ms   ·   {span}")
            growing = any(a < end and b > sec for a, b, _ in events)
            evicting = any(a < end and b > sec for a, b, *_ in evictions)
            notes = [f"该窗口有 {count:,} 次 {peak_op.title()} 操作" if zh else f"{count:,} {peak_op.title()} samples in this window"]
            if growing:
                notes.append("同期观测到哈希表扩容" if zh else "Overlaps a table growth interval")
            if evicting:
                notes.append("与驱逐时间重叠" if zh else "Overlaps an eviction pass")
            if count < 100:
                notes.append("样本较少" if zh else "Small sample")
            text(.035, .85, "     /     ".join(notes), 11)
        text(.035, .9, title, 20, ink, "bold")

        # Fixed label gutter keeps the time axes aligned across panels and reports.
        rows = [(.53, .27), (.392, .104), (.319, .04), (.165, .12), (.064, .071)]
        axes = [fig.add_axes([.212, y, .75, h]) for y, h in rows]
        latency, growth, eviction, memory, keys = axes
        labels = (["每秒 P99 耗时", "哈希表扩容", "后台驱逐", "内存占用", "驻留键数"] if zh else
                  ["P99 latency", "Table growth", "Eviction", "Memory", "Resident keys"])
        for i, (ax, (bottom, height)) in enumerate(zip(axes, rows)):
            text(.035, bottom + height - .013, labels[i], 12, ink, "bold")
            ax.set_xlim(0, duration)
            ax.set_facecolor("#f7f9fc")
            ax.spines[:].set_visible(False)
            ax.tick_params(colors=muted, labelsize=9, length=0, pad=6, labelbottom=ax is keys)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=9))
            ax.yaxis.set_major_locator(MaxNLocator(nbins=4 if ax is latency else 2))
            ax.grid(axis="x", color=grid, linewidth=.7)
            ax.set_axisbelow(True)
            if peak:
                ax.axvline(focus, color=ink, ls=(0, (3, 3)), alpha=.62, lw=1.1, zorder=4)
        text(.035, .749, "毫秒  /  ms" if zh else "Milliseconds", 10)
        for i, (op, color) in enumerate(colors.items()):
            values = [_p99_ms(w, op) for w in data["windows"]]
            latency.step(range(len(values) + 1), values + [values[-1]], where="post", color=color, lw=2)
            text(.035, .683 - i * .049, "━  " + op.title(), 11, color, "bold")
        if peak:
            latency.set_ylim(0, max(value * 1.26, .01))
            latency.scatter(focus, value, s=95, color=colors[peak_op], edgecolors="white", lw=2, zorder=5)
            latency.annotate(f"{value:.2f} ms", (focus, value), xytext=(10 if focus < duration / 2 else -10, 8),
                             textcoords="offset points", ha="left" if focus < duration / 2 else "right",
                             color=colors[peak_op], weight="bold", fontsize=11)
            if .12 < focus / duration < .88:
                latency.text(focus, 1.035, span, transform=latency.get_xaxis_transform(),
                             ha="center", fontsize=9, weight="bold", color=ink)
        for a, b, *_ in evictions:
            latency.axvspan(a, b, color="#ffdf9d", alpha=.42, lw=0, zorder=.5)
            eviction.axvspan(a, b, color=amber, lw=0)
        eviction.set_yticks([])
        text(.135, .346, f"{len(evictions)} 次" if zh else f"{len(evictions)} timed", 9)
        if not evictions:
            eviction.text(.5, .5, "无已记录区间" if zh else "No timed passes recorded",
                          transform=eviction.transAxes, ha="center", va="center", color=muted, fontsize=9)
        growth_counts = [n for _, _, n in events]
        use_log_growth = bool(growth_counts) and max(growth_counts) >= 100
        text(
            .035,
            .438,
            ("每次采样次数（对数）" if zh else "Count / scrape (log)")
            if use_log_growth
            else ("每次采样间的次数" if zh else "Count per scrape"),
            9,
        )
        if events:
            growth.bar([(a + b) / 2 for a, b, _ in events], growth_counts,
                       width=[b - a for a, b, _ in events], color=red, edgecolor=red, linewidth=1.5)
            if use_log_growth:
                from matplotlib.ticker import FixedLocator, FuncFormatter

                max_n = max(growth_counts)
                top = max_n * 1.8
                growth.set_yscale("log")
                growth.set_ylim(0.6, top)
                ticks = [10**k for k in range(0, 7) if 1 <= 10**k <= top]
                if len(ticks) > 4:
                    ticks = [ticks[0], ticks[len(ticks) // 2], ticks[-1]]
                growth.yaxis.set_major_locator(FixedLocator(ticks))
                growth.yaxis.set_minor_locator(FixedLocator([]))
                growth.yaxis.set_major_formatter(
                    FuncFormatter(lambda v, _: f"{int(v / 1000)}k" if v >= 1000 else f"{int(v)}")
                )
        else:
            growth.set_yticks([])
            growth.text(.5, .5, ("未观测到扩容" if zh else "No growth observed") if data["growth_available"]
                        else ("未采集" if zh else "Counter unavailable"), transform=growth.transAxes,
                        ha="center", va="center", color=muted)
        for axis, index, divisor, label, color, y in (
            (memory, 2, 2**30, "RSS", "#334155", .232),
            (memory, 3, 2**30, "匿名大页" if zh else "AnonHugePages", "#008c99", .192),
            (keys, 1, 1e6, "百万个" if zh else "Millions", "#526981", .083),
        ):
            pts = [(row[0], row[index] / divisor) for row in data["samples"] if row[index] is not None]
            if pts:
                # Leave gaps when scrapes are missing. THP is sampled at most once a second.
                times, readings = [], []
                for t, reading in pts:
                    if times and t - times[-1] > (2.5 if index == 3 else 1.5):
                        times.append(t)
                        readings.append(math.nan)
                    times.append(t)
                    readings.append(reading)
                axis.plot(times, readings, color=color, lw=1.7, marker=".", ms=2)
            else:
                label += " (N/A)"
            text(.035, y, ("━  " if axis is memory else "") + label, 9, color)
        text(.137, .272, "GiB", 9)
        for ax in (memory, keys) + (() if use_log_growth else (growth,)):
            ax.set_ylim(bottom=0)
        text(.035, .03, "回放时间（秒）" if zh else "Elapsed seconds", 10)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=145)
    finally:
        plt.close(fig)
