#!/usr/bin/env python3
"""Render publication-grade English trend charts (Throughput, Latency, Memory &
Eviction) from history/history.jsonl with zero legend overlap, accurate commit
dates, endpoint annotations, and clean typography.
"""

from __future__ import annotations

import json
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
    for line in history_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-max_points:]


def _build_series_points(history: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """If only one run exists in history, expand it into [base, current] using
    each commit's actual date so Day 1 already displays an accurate A/B chart.
    """
    if not history:
        return [], []

    if len(history) == 1:
        r = history[0]
        base_date = r.get("base_date") or r["date"]
        head_date = r.get("head_date") or r["date"]
        base_label = f"{base_date}\n{r['base_short']} (base)"
        cur_label = f"{head_date}\n{r['head_short']} (head)"
        base_point: dict[str, Any] = {"profiles": {}}
        cur_point: dict[str, Any] = {"profiles": {}}
        for name, p in r.get("profiles", {}).items():
            base_point["profiles"][name] = {
                "ops_per_sec": p.get("base_ops_per_sec", 0.0),
                "keys_per_sec": p.get("base_keys_per_sec", 0.0),
                "put_p50_ms": p.get("base_put_p50_ms", 0.0),
                "put_p99_ms": p.get("base_put_p99_ms", 0.0),
                "get_p99_ms": p.get("base_get_p99_ms", 0.0),
                "exist_p99_ms": p.get("base_exist_p99_ms", 0.0),
                "bytes_per_key": p.get("base_bytes_per_key", 0.0),
                "peak_rss_gib": p.get("base_peak_rss_gib", 0.0),
                "peak_util_pct": p.get("base_peak_util_pct", 0.0),
                "evict_pass_max_ms": p.get("base_evict_pass_max_ms", 0.0),
            }
            cur_point["profiles"][name] = {
                "ops_per_sec": p.get("cur_ops_per_sec", 0.0),
                "keys_per_sec": p.get("cur_keys_per_sec", 0.0),
                "put_p50_ms": p.get("cur_put_p50_ms", 0.0),
                "put_p99_ms": p.get("cur_put_p99_ms", 0.0),
                "get_p99_ms": p.get("cur_get_p99_ms", 0.0),
                "exist_p99_ms": p.get("cur_exist_p99_ms", 0.0),
                "bytes_per_key": p.get("cur_bytes_per_key", 0.0),
                "peak_rss_gib": p.get("cur_peak_rss_gib", 0.0),
                "peak_util_pct": p.get("cur_peak_util_pct", 0.0),
                "evict_pass_max_ms": p.get("cur_evict_pass_max_ms", 0.0),
            }
        return [base_label, cur_label], [base_point, cur_point]

    labels = [f"{r['date'][5:]}\n{r['head_short']}" for r in history]
    points = []
    for r in history:
        entry: dict[str, Any] = {"profiles": {}}
        for name, p in r.get("profiles", {}).items():
            entry["profiles"][name] = {
                "ops_per_sec": p.get("cur_ops_per_sec", 0.0),
                "keys_per_sec": p.get("cur_keys_per_sec", 0.0),
                "put_p50_ms": p.get("cur_put_p50_ms", 0.0),
                "put_p99_ms": p.get("cur_put_p99_ms", 0.0),
                "get_p99_ms": p.get("cur_get_p99_ms", 0.0),
                "exist_p99_ms": p.get("cur_exist_p99_ms", 0.0),
                "bytes_per_key": p.get("cur_bytes_per_key", 0.0),
                "peak_rss_gib": p.get("cur_peak_rss_gib", 0.0),
                "peak_util_pct": p.get("cur_peak_util_pct", 0.0),
                "evict_pass_max_ms": p.get("cur_evict_pass_max_ms", 0.0),
            }
        points.append(entry)
    return labels, points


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
    ax.grid(True, linestyle="--", alpha=0.35, color="#9ca3af")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#9ca3af")
    ax.spines["bottom"].set_color("#9ca3af")
    rot = 25 if len(labels) > 5 else 0
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=8.5, rotation=rot)
    if len(xs) == 2:
        ax.set_xlim(-0.18, 1.32)
    else:
        ax.set_xlim(-0.25, len(xs) - 0.55)
    if fmt_thousands:
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:,.0f}"))


def _pad_ylim(ax: Any, vals: list[float], floor_zero: bool = True) -> None:
    clean = [v for v in vals if v is not None]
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
    """Annotate the rightmost data point of each series with collision avoidance."""
    if not xs or not series_items:
        return
    last_x = xs[-1]
    ymin, ymax = ax.get_ylim()
    yrange = max(ymax - ymin, 1e-9)
    min_gap = yrange * 0.075

    # Sort endpoints bottom-up and push overlapping labels apart slightly.
    entries = []
    for ys, color, _ in series_items:
        if ys and ys[-1] is not None:
            entries.append([float(ys[-1]), float(ys[-1]), color])
    entries.sort(key=lambda e: e[0])
    for i in range(1, len(entries)):
        if entries[i][1] - entries[i - 1][1] < min_gap:
            entries[i][1] = entries[i - 1][1] + min_gap

    for raw_y, label_y, color in entries:
        ax.annotate(
            value_fmt.format(raw_y),
            xy=(last_x, raw_y),
            xytext=(last_x + (0.04 if len(xs) == 2 else 0.08), label_y),
            fontsize=8,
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
    history = load_history(history_path, max_points=30)
    labels, points = _build_series_points(history)
    if not points:
        return {}

    profile_names: list[str] = []
    for pt in points:
        for name in pt["profiles"]:
            if name not in profile_names:
                profile_names.append(name)

    xs = list(range(len(labels)))

    # 1. Throughput chart (Ops/s & Keys/s) — shared bottom legend, zero overlap
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.9), dpi=160)
    ops_series, keys_series = [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        ops = [pt["profiles"].get(pname, {}).get("ops_per_sec", 0.0) for pt in points]
        keys = [pt["profiles"].get(pname, {}).get("keys_per_sec", 0.0) for pt in points]
        (ln,) = ax1.plot(xs, ops, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
        ax2.plot(xs, keys, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
        handles.append(ln)
        leg_labels.append(pname)
        ops_series.append((ops, c, pname))
        keys_series.append((keys, c, pname))

    _style_axis(ax1, "Batch RPC Throughput (Ops/s)", "Ops / sec", xs, labels, fmt_thousands=True)
    _style_axis(ax2, "Key Throughput (Keys/s)", "Keys / sec", xs, labels, fmt_thousands=True)
    _pad_ylim(ax1, [v for ys, _, _ in ops_series for v in ys])
    _pad_ylim(ax2, [v for ys, _, _ in keys_series for v in ys])
    _annotate_endpoints(ax1, xs, ops_series, "{:,.0f}")
    _annotate_endpoints(ax2, xs, keys_series, "{:,.0f}")
    fig.suptitle("Mooncake Master — Throughput Trend", fontsize=13.5, fontweight="bold", y=0.97)
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.07, right=0.96, top=0.84, bottom=0.22, wspace=0.26)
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
        put_p99 = [pt["profiles"].get(pname, {}).get("put_p99_ms", 0.0) for pt in points]
        put_p50 = [pt["profiles"].get(pname, {}).get("put_p50_ms", 0.0) for pt in points]
        get_p99 = [pt["profiles"].get(pname, {}).get("get_p99_ms", 0.0) for pt in points]
        (ln,) = ax1.plot(xs, put_p99, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
        ax2.plot(xs, put_p50, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
        ax3.plot(xs, get_p99, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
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
    fig.suptitle("Mooncake Master — Latency Trend", fontsize=13.5, fontweight="bold", y=0.97)
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.055, right=0.97, top=0.84, bottom=0.22, wspace=0.28)
    lat_path = out_dir / "trend_latency.png"
    fig.savefig(lat_path)
    plt.close(fig)

    # 3. Memory & Eviction Health chart (B/key, Peak RSS, Max Eviction Pass)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15.0, 4.9), dpi=160)
    bpk_s, rss_s, ev_s = [], [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        bpk = [pt["profiles"].get(pname, {}).get("bytes_per_key", 0.0) for pt in points]
        rss = [pt["profiles"].get(pname, {}).get("peak_rss_gib", 0.0) for pt in points]
        ev = [pt["profiles"].get(pname, {}).get("evict_pass_max_ms", 0.0) for pt in points]
        if any(v > 0 for v in bpk):
            (ln,) = ax1.plot(xs, bpk, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
            handles.append(ln)
            leg_labels.append(pname)
            bpk_s.append((bpk, c, pname))
        if any(v > 0 for v in rss):
            ax2.plot(xs, rss, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
            rss_s.append((rss, c, pname))
        if any(v > 0 for v in ev):
            ax3.plot(xs, ev, marker=mk, markersize=6, linewidth=2.2, color=c, label=pname)
            ev_s.append((ev, c, pname))

    _style_axis(ax1, "Memory Overhead per Key", "Bytes / key", xs, labels, fmt_thousands=True)
    _style_axis(ax2, "Peak Master RSS", "RSS (GiB)", xs, labels)
    _style_axis(ax3, "Max Eviction Pass Latency", "Duration (ms)", xs, labels)
    _pad_ylim(ax1, [v for ys, _, _ in bpk_s for v in ys], floor_zero=False)
    _pad_ylim(ax2, [v for ys, _, _ in rss_s for v in ys], floor_zero=False)
    if ev_s:
        _pad_ylim(ax3, [v for ys, _, _ in ev_s for v in ys])
        _annotate_endpoints(ax3, xs, ev_s, "{:.1f}")
    else:
        ax3.text(0.5, 0.5, "N/A (no eviction)", ha="center", va="center", transform=ax3.transAxes, color="#6b7280")
    _annotate_endpoints(ax1, xs, bpk_s, "{:,.0f}")
    _annotate_endpoints(ax2, xs, rss_s, "{:.2f}")
    fig.suptitle("Mooncake Master — Memory & Eviction Health Trend", fontsize=13.5, fontweight="bold", y=0.97)
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.06, right=0.97, top=0.84, bottom=0.22, wspace=0.28)
    mem_path = out_dir / "trend_memory_eviction.png"
    fig.savefig(mem_path)
    plt.close(fig)

    return {
        "throughput": tp_path,
        "latency": lat_path,
        "memory_eviction": mem_path,
    }
