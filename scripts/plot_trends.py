#!/usr/bin/env python3
"""Render publication-grade English trend charts (Throughput, Latency, Memory &
Eviction) from history/history.jsonl with zero legend overlap, NaN handling for
missing data, non-overlapping 30-day sparse X-axis ticks, and endpoint labels.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402


PALETTE = [
    "#2563eb",  # blue
    "#dc2626",  # red
    "#059669",  # emerald
    "#d97706",  # amber
    "#7c3aed",  # violet
    "#0891b2",  # cyan
]

MARKERS = ["o", "s", "D", "^", "v", "P"]


def load_history(history_path: Path, max_points: int = 30) -> list[dict[str, Any]]:
    if not history_path.is_file():
        return []
    rows = []
    for idx, line in enumerate(
        history_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError as exc:
            print(
                f"[history] warning: skipping malformed JSONL line {idx} in {history_path}: {exc}",
                flush=True,
            )
    return rows[-max_points:]


def _as_float(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return float("nan")
    try:
        f = float(val)
        return f if math.isfinite(f) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _extract_side(p: dict[str, Any], prefix: str) -> dict[str, float]:
    return {
        "ops_per_sec": _as_float(p.get(f"{prefix}_ops_per_sec")),
        "keys_per_sec": _as_float(p.get(f"{prefix}_keys_per_sec")),
        "put_p50_ms": _as_float(p.get(f"{prefix}_put_p50_ms")),
        "put_p99_ms": _as_float(p.get(f"{prefix}_put_p99_ms")),
        "get_p99_ms": _as_float(p.get(f"{prefix}_get_p99_ms")),
        "exist_p99_ms": _as_float(p.get(f"{prefix}_exist_p99_ms")),
        "bytes_per_key": _as_float(p.get(f"{prefix}_bytes_per_key")),
        "peak_rss_gib": _as_float(p.get(f"{prefix}_peak_rss_gib")),
        "peak_util_pct": _as_float(p.get(f"{prefix}_peak_util_pct")),
        "evict_pass_max_ms": _as_float(p.get(f"{prefix}_evict_pass_max_ms")),
    }


def _scale_signature(run_record: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    """Return a hashable workload-scale signature from per-profile amplify settings."""
    profiles = run_record.get("profiles") or {}
    return tuple(sorted((name, p.get("amplify")) for name, p in profiles.items()))


def _filter_latest_scale_cohort(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only the contiguous trailing cohort matching the latest run's scale
    (profile amplify values) so scale transitions (e.g., 2M -> 200M keys) never
    draw misleading 10x-100x cliffs across incomparable points.
    """
    if len(history) <= 1:
        return history
    latest_sig = _scale_signature(history[-1])
    cohort: list[dict[str, Any]] = []
    for row in reversed(history):
        if _scale_signature(row) == latest_sig:
            cohort.append(row)
        else:
            break
    cohort.reverse()
    return cohort


def _format_scale_subtitle(latest_run: dict[str, Any]) -> str:
    profiles = latest_run.get("profiles") or {}
    amps = sorted({int(p["amplify"]) for p in profiles.values() if p.get("amplify") is not None})
    if not amps:
        return ""
    max_amp = max(amps)
    amp_str = "/".join(str(a) for a in amps)
    if max_amp >= 150:
        return f"200M-key scale, amplify={amp_str}"
    if max_amp >= 80:
        return f"100M-key scale, amplify={amp_str}"
    return f"scale: amplify={amp_str}"


def _build_series_points(history: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Always anchor on the first record's base point + every run's head point
    within the latest scale cohort so charts never mix incompatible scales.
    """
    history = _filter_latest_scale_cohort(history)
    if not history:
        return [], []

    first = history[0]
    base_date = first.get("base_date") or first["date"]
    labels: list[str] = []
    points: list[dict[str, Any]] = []

    if len(history) == 1:
        head_date = first.get("head_date") or first["date"]
        labels.append(f"{base_date}\n{first['base_short']} (base)")
        labels.append(f"{head_date}\n{first['head_short']} (head)")
        points.append({"profiles": {n: _extract_side(p, "base") for n, p in first.get("profiles", {}).items()}})
        points.append({"profiles": {n: _extract_side(p, "cur") for n, p in first.get("profiles", {}).items()}})
        return labels, points

    # Multi-day timeline: start with base anchor, then each unique (head_date, head_short) point
    # (keeping the latest record if duplicate same-day points ever appear in history).
    labels.append(f"{base_date[5:]}\n{first['base_short']}")
    points.append({"profiles": {n: _extract_side(p, "base") for n, p in first.get("profiles", {}).items()}})
    for r in history:
        d = r.get("head_date") or r["date"]
        lbl = f"{d[5:]}\n{r['head_short']}"
        pt = {"profiles": {n: _extract_side(p, "cur") for n, p in r.get("profiles", {}).items()}}
        if labels and labels[-1] == lbl:
            points[-1] = pt
        else:
            labels.append(lbl)
            points.append(pt)
    return labels, points


def _select_tick_indices(n: int, max_ticks: int = 7) -> list[int]:
    """Select evenly spaced X-axis tick indices (always including first and last)
    so 30-day charts never suffer from overlapping labels.
    """
    if n <= max_ticks:
        return list(range(n))
    step = (n - 1) / (max_ticks - 1)
    idxs = sorted({round(i * step) for i in range(max_ticks)})
    if idxs[-1] != n - 1:
        idxs[-1] = n - 1
    return idxs


def _style_axis(
    ax: Any,
    title: str,
    ylabel: str,
    xs: list[int],
    labels: list[str],
    fmt_thousands: bool = False,
) -> None:
    ax.set_title(title, fontsize=11, fontweight="bold", pad=10, color="#111827")
    ax.set_ylabel(ylabel, fontsize=9.5, color="#374151")
    ax.grid(True, axis="y", linestyle="-", alpha=0.45, color="#e2e8f0", linewidth=0.9)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.tick_params(axis="y", length=0, colors="#475569", labelsize=8.8)
    ax.tick_params(axis="x", length=3, color="#cbd5e1", colors="#334155")

    tick_idxs = _select_tick_indices(len(labels), max_ticks=7)
    tick_labels = [
        labels[i].split("\n")[0] if len(labels) > 8 else labels[i] for i in tick_idxs
    ]
    rot = 20 if len(labels) > 6 else 0
    ax.set_xticks(tick_idxs)
    ax.set_xticklabels(tick_labels, fontsize=8.4, rotation=rot)

    if len(xs) == 2:
        ax.set_xlim(-0.18, 1.32)
    else:
        right_pad = max(0.48, (len(xs) - 1) * 0.145)
        ax.set_xlim(-0.35, (len(xs) - 1) + right_pad)
    if fmt_thousands:
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: _fmt_compact(x)))


def _fmt_compact(x: float) -> str:
    ax = abs(x)
    if ax >= 1_000_000:
        s = f"{x / 1_000_000:.2f}".rstrip("0").rstrip(".")
        return f"{s}M"
    if ax >= 10_000:
        return f"{x / 1_000:.0f}k"
    if ax >= 1_000:
        s = f"{x / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{s}k"
    return f"{x:,.0f}"


def _fmt_compact_value(x: float) -> str:
    ax = abs(x)
    if ax >= 1_000_000:
        return f"{x / 1_000_000:.2f}M"
    if ax >= 10_000:
        return f"{x / 1_000:.1f}k" if ax < 100_000 else f"{x / 1_000:.0f}k"
    return f"{x:,.0f}"


def _add_chart_header(fig: Any, title: str, subtitle: str) -> None:
    fig.suptitle(title, fontsize=13.5, fontweight="bold", y=0.965, color="#0f172a")
    if subtitle:
        fig.text(0.5, 0.905, subtitle, ha="center", va="center", fontsize=9.2, color="#64748b")


def _pad_ylim(ax: Any, vals: list[float], floor_zero: bool = True) -> None:
    clean = [v for v in vals if v is not None and math.isfinite(v)]
    if not clean:
        return
    lo, hi = min(clean), max(clean)
    span = hi - lo if hi > lo else max(abs(hi) * 0.25, 1.0)
    ymin = max(0.0, lo - span * 0.16) if floor_zero else lo - span * 0.16
    ymax = hi + span * 0.18
    ax.set_ylim(ymin, ymax)


def _annotate_endpoints(
    ax: Any,
    xs: list[int],
    series_items: list[tuple[list[float], str, str]],
    value_fmt: str,
) -> None:
    if not xs or not series_items:
        return
    last_x = xs[-1]
    ymin, ymax = ax.get_ylim()
    yrange = max(ymax - ymin, 1e-9)
    min_gap = yrange * 0.075

    entries = []
    for ys, color, _ in series_items:
        if ys and math.isfinite(ys[-1]):
            entries.append([float(ys[-1]), float(ys[-1]), color])
    entries.sort(key=lambda e: e[0])
    for i in range(1, len(entries)):
        if entries[i][1] - entries[i - 1][1] < min_gap:
            entries[i][1] = entries[i - 1][1] + min_gap

    dx = 0.05 if len(xs) == 2 else max(0.14, (len(xs) - 1) * 0.032)
    for raw_y, label_y, color in entries:
        text = value_fmt(raw_y) if callable(value_fmt) else value_fmt.format(raw_y)
        if abs(label_y - raw_y) > yrange * 0.025:
            ax.plot(
                [last_x + dx * 0.18, last_x + dx * 0.85],
                [raw_y, label_y],
                color=color,
                alpha=0.45,
                linewidth=0.9,
                linestyle="--",
                clip_on=False,
            )
        ax.annotate(
            text,
            xy=(last_x, raw_y),
            xytext=(last_x + dx, label_y),
            fontsize=8.1,
            fontweight="bold",
            color=color,
            va="center",
            ha="left",
            clip_on=False,
        )


def _add_shared_legend(fig: Any, handles: list[Any], labels: list[str]) -> None:
    if not handles:
        return
    ncol = min(len(handles), 4)
    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.01),
        ncol=ncol,
        frameon=True,
        facecolor="#f9fafb",
        edgecolor="#e5e7eb",
        fontsize=9,
        handlelength=2.2,
        columnspacing=1.6,
    )


def generate_trend_charts(history_path: Path, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    history = _filter_latest_scale_cohort(load_history(history_path, max_points=30))
    labels, points = _build_series_points(history)
    if not points:
        return {}
    scale_note = _format_scale_subtitle(history[-1])
    sub_suffix = f"  ·  {scale_note}" if scale_note else ""

    profile_names: list[str] = []
    for pt in points:
        for name in pt["profiles"]:
            if name not in profile_names:
                profile_names.append(name)

    xs = list(range(len(labels)))
    ms = 6 if len(xs) <= 10 else 4

    def _series(pname: str, key: str) -> list[float]:
        return [
            _as_float(pt["profiles"].get(pname, {}).get(key))
            for pt in points
        ]

    # 1. Throughput chart (Ops/s & Keys/s)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.9), dpi=160)
    ops_series, keys_series = [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        ops = _series(pname, "ops_per_sec")
        keys = _series(pname, "keys_per_sec")
        (ln,) = ax1.plot(xs, ops, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
        ax2.plot(xs, keys, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
        handles.append(ln)
        leg_labels.append(pname)
        ops_series.append((ops, c, pname))
        keys_series.append((keys, c, pname))

    _style_axis(ax1, "Batch RPC Throughput (Ops/s)", "Ops / sec", xs, labels, fmt_thousands=True)
    _style_axis(ax2, "Key Throughput (Keys/s)", "Keys / sec", xs, labels, fmt_thousands=True)
    _pad_ylim(ax1, [v for ys, _, _ in ops_series for v in ys])
    _pad_ylim(ax2, [v for ys, _, _ in keys_series for v in ys])
    _annotate_endpoints(ax1, xs, ops_series, _fmt_compact_value)
    _annotate_endpoints(ax2, xs, keys_series, _fmt_compact_value)
    _add_chart_header(fig, "Mooncake Master — Throughput Trend", f"Higher is better{sub_suffix}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.065, right=0.955, top=0.80, bottom=0.22, wspace=0.24)
    tp_path = out_dir / "trend_throughput.png"
    fig.savefig(tp_path)
    plt.close(fig)

    # 2. Latency chart — 3 clean panels: Put p99, Put p50, Get p99
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15.0, 4.9), dpi=160)
    p99_s, p50_s, get99_s = [], [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        put_p99 = _series(pname, "put_p99_ms")
        put_p50 = _series(pname, "put_p50_ms")
        get_p99 = _series(pname, "get_p99_ms")
        (ln,) = ax1.plot(xs, put_p99, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
        ax2.plot(xs, put_p50, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
        ax3.plot(xs, get_p99, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
        handles.append(ln)
        leg_labels.append(pname)
        p99_s.append((put_p99, c, pname))
        p50_s.append((put_p50, c, pname))
        get99_s.append((get_p99, c, pname))

    _style_axis(ax1, "Put Tail Latency (p99)", "Latency (ms)", xs, labels)
    _style_axis(ax2, "Put Median Latency (p50)", "Latency (ms)", xs, labels)
    _style_axis(ax3, "Get Tail Latency (p99)", "Latency (ms)", xs, labels)
    _pad_ylim(ax1, [v for ys, _, _ in p99_s for v in ys])
    _pad_ylim(ax2, [v for ys, _, _ in p50_s for v in ys])
    _pad_ylim(ax3, [v for ys, _, _ in get99_s for v in ys])
    _annotate_endpoints(ax1, xs, p99_s, "{:.2f}")
    _annotate_endpoints(ax2, xs, p50_s, "{:.2f}")
    _annotate_endpoints(ax3, xs, get99_s, "{:.2f}")
    _add_chart_header(fig, "Mooncake Master — Latency Trend", f"Lower is better{sub_suffix}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.055, right=0.96, top=0.80, bottom=0.22, wspace=0.26)
    lat_path = out_dir / "trend_latency.png"
    fig.savefig(lat_path)
    plt.close(fig)

    # 3. Memory & Eviction Health chart (Sync B/key, Peak RSS, Max Eviction Pass)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15.0, 4.9), dpi=160)
    bpk_s, rss_s, ev_s = [], [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        bpk = _series(pname, "bytes_per_key")
        rss = _series(pname, "peak_rss_gib")
        ev = _series(pname, "evict_pass_max_ms")
        if any(math.isfinite(v) and v > 0 for v in bpk):
            (ln,) = ax1.plot(xs, bpk, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
            handles.append(ln)
            leg_labels.append(pname)
            bpk_s.append((bpk, c, pname))
        if any(math.isfinite(v) and v > 0 for v in rss):
            ax2.plot(xs, rss, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
            rss_s.append((rss, c, pname))
        if any(math.isfinite(v) and v > 0 for v in ev):
            ax3.plot(xs, ev, marker=mk, markersize=ms, linewidth=2.0, color=c, label=pname)
            ev_s.append((ev, c, pname))

    _style_axis(ax1, "Memory Overhead per Key (Sync)", "Bytes / key", xs, labels)
    _style_axis(ax2, "Peak Master RSS", "RSS (GiB)", xs, labels)
    _style_axis(ax3, "Max Eviction Pass Latency", "Duration (ms)", xs, labels, fmt_thousands=True)
    _pad_ylim(ax1, [v for ys, _, _ in bpk_s for v in ys], floor_zero=True)
    _pad_ylim(ax2, [v for ys, _, _ in rss_s for v in ys], floor_zero=True)
    if ev_s:
        _pad_ylim(ax3, [v for ys, _, _ in ev_s for v in ys])
        _annotate_endpoints(ax3, xs, ev_s, lambda v: f"{v:,.0f}")
    else:
        ax3.text(0.5, 0.5, "N/A (no eviction)", ha="center", va="center", transform=ax3.transAxes, color="#6b7280")
    _annotate_endpoints(ax1, xs, bpk_s, "{:,.0f}")
    _annotate_endpoints(ax2, xs, rss_s, "{:.2f}")
    _add_chart_header(fig, "Mooncake Master — Memory & Eviction Health", f"Lower is better{sub_suffix}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.055, right=0.96, top=0.80, bottom=0.22, wspace=0.26)
    mem_path = out_dir / "trend_memory_eviction.png"
    fig.savefig(mem_path)
    plt.close(fig)

    return {
        "throughput": tp_path,
        "latency": lat_path,
        "memory_eviction": mem_path,
    }


def generate_latency_2d_charts(
    latency_2d: dict[str, Any] | None,
    out_dir: Path,
) -> dict[str, Path]:
    """Render two strictly separate 2D latency charts (Scale x Offered Load):
    1) latency_2d_curves.png  — Faceted Throughput-Latency (hockey-stick) curves per Key Scale
    2) latency_2d_heatmap.png — 2D Scale x Target Load heatmap colored by A/B latency delta %
    """
    if not latency_2d or not latency_2d.get("cells"):
        return {}

    scales: list[str] = list(latency_2d.get("scales") or [])
    loads: list[str] = list(latency_2d.get("loads") or [])
    cells: list[dict[str, Any]] = list(latency_2d.get("cells") or [])
    if not scales or not loads:
        return {}

    cell_map: dict[tuple[str, str], dict[str, Any]] = {
        (str(c["scale_label"]), str(c["load_label"])): c for c in cells
    }
    valid_cells = [c for c in cells if c.get("status") == "ok"]
    if not valid_cells:
        return {}

    out_dir.mkdir(parents=True, exist_ok=True)
    profile = str(latency_2d.get("profile", "fast25-toolagent"))
    base_short = str(latency_2d.get("base_short", "base"))
    head_short = str(latency_2d.get("head_short", "head"))

    # ── Chart 1: Faceted Throughput-Latency Curves (2 rows: Put p99, Get p99; cols = scales) ──
    n_scales = len(scales)
    fig, axes = plt.subplots(
        2,
        n_scales,
        figsize=(max(11.5, 4.8 * n_scales), 7.6),
        dpi=150,
        squeeze=False,
    )

    all_ops = [
        v
        for c in valid_cells
        for v in (_as_float(c.get("base_ops_per_sec")), _as_float(c.get("cur_ops_per_sec")))
        if math.isfinite(v) and v > 0
    ]
    xmax_k = (max(all_ops) / 1000.0 * 1.14) if all_ops else 140.0

    row_specs = [
        ("Put Tail Latency (p99)", "base_put_p99_ms", "cur_put_p99_ms", "Put p99 (ms)"),
        ("Get Tail Latency (p99)", "base_get_p99_ms", "cur_get_p99_ms", "Get p99 (ms)"),
    ]
    handles: list[Any] = []
    leg_labels: list[str] = []

    for row_idx, (row_title, bk, ck, ylabel) in enumerate(row_specs):
        row_vals = [
            v
            for c in valid_cells
            for v in (_as_float(c.get(bk)), _as_float(c.get(ck)))
            if math.isfinite(v) and v >= 0
        ]
        ymax = (max(row_vals) * 1.22) if row_vals else 10.0

        for col_idx, slabel in enumerate(scales):
            ax = axes[row_idx][col_idx]
            base_pts: list[tuple[float, float]] = []
            cur_pts: list[tuple[float, float]] = []
            for llabel in loads:
                c = cell_map.get((slabel, llabel))
                if not c or c.get("status") != "ok":
                    continue
                bx = _as_float(c.get("base_ops_per_sec")) / 1000.0
                by = _as_float(c.get(bk))
                cx = _as_float(c.get("cur_ops_per_sec")) / 1000.0
                cy = _as_float(c.get(ck))
                if math.isfinite(bx) and math.isfinite(by):
                    base_pts.append((bx, by))
                if math.isfinite(cx) and math.isfinite(cy):
                    cur_pts.append((cx, cy))

            base_pts.sort(key=lambda t: t[0])
            cur_pts.sort(key=lambda t: t[0])

            if base_pts:
                (ln_b,) = ax.plot(
                    [p[0] for p in base_pts],
                    [p[1] for p in base_pts],
                    linestyle="--",
                    marker="o",
                    markersize=6.0,
                    linewidth=2.0,
                    color="#64748b",
                    label=f"{base_short} (base)",
                )
                if not handles:
                    handles.append(ln_b)
                    leg_labels.append(f"{base_short} (base)")
            if cur_pts:
                (ln_c,) = ax.plot(
                    [p[0] for p in cur_pts],
                    [p[1] for p in cur_pts],
                    linestyle="-",
                    marker="s",
                    markersize=6.5,
                    linewidth=2.3,
                    color="#2563eb",
                    label=f"{head_short} (head)",
                )
                if len(handles) < 2:
                    handles.append(ln_c)
                    leg_labels.append(f"{head_short} (head)")
                y_off = ymax * 0.045
                for idx_pt, (cx, cy) in enumerate(cur_pts):
                    fmt = f"{cy:.1f}" if cy >= 10 else f"{cy:.2f}"
                    if len(cur_pts) == 1 and len(base_pts) == 1 and base_pts[0][1] > 0:
                        dp = (cy - base_pts[0][1]) / base_pts[0][1] * 100.0
                        fmt = f"{fmt} ms ({dp:+.1f}%)"
                    by_match = base_pts[idx_pt][1] if idx_pt < len(base_pts) else cy
                    place_below = cy < by_match and (cy - y_off) > ymax * 0.06
                    ax.annotate(
                        fmt,
                        xy=(cx, cy),
                        xytext=(cx, cy - y_off if place_below else cy + y_off),
                        fontsize=8.2,
                        fontweight="bold",
                        color="#1d4ed8",
                        ha="center",
                        va="top" if place_below else "bottom",
                    )
                if len(cur_pts) == 1:
                    ax.text(
                        0.05,
                        0.92,
                        "Unpaced Max only\n(reused from main gate)",
                        transform=ax.transAxes,
                        ha="left",
                        va="top",
                        fontsize=7.6,
                        color="#64748b",
                    )

            title = f"{slabel} Keys — {row_title}"
            ax.set_title(title, fontsize=10.5, fontweight="bold", pad=8, color="#0f172a")
            if col_idx == 0:
                ax.set_ylabel(ylabel, fontsize=9.2, color="#475569")
            if row_idx == 1:
                ax.set_xlabel("Measured Throughput (k Ops/s)", fontsize=9.0, color="#475569")
            ax.set_xlim(0.0, xmax_k)
            ax.set_ylim(0.0, ymax)
            ax.grid(True, axis="y", linestyle="-", alpha=0.45, color="#e2e8f0", linewidth=0.9)
            ax.set_axisbelow(True)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.spines["left"].set_visible(False)
            ax.spines["bottom"].set_color("#cbd5e1")
            ax.tick_params(axis="y", length=0, colors="#475569", labelsize=8.6)
            ax.tick_params(axis="x", length=3, color="#cbd5e1", colors="#334155")

    _add_chart_header(
        fig,
        f"Mooncake Master — Latency vs Throughput ({profile})",
        f"Lower is better  ·  {base_short} (dashed) → {head_short} (solid)",
    )
    if handles:
        _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.06, right=0.975, top=0.82, bottom=0.14, wspace=0.20, hspace=0.32)
    curves_path = out_dir / "latency_2d_curves.png"
    fig.savefig(curves_path)
    plt.close(fig)

    # ── Chart 2: 2D Scale x Target Load Heatmap (Put p99 & Get p99) ──
    import numpy as np

    fig, (ax_put, ax_get) = plt.subplots(1, 2, figsize=(13.6, 5.2), dpi=150)
    cmap = plt.get_cmap("RdYlGn_r").with_extremes(bad="#e5e7eb")

    heat_specs = [
        (ax_put, "Put p99 Latency (Scale × Target Load)", "cur_put_p99_ms", "put_p99_delta_pct"),
        (ax_get, "Get p99 Latency (Scale × Target Load)", "cur_get_p99_ms", "get_p99_delta_pct"),
    ]
    def heat_label(cell: dict[str, Any], delta_key: str) -> str:
        if cell.get("comparable") is False:
            return "incomparable"
        op = delta_key.split("_")[0]
        cur_ops_n = cell.get("op_samples", {}).get(op)
        base_ops_n = cell.get("base_op_samples", {}).get(op)
        if cur_ops_n == 0 or base_ops_n == 0:
            return "no samples"
        if cell.get("off_target"):
            return "off target"
        if "paired_p99" not in cell:  # Historical reports predate paired runs.
            return ""
        bounds = cell["paired_p99"].get(op, {}).get("ci95_pct")
        if not bounds:
            return "no CI"
        lo, hi = bounds
        delta = _as_float(cell.get(delta_key))
        if (lo > 0 and delta > 0) or (hi < 0 and delta < 0):
            return ""
        return "uncertain"

    im_ref = None
    for ax, title, val_k, delta_k in heat_specs:
        mat = np.full((len(scales), len(loads)), np.nan, dtype=float)
        for r_i, slabel in enumerate(scales):
            for c_i, llabel in enumerate(loads):
                c = cell_map.get((slabel, llabel))
                if c and c.get("status") == "ok" and not heat_label(c, delta_k):
                    d = _as_float(c.get(delta_k))
                    if math.isfinite(d):
                        mat[r_i, c_i] = d

        im = ax.imshow(mat, cmap=cmap, vmin=-25.0, vmax=25.0, aspect="auto")
        im_ref = im
        ax.set_title(title, fontsize=11.0, fontweight="bold", pad=10, color="#111827")
        ax.set_xticks(range(len(loads)))
        ax.set_xticklabels(
            [f"{lbl}\n(unpaced)" if lbl.lower() == "max" else f"{lbl} Ops/s" for lbl in loads],
            fontsize=9.0,
        )
        ax.set_yticks(range(len(scales)))
        ax.set_yticklabels([f"{s} Keys" for s in scales], fontsize=9.5, fontweight="bold")
        ax.set_xlabel("Target Offered Load", fontsize=9.5, color="#374151", labelpad=8)
        if ax is ax_put:
            ax.set_ylabel("Key Scale", fontsize=9.5, color="#374151")

        # Subtle white cell gridlines
        ax.set_xticks(np.arange(-0.5, len(loads), 1), minor=True)
        ax.set_yticks(np.arange(-0.5, len(scales), 1), minor=True)
        ax.grid(which="minor", color="#ffffff", linestyle="-", linewidth=2.0)
        ax.tick_params(which="minor", bottom=False, left=False)

        for r_i, slabel in enumerate(scales):
            for c_i, llabel in enumerate(loads):
                c = cell_map.get((slabel, llabel))
                if not c or c.get("status") != "ok":
                    na_text = "—" if (c and c.get("status") == "skipped") else "N/A"
                    ax.text(c_i, r_i, na_text, ha="center", va="center", fontsize=9.5, color="#6b7280")
                    continue
                cur_ms = _as_float(c.get(val_k))
                delta = _as_float(c.get(delta_k))
                cur_ops = _as_float(c.get("cur_ops_per_sec"))
                if not math.isfinite(cur_ms):
                    ax.text(c_i, r_i, "N/A", ha="center", va="center", fontsize=9.5, color="#6b7280")
                    continue
                d_disp = 0.0 if (not math.isfinite(delta) or abs(delta) < 0.05) else delta
                d_str = f"{d_disp:+.1f}%" if math.isfinite(delta) else "N/A"
                ops_str = f"{cur_ops / 1000.0:.0f}k/s" if math.isfinite(cur_ops) else ""
                fg = "#ffffff" if (math.isfinite(delta) and abs(min(max(delta, -25.0), 25.0)) >= 16.0) else "#111827"
                label = heat_label(c, delta_k)
                if label:
                    fg = "#111827"
                op_name = delta_k.split("_")[0]
                ci_bounds = c.get("paired_p99", {}).get(op_name, {}).get("ci95_pct")
                if ci_bounds and len(ci_bounds) == 2:
                    lo, hi = ci_bounds
                    if max(abs(lo), abs(hi)) >= 10:
                        ci_txt = f"[{lo:+.0f},{hi:+.0f}]%"
                    else:
                        ci_txt = f"[{lo:+.1f},{hi:+.1f}]%"
                    short_ops = f"{cur_ops / 1000.0:.0f}k" if math.isfinite(cur_ops) else ""
                    foot_str = f"{short_ops} · {ci_txt}" if short_ops else ci_txt
                else:
                    foot_str = ops_str
                sub_fg = "#f3f4f6" if fg == "#ffffff" else "#374151"
                med_str = f"Med {d_str}" if math.isfinite(delta) else "N/A"
                if label:
                    ax.text(c_i, r_i - 0.25, f"{cur_ms:.2f} ms", ha="center", va="center", fontsize=9.8, fontweight="bold", color=fg)
                    ax.text(c_i, r_i - 0.02, med_str, ha="center", va="center", fontsize=8.0, fontweight="bold", color=fg)
                    ax.text(c_i, r_i + 0.17, f"({label})", ha="center", va="center", fontsize=7.2, color=sub_fg)
                    if foot_str:
                        ax.text(c_i, r_i + 0.36, foot_str, ha="center", va="center", fontsize=6.1 if ci_bounds else 7.4, color=sub_fg)
                else:
                    ax.text(c_i, r_i - 0.19, f"{cur_ms:.2f} ms", ha="center", va="center", fontsize=10.2, fontweight="bold", color=fg)
                    ax.text(c_i, r_i + 0.08, f"({med_str})", ha="center", va="center", fontsize=8.6, fontweight="bold", color=fg)
                    if foot_str:
                        ax.text(c_i, r_i + 0.34, foot_str, ha="center", va="center", fontsize=6.4 if ci_bounds else 7.8, color=sub_fg)

    _add_chart_header(
        fig,
        f"Mooncake Master — 2D Latency Matrix ({profile})",
        f"{base_short} → {head_short}  ·  Middle: Median P99 Δ%  ·  Footer: Ops/s · Paired-mean 95% CI",
    )
    fig.subplots_adjust(left=0.085, right=0.89, top=0.79, bottom=0.16, wspace=0.22)
    if im_ref is not None:
        cbar_ax = fig.add_axes([0.91, 0.16, 0.018, 0.63])
        cbar = fig.colorbar(im_ref, cax=cbar_ax)
        cbar.set_label("Median Δ% (green = faster, red = slower)", fontsize=9.0, color="#374151")
    heatmap_path = out_dir / "latency_2d_heatmap.png"
    fig.savefig(heatmap_path)
    plt.close(fig)

    return {
        "latency_2d_curves": curves_path,
        "latency_2d_heatmap": heatmap_path,
    }
