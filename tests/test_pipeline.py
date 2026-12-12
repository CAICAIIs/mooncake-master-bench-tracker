#!/usr/bin/env python3
"""Unit tests for the Mooncake Master Benchmark Tracker pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.llm_triage import deterministic_triage
from scripts.perf_profiler import (
    analyze_folded_pair,
    classify_symbol,
    parse_eviction_log,
    render_diff_flamegraph_svg,
)
from scripts.plot_trends import generate_trend_charts
from scripts.render_report import (
    render_archive_report,
    render_daily_comment,
    render_regression_alert,
    render_tracking_issue_body,
)


class TestPipeline(unittest.TestCase):
    def test_classify_symbol(self) -> None:
        self.assertEqual(classify_symbol("[libjemalloc.so.2]"), "Memory Allocator & MemOps")
        self.assertEqual(classify_symbol("pthread_rwlock_rdlock"), "Locking & Synchronization")
        self.assertEqual(classify_symbol("std::_Hash_bytes"), "Route / Hash / Table")
        self.assertEqual(classify_symbol("mooncake::MasterService::PutStart"), "Write Path (PutStart/PutEnd)")
        self.assertEqual(classify_symbol("mooncake::MasterService::BatchExistKey"), "Read & Exist Path (Exist/Get/Lease)")
        self.assertEqual(classify_symbol("mooncake::MasterService::AllocateReplicas"), "Allocator & Placement")

    def test_parse_eviction_log(self) -> None:
        sample = "\n".join(
            [
                "I1212 01:02:03.100000 1234 evictor.cpp:366] [EVICT-WORKERS] filed=100000",
                "I1212 01:02:03.250000 1234 report_observers.cpp:50] [EVICT-RESULT] evicted_count=5000, eviction_base=100000, actual_evict_ratio=0.05, visited=7500, moved=1500, busy=0, lease_active=200, scanned_slots=8000, scan_waves=1, workers=4",
                "I1212 01:02:05.000000 1234 evictor.cpp:366] [EVICT-WORKERS] filed=100000",
                "I1212 01:02:05.200000 1234 report_observers.cpp:50] [EVICT-RESULT] evicted_count=4000, eviction_base=100000, actual_evict_ratio=0.04, visited=8000, moved=2000, busy=0, lease_active=100, scanned_slots=8200, scan_waves=1, workers=4",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "master.log"
            p.write_text(sample, encoding="utf-8")
            res = parse_eviction_log(p)
            self.assertEqual(res["evict_passes"], 2)
            self.assertAlmostEqual(res["evict_pass_avg_ms"], 175.0, places=1)
            self.assertAlmostEqual(res["evict_pass_max_ms"], 200.0, places=1)
            self.assertAlmostEqual(res["scan_ratio_avg"], 1.75, places=2)
            self.assertAlmostEqual(res["scan_ratio_max"], 2.0, places=2)
            self.assertAlmostEqual(res["moved_pct_avg"], 22.5, places=1)

    def test_profiling_and_diff_flamegraph(self) -> None:
        base = Counter(
            {
                "main;mooncake::MasterService::PutStart;[libjemalloc.so.2]": 30,
                "main;mooncake::MasterService::BatchExistKey;std::_Hash_bytes": 50,
                "main;mooncake::MasterService::BatchExistKey;pthread_rwlock_rdlock": 20,
            }
        )
        cur = Counter(
            {
                "main;mooncake::MasterService::PutStart;[libjemalloc.so.2]": 45,
                "main;mooncake::MasterService::BatchExistKey;std::_Hash_bytes": 35,
                "main;mooncake::MasterService::BatchExistKey;pthread_rwlock_rdlock": 20,
            }
        )
        analysis = analyze_folded_pair(base, cur)
        self.assertEqual(analysis["cur_samples"], 100)
        self.assertEqual(analysis["subsystems"][0]["subsystem"], "Memory Allocator & MemOps")
        self.assertAlmostEqual(analysis["subsystems"][0]["delta_pct"], 15.0, places=1)
        with tempfile.TemporaryDirectory() as td:
            svg = Path(td) / "diff.svg"
            render_diff_flamegraph_svg(base, cur, "Test Diff", svg)
            text = svg.read_text(encoding="utf-8")
            self.assertIn("<svg", text)
            self.assertIn("libjemalloc.so.2", text)

    def test_charts_triage_and_rendering(self) -> None:
        run_rec = {
            "run_id": "daily-20261212-010000-aaaa1111_vs_bbbb2222",
            "date": "2026-12-12",
            "month": "2026-12",
            "timestamp": "2026-12-12T01:15:00",
            "schedule_mode": "daily",
            "upstream_repo": "kvcache-ai/Mooncake",
            "tracker_repo": "CAICAIIs/mooncake-master-bench-tracker",
            "base_sha": "aaaa111100000000",
            "base_short": "aaaa1111",
            "head_sha": "bbbb222200000000",
            "head_short": "bbbb2222",
            "overall_verdict": "pass",
            "elapsed_seconds": 612.4,
            "total_commits": 3,
            "store_commits": [
                {
                    "sha": "bbbb222200000000",
                    "short_sha": "bbbb2222",
                    "committed_at": "2026-12-11T18:00:00Z",
                    "author": "dev",
                    "subject": "[Store] Optimize batch lookup (#6099)",
                }
            ],
            "all_commits": [
                {
                    "sha": "bbbb222200000000",
                    "short_sha": "bbbb2222",
                    "committed_at": "2026-12-11T18:00:00Z",
                    "author": "dev",
                    "subject": "[Store] Optimize batch lookup (#6099)",
                }
            ],
            "build_summary": "RelWithDebInfo, jemalloc=ON",
            "host_summary": "Linux x86_64 (180 vCPU)",
            "perf_profile": "fast25-toolagent",
            "report_rel_path": "reports/2026-12-12/REPORT.md",
            "profiles": {
                "fast25-toolagent": {
                    "name": "fast25-toolagent",
                    "amplify": 2,
                    "allow_eviction": True,
                    "verdict": "pass",
                    "base_ops_per_sec": 1750.0,
                    "cur_ops_per_sec": 1810.0,
                    "ops_delta_pct": 3.43,
                    "base_keys_per_sec": 26800.0,
                    "cur_keys_per_sec": 27700.0,
                    "keys_delta_pct": 3.36,
                    "base_put_p50_ms": 0.56,
                    "cur_put_p50_ms": 0.55,
                    "put_p50_delta_pct": -1.79,
                    "base_put_p99_ms": 8.95,
                    "cur_put_p99_ms": 8.80,
                    "put_p99_delta_pct": -1.68,
                    "base_get_p50_ms": 0.34,
                    "cur_get_p50_ms": 0.35,
                    "get_p50_delta_pct": 2.94,
                    "base_get_p99_ms": 1.97,
                    "cur_get_p99_ms": 1.98,
                    "get_p99_delta_pct": 0.51,
                    "base_exist_p50_ms": 0.22,
                    "cur_exist_p50_ms": 0.21,
                    "exist_p50_delta_pct": -4.55,
                    "base_exist_p99_ms": 1.34,
                    "cur_exist_p99_ms": 1.37,
                    "exist_p99_delta_pct": 2.24,
                    "read_evicted_delta_pp": 0.01,
                    "base_peak_rss_gib": 0.712,
                    "cur_peak_rss_gib": 0.711,
                    "base_bytes_per_key": 1218.7,
                    "cur_bytes_per_key": 1213.8,
                    "bpk_delta_pct": -0.4,
                    "base_peak_util_pct": 89.6,
                    "cur_peak_util_pct": 89.9,
                    "base_evict_passes": 12,
                    "cur_evict_passes": 12,
                    "base_evict_pass_max_ms": 218.0,
                    "cur_evict_pass_max_ms": 185.0,
                    "evict_max_delta_pct": -15.14,
                    "cur_scan_ratio_avg": 1.38,
                    "cur_scan_ratio_max": 2.25,
                    "cur_moved_pct_avg": 24.9,
                    "cur_alloc_fail": 0,
                    "cur_partial_alloc": 0,
                }
            },
        }
        with tempfile.TemporaryDirectory() as td:
            hist = Path(td) / "history.jsonl"
            hist.write_text(json.dumps(run_rec) + "\n", encoding="utf-8")
            charts = generate_trend_charts(hist, Path(td) / "charts")
            self.assertEqual(set(charts.keys()), {"throughput", "latency", "memory_eviction"})
            for p in charts.values():
                self.assertTrue(p.is_file())
                self.assertGreater(p.stat().st_size, 5000)

        triage = deterministic_triage(run_rec)
        self.assertIn("PASS", triage)
        self.assertIn("bbbb2222", triage)

        links = {
            "report_url": "https://example.com/REPORT.md",
            "flamegraph_url": "https://example.com/diff.svg",
            "chart_throughput": "https://example.com/tp.png",
            "chart_latency": "https://example.com/lat.png",
            "chart_memory_eviction": "https://example.com/mem.png",
        }
        comment = render_daily_comment(run_rec, triage, None, links)
        body = render_tracking_issue_body("2026-12", run_rec, [run_rec], links)
        arch = render_archive_report(run_rec, triage, None, {"throughput": "charts/tp.png"}, links["flamegraph_url"])
        title, alert = render_regression_alert(run_rec, triage, None, links)
        self.assertIn("fast25-toolagent", comment)
        self.assertIn("Trend Charts", body)
        self.assertIn("Historical Trend Charts", arch)
        self.assertIn("Perf Regression", title)
        self.assertIn("fast25-toolagent", alert)


if __name__ == "__main__":
    unittest.main()
