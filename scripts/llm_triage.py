#!/usr/bin/env python3
"""Evidence-bound English root-cause triage & hotspot interpretation.

Supports optional OpenAI-compatible LLM endpoint configured via
~/.config/mooncake-bench/llm.env, with automatic graceful fallback to a
deterministic, zero-hallucination engineering triage generator.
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


def _fmt_pct(val: float) -> str:
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def deterministic_triage(payload: dict[str, Any]) -> str:
    """Produce a concise, strictly evidence-grounded English analysis directly
    from measured A/B gate results, telemetry, profiling breakdown, and commits.
    """
    verdict = payload["overall_verdict"].upper()
    base_short = payload["base_short"]
    head_short = payload["head_short"]
    total_commits = payload["total_commits"]
    store_commits = payload["store_commits"]
    profiles = payload["profiles"]
    prof = payload.get("profiling") or {}
    bisect_res = payload.get("bisect")

    lines: list[str] = []

    # 1. Executive Summary
    lines.append("### Executive Summary")
    if base_short == head_short:
        lines.append(
            f"- **Verdict**: **{verdict}** (`{base_short}` stability check — no new commits landed on `main` since the previous run)."
        )
    else:
        lines.append(
            f"- **Verdict**: **{verdict}** comparing `{base_short}` → `{head_short}` "
            f"({total_commits} commit(s) total; **{len(store_commits)}** touching `mooncake-store/` or `mooncake-common/`)."
        )

    # Summarize per-profile biggest moves
    regressed = [n for n, p in profiles.items() if p["verdict"] == "regression"]
    inconclusive = [n for n, p in profiles.items() if p["verdict"] == "inconclusive"]
    if regressed:
        details = []
        for n in regressed:
            p = profiles[n]
            details.append(
                f"`{n}` (Ops/s {_fmt_pct(p['ops_delta_pct'])}, Put p99 {_fmt_pct(p['put_p99_delta_pct'])}, "
                f"Get p99 {_fmt_pct(p['get_p99_delta_pct'])})"
            )
        lines.append(f"- **Confirmed Regression(s)**: {', '.join(details)}.")
        if bisect_res and bisect_res.get("culprit_sha"):
            lines.append(
                f"- **Automated Bisect Culprit**: `{bisect_res['culprit_short']}` — "
                f"{bisect_res.get('culprit_subject', '')}."
            )
    elif inconclusive:
        lines.append(
            f"- **Noise Gate Note**: `{', '.join(inconclusive)}` returned `INCONCLUSIVE` "
            f"(host run-to-run spread exceeded the noise ceiling; no regression confirmed)."
        )
    else:
        # Highlight fastest/slowest delta across passing profiles
        deltas = [
            f"`{n}` Ops/s {_fmt_pct(p['ops_delta_pct'])}, Put p99 {_fmt_pct(p['put_p99_delta_pct'])}"
            for n, p in profiles.items()
        ]
        if not store_commits:
            lines.append(
                "- **Store Hot-Path Impact**: No commits modified `mooncake-store/` or `mooncake-common/`; "
                f"all profiles stayed within expected noise bounds ({'; '.join(deltas)})."
            )
        else:
            lines.append(
                "- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate "
                f"({'; '.join(deltas)})."
            )

    # 2. Current CPU Hotspot & Memory/Eviction Breakdown
    subsystems = [
        s for s in (prof.get("subsystems") or []) if s.get("subsystem") != "Other / System"
    ]
    if subsystems and prof.get("cur_samples", 0) > 0:
        top3 = subsystems[:3]
        top3_sum = sum(s["cur_pct"] for s in top3)
        top3_desc = ", ".join(
            f"**{s['subsystem']}** ({s['cur_pct']:.1f}%, {_fmt_pct(s['delta_pct'])})"
            for s in top3
        )
        lines.append(
            f"- **Top CPU Bottlenecks** (`{payload.get('perf_profile', 'fast25-toolagent')}`, "
            f"{prof['cur_samples']} samples @ 99Hz): Top 3 named subsystems account for **{top3_sum:.1f}%** of on-CPU time — "
            f"{top3_desc}."
        )

    # Memory & eviction quick diagnosis
    evict_notes = []
    for n, p in profiles.items():
        if p.get("cur_bytes_per_key", 0) > 0:
            ev_part = (
                f", max evict pass `{p['cur_evict_pass_max_ms']:.1f} ms`, "
                f"scan ratio `{p['cur_scan_ratio_avg']:.2f}x`/`{p['cur_scan_ratio_max']:.2f}x`"
                if p.get("cur_evict_passes", 0) > 0
                else ""
            )
            evict_notes.append(
                f"`{n}`: `{p['cur_bytes_per_key']:.1f} B/key` "
                f"({_fmt_pct(p['bpk_delta_pct'])}), peak RSS `{p['cur_peak_rss_gib']:.3f} GiB`, "
                f"alloc_fail `{p['cur_alloc_fail']}`{ev_part}"
            )
    if evict_notes:
        lines.append("")
        lines.append("### Memory & Eviction Observations")
        for note in evict_notes:
            lines.append(f"- {note}")

    # 3. Commit-to-Delta Attribution
    if store_commits:
        lines.append("")
        lines.append("### Store / Common Commits in Range")
        for c in store_commits[:15]:
            lines.append(f"- `{c['short_sha']}` {c['subject']} (*{c['author']}*)")
        if len(store_commits) > 15:
            lines.append(f"- ... and {len(store_commits) - 15} more commit(s).")

    # 4. Profiling Delta Highlights (if any significant shift > 1.5%)
    inc_deltas = [d for d in (prof.get("top_increases") or []) if d["delta_pct"] >= 1.5]
    if inc_deltas:
        lines.append("")
        lines.append("### Notable CPU Self% Shifts (Current vs Base)")
        for d in inc_deltas[:5]:
            lines.append(
                f"- `{d['function']}`: `{d['base_pct']:.2f}%` → `{d['cur_pct']:.2f}%` (`+{d['delta_pct']:.2f}%`)"
            )

    return "\n".join(lines)


def generate_triage(payload: dict[str, Any], llm_env_file: Path | None = None) -> tuple[str, str]:
    """Return (markdown_text, source_label). Falls back to deterministic_triage
    if no LLM credentials are configured or the API call fails.
    """
    env = _load_env_file(llm_env_file) if llm_env_file else {}
    api_key = env.get("LLM_API_KEY") or os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    base_url = (
        env.get("LLM_BASE_URL")
        or os.environ.get("LLM_BASE_URL")
        or "https://api.openai.com/v1"
    ).rstrip("/")
    model = env.get("LLM_MODEL") or os.environ.get("LLM_MODEL") or "gpt-4o-mini"

    if not api_key:
        return deterministic_triage(payload), "deterministic"

    prompt = (
        "You are a senior distributed-systems performance engineer writing a concise, "
        "evidence-backed English benchmark triage comment for the upstream kvcache-ai/Mooncake "
        "GitHub repository.\n\n"
        "Strict rules:\n"
        "1. Cite ONLY numbers, symbols, and commits present in the JSON payload below. Never invent metrics or blame unrelated commits.\n"
        "2. If verdict is PASS, write a tight 3-bullet Executive Summary (verdict & commit impact, current top CPU bottlenecks, memory/eviction health). Do NOT write a generic 5-item optimization wishlist every day.\n"
        "3. If verdict is REGRESSION, correlate the regressed metric(s) with the top CPU Self% increases, git diff excerpt, and bisect result (if present), and state concrete next debugging steps.\n"
        "4. Keep total length under 280 words, crisp GitHub-flavored Markdown.\n\n"
        f"DATA:\n```json\n{json.dumps(payload, indent=2)[:18000]}\n```"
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
