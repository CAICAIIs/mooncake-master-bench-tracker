#!/usr/bin/env python3
"""Evidence-bound English root-cause triage & hotspot interpretation.

Supports optional OpenAI-compatible LLM endpoint configured via
~/.config/mooncake-bench/llm.env (skipped in dry-run), with automatic fallback
to a deterministic, zero-hallucination engineering triage generator.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests


def _load_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.is_file():
        return env
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def _fmt_pp(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}pp"


def build_compact_llm_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a bounded, schema-valid JSON payload prioritizing verdict, bisect,
    regressed metrics, store commits, diff_stat, and top profiling deltas so
    critical fields are never silently truncated away.
    """
    prof = payload.get("profiling") or {}
    compact_profiles: dict[str, Any] = {}
    for name, p in (payload.get("profiles") or {}).items():
        compact_profiles[name] = {
            "verdict": p.get("verdict"),
            "ops_delta_pct": p.get("ops_delta_pct"),
            "rps_spread_pct": p.get("rps_spread_pct"),
            "put_p99_delta_pct": p.get("put_p99_delta_pct"),
            "get_p99_delta_pct": p.get("get_p99_delta_pct"),
            "exist_p99_delta_pct": p.get("exist_p99_delta_pct"),
            "cur_bytes_per_key": p.get("cur_bytes_per_key"),
            "bpk_delta_pct": p.get("bpk_delta_pct"),
            "cur_evict_pass_max_ms": p.get("cur_evict_pass_max_ms"),
            "regressed_metrics": p.get("regressed_metrics", []),
        }
    return {
        "overall_verdict": payload.get("overall_verdict"),
        "base_short": payload.get("base_short"),
        "head_short": payload.get("head_short"),
        "total_commits": payload.get("total_commits"),
        "store_commits": (payload.get("store_commits") or [])[:15],
        "bisect": payload.get("bisect"),
        "diff_stat": str(payload.get("diff_stat") or "")[:3000],
        "profiles": compact_profiles,
        "perf_profile": payload.get("perf_profile"),
        "profiling": {
            "base_samples": prof.get("base_samples", 0),
            "cur_samples": prof.get("cur_samples", 0),
            "subsystems": (prof.get("subsystems") or [])[:8],
            "top_increases": (prof.get("top_increases") or [])[:8],
            "top_decreases": (prof.get("top_decreases") or [])[:6],
        },
    }


def deterministic_triage(payload: dict[str, Any]) -> str:
    """Produce a concise, strictly evidence-grounded English analysis directly
    from measured A/B gate results, telemetry, profiling breakdown, and commits.
    """
    verdict = str(payload["overall_verdict"]).upper()
    base_short = payload["base_short"]
    head_short = payload["head_short"]
    total_commits = payload["total_commits"]
    store_commits = payload["store_commits"]
    profiles = payload["profiles"]
    prof = payload.get("profiling") or {}
    bisect_res = payload.get("bisect")

    lines: list[str] = ["### Executive Summary"]
    if base_short == head_short:
        lines.append(
            f"- **Verdict**: **{verdict}** (`{base_short}` stability check — no new commits landed on `main` since the previous run)."
        )
    else:
        lines.append(
            f"- **Verdict**: **{verdict}** comparing `{base_short}` → `{head_short}` "
            f"({total_commits} commit(s) total; **{len(store_commits)}** touching `mooncake-store/` or `mooncake-common/`)."
        )

    confirmed_regressed = [
        n for n, p in profiles.items() if p.get("confirmed_regression") is True
    ]
    unconfirmed_regressed = [
        n
        for n, p in profiles.items()
        if p.get("verdict") == "regression" and not p.get("confirmed_regression")
    ]
    inconclusive = [n for n, p in profiles.items() if p.get("verdict") == "inconclusive"]

    def _fmt_reg_details(names: list[str]) -> str:
        details = []
        for n in names:
            p = profiles[n]
            metrics_str = (
                f" [{', '.join(p['regressed_metrics'])}]" if p.get("regressed_metrics") else ""
            )
            details.append(
                f"`{n}`{metrics_str} (Ops/s {_fmt_pct(p['ops_delta_pct'])}, "
                f"Put p99 {_fmt_pct(p['put_p99_delta_pct'])}, Get p99 {_fmt_pct(p['get_p99_delta_pct'])})"
            )
        return ", ".join(details)

    if confirmed_regressed:
        lines.append(f"- **Confirmed Regression(s)**: {_fmt_reg_details(confirmed_regressed)}.")
        if bisect_res:
            if bisect_res.get("status") == "confirmed" and bisect_res.get("culprit_sha"):
                lines.append(
                    f"- **Automated Bisect Culprit**: `{bisect_res['culprit_short']}` — "
                    f"{bisect_res.get('culprit_subject', '')} (verified in {bisect_res.get('steps', 0)} step(s))."
                )
            elif bisect_res.get("suspect_range"):
                lines.append(
                    f"- **Automated Bisect Suspect Range** (`{bisect_res.get('status', 'unresolved')}`): "
                    f"`{bisect_res['suspect_range']}` ({bisect_res.get('reason', 'not converged')})."
                )
    if unconfirmed_regressed:
        if base_short == head_short:
            lines.append(
                f"- **Same-SHA Stability Anomaly (Unconfirmed)**: {_fmt_reg_details(unconfirmed_regressed)} "
                "(same-SHA run skips regression confirmation; treat as host/environment noise anomaly rather than a code regression)."
            )
        else:
            lines.append(
                f"- **Unconfirmed Regression Signal(s)**: {_fmt_reg_details(unconfirmed_regressed)} "
                "(single-pass signal not confirmed by a second pass)."
            )
    if inconclusive:
        lines.append(
            f"- **Noise Gate Note**: `{', '.join(inconclusive)}` returned `INCONCLUSIVE` "
            f"(host spread or confirmation mismatch; no regression confirmed)."
        )
    if not confirmed_regressed and not unconfirmed_regressed and not inconclusive:
        deltas = [
            f"`{n}` Ops/s {_fmt_pct(p['ops_delta_pct'])}, Put p99 {_fmt_pct(p['put_p99_delta_pct'])}"
            for n, p in profiles.items()
        ]
        if not store_commits:
            lines.append(
                "- **Store Hot-Path Impact**: No commits modified `mooncake-store/` or `mooncake-common/`; "
                f"all profiles passed within expected noise bounds ({'; '.join(deltas)})."
            )
        else:
            lines.append(
                "- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate "
                f"({'; '.join(deltas)})."
            )

    subsystems = [
        s for s in (prof.get("subsystems") or []) if s.get("subsystem") != "Other / System"
    ]
    if subsystems and prof.get("cur_samples", 0) > 0:
        top3 = subsystems[:3]
        top3_sum = sum(s["cur_pct"] for s in top3)
        top3_desc = ", ".join(
            f"**{s['subsystem']}** ({s['cur_pct']:.1f}%, {_fmt_pp(s['delta_pct'])})"
            for s in top3
        )
        lines.append(
            f"- **Top CPU Bottlenecks** (`{payload.get('perf_profile', 'fast25-toolagent')}`, "
            f"{prof['cur_samples']} samples @ 99Hz): Top 3 named subsystems account for **{top3_sum:.1f}%** of on-CPU time — "
            f"{top3_desc}."
        )

    evict_notes = []
    for n, p in profiles.items():
        if p.get("cur_bytes_per_key") is not None:
            ev_part = ""
            if p.get("cur_evict_passes", 0) > 0 and p.get("cur_evict_pass_max_ms") is not None:
                sr_avg = p.get("cur_scan_ratio_avg")
                sr_max = p.get("cur_scan_ratio_max")
                scan_str = (
                    f"`{sr_avg:.2f}x`/`{sr_max:.2f}x`"
                    if sr_avg is not None and sr_max is not None
                    else "`N/A`"
                )
                ev_part = f", max evict pass `{p['cur_evict_pass_max_ms']:.1f} ms`, scan ratio {scan_str}"
            rss_s = f"{p['cur_peak_rss_gib']:.3f} GiB" if p.get("cur_peak_rss_gib") is not None else "N/A"
            af_s = str(p["cur_alloc_fail"]) if p.get("cur_alloc_fail") is not None else "N/A"
            evict_notes.append(
                f"`{n}`: `{p['cur_bytes_per_key']:.1f} B/key` "
                f"({_fmt_pct(p.get('bpk_delta_pct'))}), peak RSS `{rss_s}`, "
                f"alloc_fail `{af_s}`{ev_part}"
            )
    if evict_notes:
        lines.append("")
        lines.append("### Memory & Eviction Observations")
        for note in evict_notes:
            lines.append(f"- {note}")

    if store_commits:
        lines.append("")
        lines.append("### Store / Common Commits in Range")
        for c in store_commits[:15]:
            lines.append(f"- `{c['short_sha']}` {c['subject']} (*{c['author']}*)")
        if len(store_commits) > 15:
            lines.append(f"- ... and {len(store_commits) - 15} more commit(s).")

    inc_deltas = [d for d in (prof.get("top_increases") or []) if d["delta_pct"] >= 1.5]
    if inc_deltas:
        lines.append("")
        lines.append("### Notable CPU Self Shifts (Current vs Base, in pp)")
        for d in inc_deltas[:5]:
            lines.append(
                f"- `{d['function']}`: `{d['base_pct']:.2f}%` → `{d['cur_pct']:.2f}%` (`+{d['delta_pct']:.2f}pp`)"
            )

    return "\n".join(lines)


def generate_triage(
    payload: dict[str, Any],
    llm_env_file: Path | None = None,
    dry_run: bool = False,
) -> tuple[str, str]:
    """Return (markdown_text, source_label). Skips external LLM calls on dry_run
    and falls back cleanly to deterministic_triage on any failure.
    """
    if dry_run:
        return deterministic_triage(payload), "deterministic"

    env = _load_env_file(llm_env_file) if llm_env_file else {}
    api_key = env.get("LLM_API_KEY") or os.environ.get("LLM_API_KEY")
    base_url = (
        env.get("LLM_BASE_URL")
        or os.environ.get("LLM_BASE_URL")
        or "https://api.openai.com/v1"
    ).rstrip("/")
    model = env.get("LLM_MODEL") or os.environ.get("LLM_MODEL") or "gpt-4o-mini"

    if not api_key:
        return deterministic_triage(payload), "deterministic"

    compact = build_compact_llm_payload(payload)
    prompt = (
        "You are a senior distributed-systems performance engineer writing a concise, "
        "evidence-backed English benchmark triage comment for the upstream kvcache-ai/Mooncake "
        "GitHub repository.\n\n"
        "Strict rules:\n"
        "1. Cite ONLY numbers, symbols, and commits present in the JSON payload below. Never invent metrics or blame unrelated commits.\n"
        "2. If verdict is PASS, write a tight 3-bullet Executive Summary (verdict & commit impact, current top CPU bottlenecks, memory/eviction health). Do NOT write a generic 5-item optimization wishlist every day.\n"
        "3. If verdict is REGRESSION, correlate the regressed metric(s) with CPU Self shifts (in pp), diff_stat, and bisect status (only name a culprit if bisect.status == 'confirmed').\n"
        "4. Keep total length under 280 words, crisp GitHub-flavored Markdown.\n\n"
        f"DATA:\n```json\n{json.dumps(compact, indent=2)}\n```"
    )
    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "temperature": 0.1,
                "max_tokens": 700,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=45,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
        if text:
            return text, f"llm:{model}"
    except Exception as exc:
        print(f"[triage] LLM call failed ({exc}); falling back to deterministic triage", flush=True)

    return deterministic_triage(payload), "deterministic"
