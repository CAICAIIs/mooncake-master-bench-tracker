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


# Colorblind-safe Okabe-Ito-inspired palette (distinct in hue and marker shape).
PALETTE = [
    "#2563eb",  # blue
    "#d55e00",  # vermilion
    "#009e73",  # bluish green / teal
    "#7c3aed",  # purple
    "#0891b2",  # cyan
    "#ca8a04",  # dark yellow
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
    verdict = str(latest_run.get("overall_verdict") or "").upper()
    v_part = f"Latest: {verdict}" if verdict else ""
    has_no_evict = any(not p.get("allow_eviction", True) for p in profiles.values())
    has_evict = any(p.get("allow_eviction", True) for p in profiles.values())
    if max(amps) >= 150:
        if has_no_evict and has_evict:
            s_part = "200M-key scale (eviction amp=200 · cold-fill no-evict amp=187)"
        else:
            s_part = f"200M-key scale (amp={'/'.join(str(a) for a in amps)})"
    elif max(amps) >= 80:
        s_part = f"100M-key scale (amp={'/'.join(str(a) for a in amps)})"
    else:
        s_part = f"amp={'/'.join(str(a) for a in amps)}"
    return "  ·  ".join(p for p in (v_part, s_part) if p)


def _legend_label(pname: str, latest_run: dict[str, Any]) -> str:
    p = (latest_run.get("profiles") or {}).get(pname) or {}
    if not p.get("allow_eviction", True):
        return f"{pname} (no-evict)"
    return pname


def _parse_iso_day(date_str: str | None) -> float | None:
    if not date_str or len(date_str) < 10:
        return None
    from datetime import date as _date

    try:
        return float(_date.fromisoformat(date_str[:10]).toordinal())
    except ValueError:
        return None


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
        points.append({
            "date": base_date,
            "sha": first.get("base_short"),
            "run_id": None,
            "profiles": {n: _extract_side(p, "base") for n, p in first.get("profiles", {}).items()},
        })
        points.append({
            "date": head_date,
            "sha": first.get("head_short"),
            "run_id": first.get("run_id"),
            "profiles": {n: _extract_side(p, "cur") for n, p in first.get("profiles", {}).items()},
        })
        return labels, points

    # Multi-day timeline: start with base anchor (explicitly marked), then each unique (head_date, head_short) point.
    labels.append(f"{base_date[5:]}\n{first['base_short']}\n(base)")
    points.append({
        "date": base_date,
        "sha": first.get("base_short"),
        "run_id": None,
        "profiles": {n: _extract_side(p, "base") for n, p in first.get("profiles", {}).items()},
    })
    for r in history:
        d = r.get("head_date") or r["date"]
        lbl = f"{d[5:]}\n{r['head_short']}"
        pt = {
            "date": d,
            "sha": r.get("head_short"),
            "run_id": r.get("run_id"),
            "profiles": {n: _extract_side(p, "cur") for n, p in r.get("profiles", {}).items()},
        }
        if labels and labels[-1] == lbl:
            points[-1] = pt
        else:
            labels.append(lbl)
            points.append(pt)
    return labels, points


def _compute_x_positions(points: list[dict[str, Any]]) -> list[float]:
    """Space points by real calendar day offset so missing days stay visible."""
    days = [_parse_iso_day(pt.get("date")) for pt in points]
    if all(d is not None for d in days) and len(points) >= 2:
        d0 = days[0]
        assert d0 is not None
        xs = [float(d) - d0 for d in days if d is not None]
        adjusted: list[float] = []
        for x in xs:
            if adjusted and x <= adjusted[-1]:
                adjusted.append(adjusted[-1] + 0.55)
            else:
                adjusted.append(x)
        if adjusted[-1] > 0:
            return adjusted
    return [float(i) for i in range(len(points))]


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
    xs: list[float],
    labels: list[str],
    fmt_thousands: bool = False,
    subtitle: str = "",
    compact_xticks: bool = False,
) -> None:
    ax.set_title(title, fontsize=11.0, fontweight="bold", pad=16 if subtitle else 10, color="#0f172a")
    if subtitle:
        ax.text(0.5, 1.025, subtitle, transform=ax.transAxes, ha="center", va="bottom", fontsize=7.8, color="#64748b")
    ax.set_ylabel(ylabel, fontsize=9.5, color="#475569")
    ax.grid(True, axis="y", linestyle="-", alpha=0.45, color="#e2e8f0", linewidth=0.9)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.tick_params(axis="y", length=0, colors="#475569", labelsize=8.8)
    ax.tick_params(axis="x", length=3, color="#cbd5e1", colors="#334155")

    tick_idxs = _select_tick_indices(len(labels), max_ticks=7)
    if compact_xticks:
        tick_labels = [
            f"{labels[i].splitlines()[0]}\n(base)" if "(base)" in labels[i] else labels[i].splitlines()[0]
            for i in tick_idxs
        ]
    else:
        tick_labels = [
            labels[i].split("\n")[0] if len(labels) > 8 else labels[i] for i in tick_idxs
        ]
    rot = 18 if len(labels) > 6 else 0
    ax.set_xticks([xs[i] for i in tick_idxs])
    ax.set_xticklabels(tick_labels, fontsize=8.2, rotation=rot)

    span_x = max(xs[-1] - xs[0], 1.0) if xs else 1.0
    if len(xs) == 2:
        ax.set_xlim(xs[0] - span_x * 0.14, xs[-1] + span_x * 0.28)
    else:
        ax.set_xlim(xs[0] - span_x * 0.08, xs[-1] + span_x * 0.20)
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


def _pad_ylim(ax: Any, vals: list[float], floor_zero: bool = True, *, zero_origin: bool = False) -> None:
    clean = [v for v in vals if v is not None and math.isfinite(v)]
    if not clean:
        return
    lo, hi = min(clean), max(clean)
    if zero_origin:
        ymax = max(hi * 1.14, 1.0)
        ax.set_ylim(0.0, ymax)
        return
    span = hi - lo if hi > lo else max(abs(hi) * 0.25, 1.0)
    ymin = max(0.0, lo - span * 0.16) if floor_zero else lo - span * 0.16
    ymax = hi + span * 0.18
    ax.set_ylim(ymin, ymax)


def _annotate_endpoints(
    ax: Any,
    xs: list[float],
    series_items: list[tuple[list[float], str, str]],
    value_fmt: str,
) -> None:
    if not xs or not series_items:
        return
    last_x = xs[-1]
    ymin, ymax = ax.get_ylim()
    yrange = max(ymax - ymin, 1e-9)
    min_gap = yrange * 0.095
    lo_bound = ymin + yrange * 0.04
    hi_bound = ymax - yrange * 0.04

    entries = []
    for idx, (ys, color, _) in enumerate(series_items):
        if ys and math.isfinite(ys[-1]):
            entries.append([float(ys[-1]), float(ys[-1]), color, idx])
    if not entries:
        return
    entries.sort(key=lambda e: (e[0], e[3]))

    # Relax overlapping labels symmetrically within [lo_bound, hi_bound] so tight
    # clusters (e.g. identical B/key values) spread evenly without crowding.
    eff_gap = min(min_gap, (hi_bound - lo_bound) / max(len(entries) - 1, 1)) if len(entries) > 1 else min_gap
    for _ in range(16):
        moved = False
        for i in range(1, len(entries)):
            gap = entries[i][1] - entries[i - 1][1]
            if gap < eff_gap:
                shift = (eff_gap - gap) * 0.5
                entries[i - 1][1] -= shift
                entries[i][1] += shift
                moved = True
        if entries[0][1] < lo_bound:
            entries[0][1] = lo_bound
            for i in range(1, len(entries)):
                if entries[i][1] < entries[i - 1][1] + eff_gap:
                    entries[i][1] = entries[i - 1][1] + eff_gap
        if entries[-1][1] > hi_bound:
            entries[-1][1] = hi_bound
            for i in range(len(entries) - 2, -1, -1):
                if entries[i][1] > entries[i + 1][1] - eff_gap:
                    entries[i][1] = entries[i + 1][1] - eff_gap
        if not moved:
            break

    span_x = max(xs[-1] - xs[0], 1.0) if len(xs) >= 2 else 1.0
    dx = span_x * 0.042
    for raw_y, label_y, color, _ in entries:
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


def _resolve_trend_annotations(
    annotations: list[dict[str, Any]] | None,
    points: list[dict[str, Any]],
    xs: list[float],
) -> list[tuple[float, str]]:
    """Map optional milestone annotations onto x positions within the plotted cohort."""
    if not annotations or not points or len(points) != len(xs):
        return []
    days = [_parse_iso_day(pt.get("date")) for pt in points]
    has_calendar = all(d is not None for d in days) and len(days) >= 2
    d0 = days[0] if has_calendar else None
    d_last = days[-1] if has_calendar else None

    resolved: list[tuple[float, str]] = []
    for raw in annotations:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()
        if not label:
            continue
        match_x: float | None = None
        ann_run_id = str(raw.get("run_id") or "").strip()
        ann_sha = str(raw.get("head_short") or raw.get("sha") or "").strip().lower()
        ann_date = str(raw.get("date") or "").strip()[:10]

        if ann_run_id:
            for idx, pt in enumerate(points):
                if pt.get("run_id") == ann_run_id:
                    match_x = xs[idx]
                    break
        if match_x is None and ann_sha:
            for idx, pt in enumerate(points):
                pt_sha = str(pt.get("sha") or "").lower()
                if pt_sha and (pt_sha.startswith(ann_sha) or ann_sha.startswith(pt_sha)):
                    match_x = xs[idx]
                    break
        if match_x is None and ann_date:
            for idx, pt in enumerate(points):
                if str(pt.get("date") or "")[:10] == ann_date:
                    match_x = xs[idx]
                    break
            if match_x is None and has_calendar and d0 is not None and d_last is not None:
                ann_day = _parse_iso_day(ann_date)
                if ann_day is not None and d0 <= ann_day <= d_last:
                    # Interpolate between surrounding calendar points.
                    for idx in range(len(days) - 1):
                        lo_d, hi_d = days[idx], days[idx + 1]
                        assert lo_d is not None and hi_d is not None
                        if lo_d <= ann_day <= hi_d:
                            if hi_d > lo_d:
                                frac = (ann_day - lo_d) / (hi_d - lo_d)
                                match_x = xs[idx] + frac * (xs[idx + 1] - xs[idx])
                            else:
                                match_x = xs[idx]
                            break
        if match_x is not None:
            resolved.append((match_x, label))

    resolved.sort(key=lambda item: item[0])
    return resolved


def _draw_trend_annotations(
    axes: list[Any],
    xs: list[float],
    resolved: list[tuple[float, str]],
) -> None:
    if not resolved or not axes or not xs:
        return
    x_min, x_max = min(xs), max(xs)
    x_mid = (x_min + x_max) * 0.5
    span = max(x_max - x_min, 1.0)
    for ax_idx, ax in enumerate(axes):
        for ann_idx, (x_pos, label) in enumerate(resolved):
            ax.axvline(
                x_pos,
                color="#475569",
                linestyle="--",
                linewidth=1.1,
                alpha=0.72,
                zorder=1,
            )
            if ax_idx == 0:
                align_right = x_pos > x_mid
                dx = -span * 0.02 if align_right else span * 0.02
                y_frac = 0.96 - (ann_idx % 2) * 0.11
                ax.text(
                    x_pos + dx,
                    y_frac,
                    label,
                    transform=ax.get_xaxis_transform(),
                    ha="right" if align_right else "left",
                    va="top",
                    fontsize=7.6,
                    fontweight="bold",
                    color="#334155",
                    bbox=dict(
                        boxstyle="round,pad=0.22",
                        facecolor="#f8fafc",
                        edgecolor="#cbd5e1",
                        alpha=0.92,
                        linewidth=0.8,
                    ),
                    zorder=5,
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


def generate_trend_charts(
    history_path: Path,
    out_dir: Path,
    annotations: list[dict[str, Any]] | None = None,
) -> dict[str, Path]:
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

    xs = _compute_x_positions(points)
    resolved_annotations = _resolve_trend_annotations(annotations, points, xs)
    ms = 6 if len(xs) <= 10 else 4
    latest_run = history[-1]
    year_tag = str(latest_run.get("head_date") or latest_run.get("date") or "")[:4]
    date_note = f"  ·  {year_tag}" if year_tag.isdigit() else ""

    def _series(pname: str, key: str) -> list[float]:
        return [
            _as_float(pt["profiles"].get(pname, {}).get(key))
            for pt in points
        ]

    # 1. Throughput chart (Ops/s & Keys/s)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.7), dpi=160)
    ops_series, keys_series = [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        ops = _series(pname, "ops_per_sec")
        keys = _series(pname, "keys_per_sec")
        lbl = _legend_label(pname, latest_run)
        (ln,) = ax1.plot(xs, ops, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
        ax2.plot(xs, keys, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
        handles.append(ln)
        leg_labels.append(lbl)
        ops_series.append((ops, c, pname))
        keys_series.append((keys, c, pname))

    _style_axis(ax1, "Batch RPC Throughput (Ops/s)", "Ops / sec", xs, labels, fmt_thousands=True, subtitle="Date-spaced · first point is base anchor")
    _style_axis(ax2, "Key Throughput (Keys/s)", "Keys / sec", xs, labels, fmt_thousands=True, subtitle="~1.7–110 keys/op varies by trace")
    _pad_ylim(ax1, [v for ys, _, _ in ops_series for v in ys], zero_origin=True)
    _pad_ylim(ax2, [v for ys, _, _ in keys_series for v in ys], zero_origin=True)
    _annotate_endpoints(ax1, xs, ops_series, _fmt_compact_value)
    _annotate_endpoints(ax2, xs, keys_series, _fmt_compact_value)
    _draw_trend_annotations([ax1, ax2], xs, resolved_annotations)
    _add_chart_header(fig, "Mooncake Master — Throughput Snapshot", f"Higher is better within each trace{sub_suffix}{date_note}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.068, right=0.955, top=0.77, bottom=0.24, wspace=0.24)
    tp_path = out_dir / "trend_throughput.png"
    fig.savefig(tp_path)
    plt.close(fig)

    # 2. Latency chart — 3 clean panels: Put p99, Put p50, Get p99
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.0, 4.7), dpi=160)
    p99_s, p50_s, get99_s = [], [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        put_p99 = _series(pname, "put_p99_ms")
        put_p50 = _series(pname, "put_p50_ms")
        get_p99 = _series(pname, "get_p99_ms")
        lbl = _legend_label(pname, latest_run)
        (ln,) = ax1.plot(xs, put_p99, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
        ax2.plot(xs, put_p50, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
        ax3.plot(xs, get_p99, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
        handles.append(ln)
        leg_labels.append(lbl)
        p99_s.append((put_p99, c, pname))
        p50_s.append((put_p50, c, pname))
        get99_s.append((get_p99, c, pname))

    _style_axis(ax1, "Put Tail Latency (p99)", "Latency (ms)", xs, labels, subtitle="Unpaced Max · lower is better", compact_xticks=True)
    _style_axis(ax2, "Put Median Latency (p50)", "Latency (ms)", xs, labels, subtitle="Unpaced Max · lower is better", compact_xticks=True)
    _style_axis(ax3, "Get Tail Latency (p99)", "Latency (ms)", xs, labels, subtitle="Unpaced Max · lower is better", compact_xticks=True)
    _pad_ylim(ax1, [v for ys, _, _ in p99_s for v in ys], zero_origin=True)
    _pad_ylim(ax2, [v for ys, _, _ in p50_s for v in ys], zero_origin=True)
    _pad_ylim(ax3, [v for ys, _, _ in get99_s for v in ys], zero_origin=True)
    _annotate_endpoints(ax1, xs, p99_s, "{:.2f}")
    _annotate_endpoints(ax2, xs, p50_s, "{:.2f}")
    _annotate_endpoints(ax3, xs, get99_s, "{:.2f}")
    _draw_trend_annotations([ax1, ax2, ax3], xs, resolved_annotations)
    _add_chart_header(fig, "Mooncake Master — Latency Snapshot", f"Lower is better within each trace{sub_suffix}{date_note}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.055, right=0.955, top=0.77, bottom=0.24, wspace=0.27)
    lat_path = out_dir / "trend_latency.png"
    fig.savefig(lat_path)
    plt.close(fig)

    # 3. Memory & Eviction Health chart (Sync B/key, Peak RSS, Max Eviction Pass)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.0, 4.7), dpi=160)
    bpk_s, rss_s, ev_s = [], [], []
    handles, leg_labels = [], []
    for idx, pname in enumerate(profile_names):
        c = PALETTE[idx % len(PALETTE)]
        mk = MARKERS[idx % len(MARKERS)]
        bpk = _series(pname, "bytes_per_key")
        rss = _series(pname, "peak_rss_gib")
        ev = _series(pname, "evict_pass_max_ms")
        lbl = _legend_label(pname, latest_run)
        if any(math.isfinite(v) and v > 0 for v in bpk):
            (ln,) = ax1.plot(xs, bpk, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
            handles.append(ln)
            leg_labels.append(lbl)
            bpk_s.append((bpk, c, pname))
        if any(math.isfinite(v) and v > 0 for v in rss):
            ax2.plot(xs, rss, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
            rss_s.append((rss, c, pname))
        if any(math.isfinite(v) and v > 0 for v in ev):
            ax3.plot(xs, ev, marker=mk, markersize=ms, linewidth=2.0, color=c, label=lbl)
            ev_s.append((ev, c, pname))

    _style_axis(ax1, "Memory Overhead / Key", "Bytes / key", xs, labels, subtitle="Zoomed y-axis (does not start at 0)", compact_xticks=True)
    _style_axis(ax2, "Peak Master RSS", "RSS (GiB)", xs, labels, subtitle="Zero baseline · lower is better", compact_xticks=True)
    _style_axis(ax3, "Max Eviction Pass Latency", "Duration (ms)", xs, labels, fmt_thousands=True, subtitle="Single observed pass · zero baseline", compact_xticks=True)
    _pad_ylim(ax1, [v for ys, _, _ in bpk_s for v in ys], floor_zero=True)
    _pad_ylim(ax2, [v for ys, _, _ in rss_s for v in ys], zero_origin=True)
    if ev_s:
        _pad_ylim(ax3, [v for ys, _, _ in ev_s for v in ys], zero_origin=True)
        _annotate_endpoints(ax3, xs, ev_s, lambda v: f"{v:,.0f}")
    else:
        ax3.text(0.5, 0.5, "N/A (no eviction)", ha="center", va="center", transform=ax3.transAxes, color="#6b7280")
    _annotate_endpoints(ax1, xs, bpk_s, "{:,.0f}")
    _annotate_endpoints(ax2, xs, rss_s, "{:.2f}")
    _draw_trend_annotations([ax1, ax2, ax3], xs, resolved_annotations)
    _add_chart_header(fig, "Mooncake Master — Memory & Eviction Health", f"Lower is better within each trace{sub_suffix}{date_note}")
    _add_shared_legend(fig, handles, leg_labels)
    fig.subplots_adjust(left=0.055, right=0.955, top=0.77, bottom=0.24, wspace=0.27)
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

    # ── Chart 1: Faceted Throughput-Latency Curves (only scales with >=2 ok load points) ──
    curve_scales = [
        s
        for s in scales
        if sum(1 for ld in loads if (cell_map.get((s, ld)) or {}).get("status") == "ok") >= 2
    ]
    if not curve_scales:
        curve_scales = list(scales)
    curve_cells = [
        c for c in valid_cells if str(c.get("scale_label")) in set(curve_scales)
    ]
    n_scales = len(curve_scales)
    fig, axes = plt.subplots(
        2,
        n_scales,
        figsize=(max(9.6, 5.2 * n_scales), 6.8),
        dpi=160,
        squeeze=False,
    )

    all_ops = [
        v
        for c in curve_cells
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
            for c in curve_cells
            for v in (_as_float(c.get(bk)), _as_float(c.get(ck)))
            if math.isfinite(v) and v >= 0
        ]
        ymax = (max(row_vals) * 1.22) if row_vals else 10.0

        for col_idx, slabel in enumerate(curve_scales):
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
                        fmt = f"{fmt} ms"
                    by_match = base_pts[idx_pt][1] if idx_pt < len(base_pts) else cy
                    place_below = cy < by_match and (cy - y_off) > ymax * 0.06
                    ax.annotate(
                        fmt,
                        xy=(cx, cy),
                        xytext=(cx, cy - y_off if place_below else cy + y_off),
                        fontsize=8.6,
                        fontweight="bold",
                        color="#1d4ed8",
                        ha="center",
                        va="top" if place_below else "bottom",
                    )
                if len(cur_pts) == 1:
                    ax.text(
                        0.05,
                        0.92,
                        "Unpaced Max only\n(not paced by design)",
                        transform=ax.transAxes,
                        ha="left",
                        va="top",
                        fontsize=8.0,
                        color="#64748b",
                    )

            title = f"{slabel} Keys — {row_title}"
            ax.set_title(title, fontsize=10.8, fontweight="bold", pad=8, color="#0f172a")
            if col_idx == 0:
                ax.set_ylabel(ylabel, fontsize=9.4, color="#475569")
            if row_idx == 1:
                ax.set_xlabel("Attempted Throughput (k Ops/s)", fontsize=9.2, color="#475569")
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
    from matplotlib.patches import Rectangle

    fig, (ax_put, ax_get) = plt.subplots(1, 2, figsize=(11.8, 4.9), dpi=160)
    # Colorblind-safe blue (faster) -> neutral white -> red/vermilion (slower)
    cmap = plt.get_cmap("coolwarm").with_extremes(bad="#e5e7eb")
    runs_per_cell = latency_2d.get("runs_per_cell", 3)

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
                if not c or c.get("status") != "ok":
                    continue
                lbl = heat_label(c, delta_k)
                if lbl in ("incomparable", "off target", "no samples", "uncertain", "no CI"):
                    continue
                d = _as_float(c.get(delta_k))
                if math.isfinite(d):
                    mat[r_i, c_i] = d

        im = ax.imshow(mat, cmap=cmap, vmin=-25.0, vmax=25.0, aspect="auto")
        im_ref = im
        ax.set_title(title, fontsize=10.8, fontweight="bold", pad=10, color="#0f172a")
        ax.set_xticks(range(len(loads)))
        ax.set_xticklabels(
            [f"{lbl}\n(unpaced)" if lbl.lower() == "max" else f"{lbl} Ops/s" for lbl in loads],
            fontsize=8.8,
        )
        ax.set_yticks(range(len(scales)))
        ax.set_yticklabels([f"{s} Keys" for s in scales], fontsize=9.4, fontweight="bold")
        ax.set_xlabel("Target Offered Load", fontsize=9.2, color="#475569", labelpad=8)
        if ax is ax_put:
            ax.set_ylabel("Key Scale", fontsize=9.2, color="#475569")

        ax.set_xticks(np.arange(-0.5, len(loads), 1), minor=True)
        ax.set_yticks(np.arange(-0.5, len(scales), 1), minor=True)
        ax.grid(which="minor", color="#ffffff", linestyle="-", linewidth=2.2)
        ax.tick_params(which="minor", bottom=False, left=False)

        for r_i, slabel in enumerate(scales):
            for c_i, llabel in enumerate(loads):
                c = cell_map.get((slabel, llabel))
                if not c or c.get("status") != "ok":
                    is_skip = bool(c and c.get("status") == "skipped")
                    if is_skip:
                        ax.add_patch(Rectangle((c_i - 0.5, r_i - 0.5), 1, 1, facecolor="#f8fafc", edgecolor="#ffffff", linewidth=2.0, zorder=2))
                        ax.text(c_i, r_i, "not run", ha="center", va="center", fontsize=8.5, color="#94a3b8", zorder=3)
                    else:
                        ax.text(c_i, r_i, "N/A", ha="center", va="center", fontsize=9.5, color="#6b7280")
                    continue
                cur_ms = _as_float(c.get(val_k))
                delta = _as_float(c.get(delta_k))
                cur_ops = _as_float(c.get("cur_ops_per_sec"))
                if not math.isfinite(cur_ms):
                    ax.text(c_i, r_i, "N/A", ha="center", va="center", fontsize=9.5, color="#6b7280")
                    continue
                d_disp = 0.0 if (not math.isfinite(delta) or abs(delta) < 0.05) else delta
                d_str = f"{d_disp:+.1f}%" if math.isfinite(delta) else "N/A"
                label = heat_label(c, delta_k)
                if label in ("uncertain", "no CI"):
                    ax.add_patch(
                        Rectangle(
                            (c_i - 0.5, r_i - 0.5), 1, 1,
                            facecolor="#f1f5f9", edgecolor="#ffffff", linewidth=2.0, zorder=1.5,
                        )
                    )
                    ax.add_patch(
                        Rectangle(
                            (c_i - 0.5, r_i - 0.5), 1, 1,
                            facecolor="none", edgecolor="#94a3b8", hatch="///", linewidth=0.0, alpha=0.35, zorder=2,
                        )
                    )
                tinted_dark = (
                    label == ""
                    and math.isfinite(delta)
                    and abs(min(max(delta, -25.0), 25.0)) >= 16.0
                )
                fg = "#ffffff" if tinted_dark else "#0f172a"
                sub_fg = "#f1f5f9" if tinted_dark else "#334155"
                op_name = delta_k.split("_")[0]
                ci_bounds = c.get("paired_p99", {}).get(op_name, {}).get("ci95_pct")
                if ci_bounds and len(ci_bounds) == 2:
                    lo, hi = ci_bounds
                    ci_txt = f"[{lo:+.0f},{hi:+.0f}]%" if max(abs(lo), abs(hi)) >= 10 else f"[{lo:+.1f},{hi:+.1f}]%"
                    foot_str = ci_txt
                else:
                    foot_str = f"{cur_ops / 1000.0:.0f}k/s" if math.isfinite(cur_ops) else ""
                if label in ("incomparable", "off target", "no samples"):
                    ax.text(c_i, r_i - 0.18, f"{cur_ms:.2f} ms", ha="center", va="center", fontsize=9.8, fontweight="bold", color=fg, zorder=3)
                    ax.text(c_i, r_i + 0.08, f"({label})", ha="center", va="center", fontsize=8.0, color=sub_fg, zorder=3)
                    if foot_str:
                        ax.text(c_i, r_i + 0.30, foot_str, ha="center", va="center", fontsize=7.6, color=sub_fg, zorder=3)
                else:
                    mid = f"{d_str}~" if label == "uncertain" else d_str
                    ax.text(c_i, r_i - 0.21, f"{cur_ms:.2f} ms", ha="center", va="center", fontsize=10.2, fontweight="bold", color=fg, zorder=3)
                    ax.text(c_i, r_i + 0.05, mid, ha="center", va="center", fontsize=9.2, fontweight="bold", color=fg, zorder=3)
                    if foot_str:
                        ax.text(c_i, r_i + 0.31, foot_str, ha="center", va="center", fontsize=7.6, color=sub_fg, zorder=3)

    _add_chart_header(
        fig,
        f"Mooncake Master — 2D Latency Matrix ({profile}, n={runs_per_cell} pairs)",
        f"{base_short} → {head_short}  ·  Gray/hatched (~): 95% CI spans 0 (not sig.)  ·  Bottom: Paired-mean 95% CI  ·  \"not run\": skipped by design",
    )
    fig.subplots_adjust(left=0.105, right=0.885, top=0.78, bottom=0.16, wspace=0.22)
    if im_ref is not None:
        cbar_ax = fig.add_axes([0.905, 0.16, 0.018, 0.62])
        cbar = fig.colorbar(im_ref, cax=cbar_ax)
        cbar.set_label("Median P99 Δ% (blue = faster, red = slower)", fontsize=8.8, color="#334155")
    heatmap_path = out_dir / "latency_2d_heatmap.png"
    fig.savefig(heatmap_path)
    plt.close(fig)

    return {
        "latency_2d_curves": curves_path,
        "latency_2d_heatmap": heatmap_path,
    }
