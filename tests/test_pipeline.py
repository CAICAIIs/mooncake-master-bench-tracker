#!/usr/bin/env python3
"""Comprehensive unit tests covering critical reliability, statistical,
security, pagination, and visualization invariants.
"""

from __future__ import annotations

import json
import math
import os
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from scripts.build_manager import BuildArtifact, BuildManager, sanitized_subprocess_env
from scripts.llm_triage import build_compact_llm_payload, deterministic_triage
from scripts.perf_profiler import (
    _compute_peak_util_pct,
    _compute_sync_bytes_per_key,
    _read_samples_bin,
    analyze_folded_pair,
    classify_symbol,
    parse_eviction_log,
    render_diff_flamegraph_svg,
    symbolize_sampler_dir,
)
from scripts.plot_trends import (
    _build_series_points,
    _filter_latest_scale_cohort,
    _select_tick_indices,
    generate_latency_2d_charts,
    generate_trend_charts,
)
from scripts.publish_github import (
    _iter_paginated,
    _validate_artifact_path,
    push_tracker_artifacts,
)
from scripts.render_report import (
    _latency_2d_section,
    _pp,
    render_archive_report,
    render_daily_comment,
    render_regression_alert,
    render_tracking_issue_body,
)
from scripts.run_daily import (
    _defer_termination_signals,
    _make_exec_wrapper,
    host_memory_snapshot,
    _paired_p99,
    _pgrp_alive,
    _pid_alive,
    _read_git_blob_bytes,
    _read_pid_file,
    _reap_tracked_masters,
    _terminate_process_group,
    bisect_regression,
    compute_orthogonal_speed,
    extract_regressed_metrics,
    resolve_confirmation,
    run_ab_profile,
    run_latency_2d_matrix,
    upsert_history_atomic,
    worst_verdict,
)


def _sample_run(verdict: str = "pass", date: str = "2026-12-12", base: str = "aaaa111100000000", head: str = "bbbb222200000000") -> dict:
    return {
        "run_id": f"daily-{date}-{base[:8]}_vs_{head[:8]}",
        "run_kind": "daily",
        "date": date,
        "base_date": "2026-12-11",
        "head_date": date,
        "month": date[:7],
        "timestamp": f"{date}T01:15:00+08:00",
        "schedule_mode": "daily",
        "runs_per_profile": 3,
        "upstream_repo": "kvcache-ai/Mooncake",
        "tracker_repo": "CAICAIIs/mooncake-master-bench-tracker",
        "tracker_branch": "main",
        "base_sha": base,
        "base_short": base[:8],
        "head_sha": head,
        "head_short": head[:8],
        "overall_verdict": verdict,
        "confirmed_regression": verdict == "regression",
        "elapsed_seconds": 612.4,
        "total_commits": 3,
        "store_commits": [
            {
                "sha": head,
                "short_sha": head[:8],
                "committed_at": f"{date}T00:00:00Z",
                "author": "dev",
                "subject": "[Store] Optimize batch lookup (#6099)",
            }
        ],
        "all_commits": [],
        "build_summary": "RelWithDebInfo, jemalloc=ON",
        "host_summary": "Linux x86_64 (180 vCPU)",
        "perf_profile": "fast25-toolagent",
        "report_rel_path": f"reports/{date}/REPORT.md",
        "profiles": {
            "fast25-toolagent": {
                "name": "fast25-toolagent",
                "amplify": 2,
                "allow_eviction": True,
                "verdict": verdict,
                "confirmed_regression": verdict == "regression",
                "regressed_metrics": ["put_p99"] if verdict == "regression" else [],
                "rps_spread_pct": 0.9,
                "base_ops_per_sec": 11200.0,
                "cur_ops_per_sec": 11240.0 if verdict == "pass" else 9000.0,
                "ops_delta_pct": 0.36 if verdict == "pass" else -19.64,
                "base_keys_per_sec": 172000.0,
                "cur_keys_per_sec": 172600.0,
                "keys_delta_pct": 0.35,
                "base_put_p50_ms": 0.17,
                "cur_put_p50_ms": 0.17,
                "put_p50_delta_pct": 0.0,
                "base_put_p99_ms": 2.80,
                "cur_put_p99_ms": 2.82 if verdict == "pass" else 4.20,
                "put_p99_delta_pct": 0.71 if verdict == "pass" else 50.0,
                "base_get_p50_ms": 0.14,
                "cur_get_p50_ms": 0.14,
                "get_p50_delta_pct": 0.0,
                "base_get_p99_ms": 0.71,
                "cur_get_p99_ms": 0.72,
                "get_p99_delta_pct": 1.41,
                "base_exist_p50_ms": 0.07,
                "cur_exist_p50_ms": 0.07,
                "exist_p50_delta_pct": 0.0,
                "base_exist_p99_ms": 0.34,
                "cur_exist_p99_ms": 0.34,
                "exist_p99_delta_pct": 0.0,
                "read_evicted_delta_pp": 0.01,
                "base_peak_rss_gib": 1.54,
                "cur_peak_rss_gib": 1.55,
                "base_bytes_per_key": 1318.8,
                "cur_bytes_per_key": 1323.7,
                "bpk_delta_pct": 0.37,
                "base_peak_util_pct": 89.7,
                "cur_peak_util_pct": 89.7,
                "base_evict_passes": 12,
                "cur_evict_passes": 12,
                "base_evict_pass_max_ms": 64.9,
                "cur_evict_pass_max_ms": 62.7,
                "evict_max_delta_pct": -3.39,
                "cur_scan_ratio_avg": 1.38,
                "cur_scan_ratio_max": 2.22,
                "cur_moved_pct_avg": 24.9,
                "cur_alloc_fail": 0,
                "cur_partial_alloc": 0,
            }
        },
    }


class TestPipeline(unittest.TestCase):
    def test_cron_script_syntax_and_empty_log_dir(self) -> None:
        script = Path(__file__).resolve().parent.parent / "deploy" / "run_daily_cron.sh"
        res = subprocess.run(["bash", "-n", str(script)], check=False)
        self.assertEqual(res.returncode, 0)
        # Verify the nullglob pruning snippet exits 0 on an empty log directory.
        with tempfile.TemporaryDirectory() as td:
            cmd = (
                f'set -euo pipefail; LOG_DIR="{td}"; shopt -s nullglob; '
                f'old_logs=("$LOG_DIR"/daily-*.log); shopt -u nullglob; '
                f'if (( ${{#old_logs[@]}} > 31 )); then rm -f -- "${{old_logs[@]:0:1}}"; fi; echo OK'
            )
            p = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, check=False)
            self.assertEqual(p.returncode, 0)
            self.assertEqual(p.stdout.strip(), "OK")

    def test_classify_symbol(self) -> None:
        self.assertEqual(classify_symbol("[libjemalloc.so.2]"), "Memory Allocator & MemOps")
        self.assertEqual(classify_symbol("pthread_rwlock_rdlock"), "Locking & Synchronization")
        self.assertEqual(classify_symbol("std::_Hash_bytes"), "Route / Hash / Table")
        self.assertEqual(classify_symbol("std::__detail::_Node_iterator<std::pair<std::string, mooncake::route::KeySlot>>"), "Route / Hash / Table")
        self.assertEqual(classify_symbol("mooncake::MasterService::PutStart"), "Write Path (PutStart/PutEnd)")
        self.assertEqual(classify_symbol("mooncake::MasterService::BatchExistKey"), "Read & Exist Path (Exist/Get/Lease)")
        self.assertEqual(classify_symbol("mooncake::MasterService::AllocateReplicas"), "Allocator & Placement")

    def test_parse_eviction_log_year_rollover_and_leap_day(self) -> None:
        # Year rollover 12/31 23:59:59.900 -> 01/01 00:00:00.100 (200 ms)
        sample_rollover = "\n".join(
            [
                "I1231 23:59:59.900000 1234 master_service.cpp:10539] [EVICT-TRIGGER] memory_ratio=0.90",
                "I0101 00:00:00.100000 1234 report_observers.cpp:51] [EVICT-RESULT] evicted_count=5000, eviction_base=100000, actual_evict_ratio=0.05, visited=7500, moved=1500, busy=0, lease_active=200, scanned_slots=8000, scan_waves=1, workers=4",
            ]
        )
        # Leap day 2024-02-28 23:59:59.900 -> 2024-02-29 00:00:00.100 (200 ms)
        sample_leap = "\n".join(
            [
                "I20240228 23:59:59.900000 1234 master_service.cpp:10539] [EVICT-TRIGGER] memory_ratio=0.90",
                "I0229 00:00:00.100000 1234 report_observers.cpp:51] [EVICT-RESULT] evicted_count=4000, eviction_base=100000, actual_evict_ratio=0.04, visited=8000, moved=2000, busy=0, lease_active=100, scanned_slots=8200, scan_waves=1, workers=4",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "rollover.log"
            p1.write_text(sample_rollover, encoding="utf-8")
            intervals = []
            res1 = parse_eviction_log(p1, base_year=2026, intervals=intervals)
            self.assertEqual(intervals[0][2:], (5000, 7500))
            self.assertAlmostEqual(intervals[0][1] - intervals[0][0], 0.2, places=5)
            self.assertEqual(res1["evict_passes"], 1)
            self.assertAlmostEqual(res1["evict_pass_max_ms"], 200.0, places=1)
            self.assertAlmostEqual(res1["scan_ratio_avg"], 1.5, places=2)

            p2 = Path(td) / "leap.log"
            p2.write_text(sample_leap, encoding="utf-8")
            res2 = parse_eviction_log(p2, base_year=2024)
            self.assertEqual(res2["evict_passes"], 1)
            self.assertAlmostEqual(res2["evict_pass_max_ms"], 200.0, places=1)

    def test_worst_verdict_and_confirmation_state_machine(self) -> None:
        self.assertEqual(worst_verdict(["pass", "unexpected"]), "invalid")
        self.assertEqual(worst_verdict([]), "invalid")
        self.assertEqual(worst_verdict(["pass", "inconclusive"]), "inconclusive")

        g_put = {"rps_verdict": "pass", "op_metrics": {"put": {"gated": True, "p99_verdict": "regression"}}}
        g_get = {"rps_verdict": "pass", "op_metrics": {"get": {"gated": True, "p99_verdict": "regression"}}}
        g_pass = {"rps_verdict": "pass", "op_metrics": {"put": {"gated": True, "p99_verdict": "pass"}}}
        # Advisory (gated=False) overlap must NOT confirm a regression!
        g_adv1 = {
            "rps_verdict": "regression",
            "op_metrics": {"get": {"gated": False, "p99_verdict": "regression"}},
        }
        g_adv2 = {
            "rps_verdict": "pass",
            "op_metrics": {
                "put": {"gated": True, "p99_verdict": "regression"},
                "get": {"gated": False, "p99_verdict": "regression"},
            },
        }

        self.assertEqual(extract_regressed_metrics(g_put), ["put_p99"])
        self.assertEqual(extract_regressed_metrics(g_adv1), ["ops_per_second"])
        self.assertEqual(extract_regressed_metrics(g_adv2), ["put_p99"])
        # Same metric reproduces -> confirmed regression
        self.assertEqual(resolve_confirmation("regression", g_put, "regression", g_put), ("regression", True, ["put_p99"]))
        # Different gated metrics with only advisory overlap -> inconclusive
        self.assertEqual(resolve_confirmation("regression", g_adv1, "regression", g_adv2), ("inconclusive", False, []))
        # Different metrics -> inconclusive, NOT confirmed
        self.assertEqual(resolve_confirmation("regression", g_put, "regression", g_get), ("inconclusive", False, []))
        # Conflicting regression -> pass yields inconclusive, NOT pass
        self.assertEqual(resolve_confirmation("regression", g_put, "pass", g_pass), ("inconclusive", False, []))
        # Invalid confirmation propagates invalid
        self.assertEqual(resolve_confirmation("regression", g_put, "invalid", {}), ("invalid", False, []))

    def test_bisect_never_misattributes_untested_or_invalid(self) -> None:
        dummy_art = BuildArtifact(
            sha="00000000", short_sha="00000000", fingerprint="fp",
            master_bin=Path("/bin/true"), bench_bin=Path("/bin/true"),
            runner_script=Path("/bin/true"), gate_script=Path("/bin/true"),
            profile_dir=Path("/tmp"), jemalloc_linked=True,
            build_type="RelWithDebInfo", cxx_flags="-O3", build_seconds=0.0, from_cache=True,
        )
        head_art = BuildArtifact(
            sha="ffffffff", short_sha="ffffffff", fingerprint="fp",
            master_bin=Path("/bin/true"), bench_bin=Path("/bin/true"),
            runner_script=Path("/bin/true"), gate_script=Path("/bin/true"),
            profile_dir=Path("/tmp"), jemalloc_linked=True,
            build_type="RelWithDebInfo", cxx_flags="-O3", build_seconds=0.0, from_cache=True,
        )
        builder = mock.MagicMock()
        builder.ensure_built.side_effect = lambda sha, require_bench=False: BuildArtifact(
            sha=sha, short_sha=sha[:8], fingerprint="fp",
            master_bin=Path("/bin/true"), bench_bin=None,
            runner_script=None, gate_script=None, profile_dir=None,
            jemalloc_linked=True, build_type="RelWithDebInfo", cxx_flags="-O3",
            build_seconds=0.0, from_cache=True,
        )
        builder.resolve_rev.side_effect = lambda ref: "00000000" if ref.endswith("~1") else ref

        commits_2 = [
            {"sha": "22222222", "short_sha": "22222222", "subject": "second"},
            {"sha": "11111111", "short_sha": "11111111", "subject": "first"},
        ]
        pcfg = {"name": "fast25-toolagent", "amplify": 2, "segment_bytes": 1, "eviction_high_watermark_ratio": 0.9, "allow_eviction": True}
        bcfg = {"runs": 3, "max_bisect_steps": 5}

        with tempfile.TemporaryDirectory() as td:
            # Case 1: invalid verdict must return unresolved, NEVER blame commit 2
            with mock.patch("scripts.run_daily.run_ab_profile", return_value=("invalid", {}, {}, {})):
                res = bisect_regression(builder, dummy_art, head_art, pcfg, bcfg, commits_2, ["put_p99"], Path(td), 51200)
                self.assertEqual(res["status"], "unresolved")
                self.assertNotIn("culprit_sha", res)

            # Case 2: inconclusive must return unresolved
            with mock.patch("scripts.run_daily.run_ab_profile", return_value=("inconclusive", {}, {}, {})):
                res = bisect_regression(builder, dummy_art, head_art, pcfg, bcfg, commits_2, ["put_p99"], Path(td), 51200)
                self.assertEqual(res["status"], "unresolved")

            # Case 3: 64 commits with step budget 5 cannot converge -> unresolved suspect range
            commits_64 = [{"sha": f"{i:08x}", "short_sha": f"{i:08x}", "subject": f"c{i}"} for i in range(64, 0, -1)]
            g_reg = {"rps_verdict": "pass", "op_metrics": {"put": {"gated": True, "p99_verdict": "regression"}}}
            with mock.patch("scripts.run_daily.run_ab_profile", return_value=("regression", {}, {}, g_reg)):
                res = bisect_regression(builder, dummy_art, head_art, pcfg, bcfg, commits_64, ["put_p99"], Path(td), 51200)
                self.assertEqual(res["status"], "unresolved")
                self.assertIn("suspect_range", res)

            # Case 4: single candidate must actually execute verification before confirming
            commits_1 = [{"sha": "11111111", "short_sha": "11111111", "subject": "only"}]
            with mock.patch("scripts.run_daily.run_ab_profile", return_value=("regression", {}, {}, g_reg)) as m_ab:
                res = bisect_regression(builder, dummy_art, head_art, pcfg, bcfg, commits_1, ["put_p99"], Path(td), 51200)
                self.assertEqual(res["status"], "confirmed")
                self.assertEqual(res["culprit_sha"], "11111111")
                self.assertGreaterEqual(m_ab.call_count, 1)

    def test_build_fingerprint_and_sanitized_env(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = {
                "paths": {"work_dir": td, "build_tmp_dir": td, "ccache_dir": td},
                "build": {"build_type": "RelWithDebInfo", "cxx_flags": "-O3 -g", "c_flags": "-O3 -g", "store_use_jemalloc": True},
            }
            bm1 = BuildManager(cfg)
            fp1 = bm1.build_fingerprint()
            cfg2 = json.loads(json.dumps(cfg))
            cfg2["build"]["cxx_flags"] = "-O0 -g"
            bm2 = BuildManager(cfg2)
            self.assertNotEqual(fp1, bm2.build_fingerprint())

        with mock.patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "tok",
                "LLM_API_KEY": "key",
                "MY_SECRET": "sec",
                "LD_PRELOAD": "/tmp/evil.so",
                "STACK_SAMPLER_OUT": "/tmp/out",
                "SSH_AUTH_SOCK": "/tmp/ssh.sock",
                "DATABASE_URL": "postgres://x",
                "LC_PRIVATE_TOKEN": "leak",
                "CCACHE_REMOTE_STORAGE": "http://user:pass@cache",
                "LC_ALL": "C.UTF-8",
                "CCACHE_DIR": "/tmp/ccache",
                "PATH": "/usr/bin",
            },
        ):
            env = sanitized_subprocess_env()
            for forbidden in (
                "GITHUB_TOKEN",
                "LLM_API_KEY",
                "MY_SECRET",
                "LD_PRELOAD",
                "STACK_SAMPLER_OUT",
                "SSH_AUTH_SOCK",
                "DATABASE_URL",
                "LC_PRIVATE_TOKEN",
                "CCACHE_REMOTE_STORAGE",
                "CCACHE_DIR",
            ):
                self.assertNotIn(forbidden, env)
            self.assertIn("PATH", env)
            self.assertEqual(env.get("LC_ALL"), "C.UTF-8")
            env_with_ccache = sanitized_subprocess_env(extra={"CCACHE_DIR": "/tmp/explicit-ccache"})
            self.assertEqual(env_with_ccache.get("CCACHE_DIR"), "/tmp/explicit-ccache")

        # Verify multiline Boost SHA256 extraction
        with tempfile.TemporaryDirectory() as td:
            dep = Path(td) / "Dependencies.cmake"
            dep.write_text('set(_boost_sha256\n    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")\n', encoding="utf-8")
            cfg = {
                "paths": {"work_dir": td, "build_tmp_dir": td, "ccache_dir": td},
                "build": {"build_type": "RelWithDebInfo", "cxx_flags": "-O3", "c_flags": "-O3", "store_use_jemalloc": True},
            }
            bm = BuildManager(cfg)
            self.assertEqual(
                bm._extract_cmake_pin(dep, "_boost_sha256"),
                "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            )
            # is_ancestor must return False on exit 1 and raise RuntimeError on exit 128
            with mock.patch("scripts.build_manager._run", return_value=mock.MagicMock(returncode=1, stderr="")):
                self.assertFalse(bm.is_ancestor("aaaa", "bbbb"))
            with mock.patch("scripts.build_manager._run", return_value=mock.MagicMock(returncode=128, stderr="bad object")):
                with self.assertRaises(RuntimeError):
                    bm.is_ancestor("deadbeef", "bbbb")

    def test_artifact_path_validation_and_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "reports").mkdir()
            good = root / "reports" / "ok.md"
            good.write_text("ok", encoding="utf-8")
            self.assertEqual(_validate_artifact_path(root, "reports/ok.md"), good.resolve())

            with self.assertRaises(ValueError):
                _validate_artifact_path(root, "../etc/passwd")
            with self.assertRaises(ValueError):
                _validate_artifact_path(root, "scripts/run_daily.py")

            sym = root / "reports" / "link.md"
            sym.symlink_to(good)
            with self.assertRaises(ValueError):
                _validate_artifact_path(root, "reports/link.md")

        # Pagination test across 2 pages (101 items total)
        page1 = mock.MagicMock(status_code=200, headers={"Link": '<https://api.github.com/items?page=2>; rel="next"'})
        page1.json.return_value = [{"id": i} for i in range(100)]
        page2 = mock.MagicMock(status_code=200, headers={})
        page2.json.return_value = [{"id": 100}]
        with mock.patch("scripts.publish_github.requests.request", side_effect=[page1, page2]):
            items = _iter_paginated("https://api.github.com/items", {})
            self.assertEqual(len(items), 101)

        # Exceeding max_pages with rel="next" remaining must raise RuntimeError (never truncate silently)
        infinite = mock.MagicMock(status_code=200, headers={"Link": '<https://api.github.com/items?page=99>; rel="next"'})
        infinite.json.return_value = [{"id": 1}]
        with mock.patch("scripts.publish_github.requests.request", return_value=infinite):
            with self.assertRaises(RuntimeError):
                _iter_paginated("https://api.github.com/items", {}, max_pages=2)

        # push_tracker_artifacts must refuse to publish when local HEAD != remote parent_sha
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "reports").mkdir()
            (root / "reports" / "ok.md").write_text("ok", encoding="utf-8")
            cfg = {"tracker": {"repo": "owner/repo", "branch": "main", "signoff": ""}}
            ref_resp = mock.MagicMock(status_code=200)
            ref_resp.json.return_value = {"object": {"sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}}
            git_head = mock.MagicMock(stdout="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")
            with (
                mock.patch("scripts.publish_github._api_request", return_value=ref_resp),
                mock.patch("scripts.publish_github._git", return_value=git_head),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        root, cfg, "msg", "tok", artifact_paths=["reports/ok.md"], source_root=root
                    )
                self.assertIn("does not match remote", str(ctx.exception))

        # Preflight guards in a real temp git repo: dirty non-artifact file AND truncated history
        # must both fail BEFORE any remote POST/PATCH write.
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            stage = Path(td) / "stage"
            repo.mkdir()
            stage.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
            (repo / "README.md").write_text("hello\n", encoding="utf-8")
            (repo / "history").mkdir()
            h_lines = (
                json.dumps({"date": "2026-12-10", "run_id": "r1"}) + "\n"
                + json.dumps({"date": "2026-12-11", "run_id": "r2"}) + "\n"
            )
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
            head_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
            ).stdout.strip()

            cfg = {"tracker": {"repo": "owner/repo", "branch": "main", "signoff": ""}}
            ref_resp = mock.MagicMock(status_code=200)
            ref_resp.json.return_value = {"object": {"sha": head_sha}}

            # Case A: truncated history/history.jsonl (missing 2026-12-10) must be rejected before POST
            (stage / "history").mkdir()
            (stage / "history" / "history.jsonl").write_text(
                json.dumps({"date": "2026-12-11", "run_id": "r2"}) + "\n", encoding="utf-8"
            )
            with mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api:
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn("truncated history/history.jsonl", str(ctx.exception))
                # Only the initial GET /git/ref was called; zero POST/PATCH writes occurred
                self.assertEqual(m_api.call_count, 1)

            # Case B: dirty non-artifact file must be rejected before POST
            (stage / "history" / "history.jsonl").write_text(
                h_lines + json.dumps({"date": "2026-12-12", "run_id": "r3"}) + "\n", encoding="utf-8"
            )
            (repo / "README.md").write_text("dirty edit\n", encoding="utf-8")
            with mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api:
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn("non-artifact", str(ctx.exception))
                self.assertEqual(m_api.call_count, 1)

            # Case C: git status/ls-tree error (exit 128) must fail closed before POST
            (repo / "README.md").write_text("hello\n", encoding="utf-8")
            with (
                mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api,
                mock.patch(
                    "scripts.publish_github._git",
                    side_effect=[
                        mock.MagicMock(stdout=head_sha + "\n"),  # rev-parse HEAD
                        RuntimeError("git status failed (128)"),
                    ],
                ),
            ):
                with self.assertRaises(RuntimeError):
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertEqual(m_api.call_count, 1)

            # Case D: _read_git_blob_bytes must fail closed on non-repo (exit 128)
            non_repo = Path(td) / "not_a_repo"
            non_repo.mkdir()
            with self.assertRaises(RuntimeError):
                _read_git_blob_bytes(non_repo, "HEAD", "history/history.jsonl")

            # Case E: remote ref updated, but all fetches fail -> must raise RuntimeError with recovery command
            fake_new_sha = "cccccccccccccccccccccccccccccccccccccccc"
            api_responses = [
                ref_resp,  # GET ref
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),  # GET commit
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),  # POST blob
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),  # POST tree
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),  # POST commit
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),  # PATCH ref
            ]
            real_run = subprocess.run

            def _fail_fetch_only(cmd: list[str], *args: object, **kwargs: object) -> object:
                if "fetch" in cmd:
                    return mock.MagicMock(returncode=128, stdout="", stderr="network error")
                return real_run(cmd, *args, **kwargs)  # type: ignore[arg-type]

            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses),
                mock.patch("scripts.publish_github.subprocess.run", side_effect=_fail_fetch_only),
                mock.patch("scripts.publish_github.time.sleep"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn("could not be synchronized", str(ctx.exception))
                self.assertIn("reset --mixed", str(ctx.exception))

            # Case F: remote ref updated, fetch succeeds, but reset --mixed fails (e.g. index.lock -> 128)
            # must still surface target SHA and recovery command cleanly instead of raw RuntimeError.
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")
            api_responses_f = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]

            def _fail_reset_only(cmd: list[str], *args: object, **kwargs: object) -> object:
                if "fetch" in cmd:
                    return mock.MagicMock(returncode=0, stdout="", stderr="")
                if "rev-parse" in cmd and "FETCH_HEAD" in cmd:
                    return mock.MagicMock(returncode=0, stdout=fake_new_sha + "\n", stderr="")
                if "merge-base" in cmd:
                    return mock.MagicMock(returncode=0, stdout="", stderr="")
                if "reset" in cmd:
                    return mock.MagicMock(returncode=128, stdout="", stderr="Unable to create index.lock")
                return real_run(cmd, *args, **kwargs)  # type: ignore[arg-type]

            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_f),
                mock.patch("scripts.publish_github.subprocess.run", side_effect=_fail_reset_only),
                mock.patch("scripts.publish_github.time.sleep"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
                self.assertIn("reset --mixed", str(ctx.exception))

            # Case G: remote ref updated, then local artifact install fails (e.g. ENOSPC on mkstemp)
            # must also surface full target SHA and recovery command instead of raw OSError.
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")
            api_responses_g = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_g),
                mock.patch("tempfile.mkstemp", side_effect=OSError(28, "No space left on device")),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
                self.assertIn("history/history.jsonl", str(ctx.exception))
                self.assertIn("reset --mixed", str(ctx.exception))
                self.assertNotIn("checkout --", str(ctx.exception))

            # Case H: malformed fetch_mirrors ([None]) must fail BEFORE any remote write
            bad_cfg = {"tracker": {"repo": "owner/repo", "branch": "main", "signoff": "", "fetch_mirrors": [None]}}
            with mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api:
                with self.assertRaises(ValueError):
                    push_tracker_artifacts(
                        repo, bad_cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertEqual(m_api.call_count, 1)

            # Case I: dirty target artifact in repo_root (when staging externally) must fail BEFORE remote write
            (repo / "history" / "history.jsonl").write_text("local dirty edit\n", encoding="utf-8")
            with mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api:
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn("target artifact", str(ctx.exception))
                self.assertEqual(m_api.call_count, 1)
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case J: status.showUntrackedFiles=no must NOT hide an untracked existing target file
            subprocess.run(["git", "config", "status.showUntrackedFiles", "no"], cwd=repo, check=True)
            (repo / "reports").mkdir(exist_ok=True)
            (repo / "reports" / "local_only.md").write_text("do not overwrite\n", encoding="utf-8")
            (stage / "reports").mkdir(exist_ok=True)
            (stage / "reports" / "local_only.md").write_text("staged\n", encoding="utf-8")
            with mock.patch("scripts.publish_github._api_request", return_value=ref_resp) as m_api:
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["reports/local_only.md"], source_root=stage
                    )
                self.assertIn("target artifact", str(ctx.exception))
                self.assertEqual(m_api.call_count, 1)
            (repo / "reports" / "local_only.md").unlink()
            subprocess.run(["git", "config", "--unset", "status.showUntrackedFiles"], cwd=repo, check=True)

            # Case K: SIGTERM injected after PATCH (with failed sync) prints exact SHA + recovery cmd to stderr before SystemExit(143)
            import io
            api_responses_k = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            call_idx = {"n": 0}

            def _api_with_sigterm_on_patch(*args: object, **kwargs: object) -> object:
                resp = api_responses_k[call_idx["n"]]
                call_idx["n"] += 1
                if call_idx["n"] == len(api_responses_k):
                    os.kill(os.getpid(), signal.SIGTERM)
                return resp

            stderr_buf = io.StringIO()
            with (
                mock.patch("scripts.publish_github._api_request", side_effect=_api_with_sigterm_on_patch),
                mock.patch("scripts.publish_github.subprocess.run", side_effect=_fail_fetch_only),
                mock.patch("sys.stderr", stderr_buf),
            ):
                with self.assertRaises(SystemExit) as sysex:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
            self.assertEqual(sysex.exception.code, 143)
            self.assertIn(fake_new_sha, stderr_buf.getvalue())
            self.assertIn("reset --mixed", stderr_buf.getvalue())
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L: multiple new manifest paths appearing concurrently BETWEEN preflight and install
            # must NOT be overwritten AND recovery message must NOT emit bulk git checkout over remaining paths.
            race_rel1 = "reports/raced_1.md"
            race_rel2 = "reports/raced_2.json"
            (stage / "reports" / "raced_1.md").write_text("from stage 1\n", encoding="utf-8")
            (stage / "reports" / "raced_2.json").write_text("{}\n", encoding="utf-8")
            api_responses_l = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            l_idx = {"n": 0}

            def _api_plant_files_on_patch(*args: object, **kwargs: object) -> object:
                resp = api_responses_l[l_idx["n"]]
                l_idx["n"] += 1
                if l_idx["n"] == len(api_responses_l):
                    (repo / race_rel1).write_text("concurrent user file 1\n", encoding="utf-8")
                    (repo / race_rel2).write_text("concurrent user file 2\n", encoding="utf-8")
                return resp

            with mock.patch("scripts.publish_github._api_request", side_effect=_api_plant_files_on_patch):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=[race_rel1, race_rel2], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
                self.assertIn("back up or manually merge", str(ctx.exception))
                self.assertIn(race_rel1, str(ctx.exception))
                self.assertIn(race_rel2, str(ctx.exception))
                self.assertNotIn("git -C", str(ctx.exception).split("reset --mixed")[1])
                self.assertNotIn("checkout --", str(ctx.exception))
            self.assertEqual((repo / race_rel1).read_text(encoding="utf-8"), "concurrent user file 1\n")
            self.assertEqual((repo / race_rel2).read_text(encoding="utf-8"), "concurrent user file 2\n")
            (repo / race_rel1).unlink()
            (repo / race_rel2).unlink()

            # Case L2: concurrent edit to a TRACKED target file between preflight and install
            # must NOT be silently overwritten by os.replace.
            api_responses_l2 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            l2_idx = {"n": 0}

            def _api_mutate_tracked_on_patch(*args: object, **kwargs: object) -> object:
                resp = api_responses_l2[l2_idx["n"]]
                l2_idx["n"] += 1
                if l2_idx["n"] == len(api_responses_l2):
                    (repo / "history" / "history.jsonl").write_text("concurrent tracked edit\n", encoding="utf-8")
                return resp

            with mock.patch("scripts.publish_github._api_request", side_effect=_api_mutate_tracked_on_patch):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
                self.assertNotIn("checkout --", str(ctx.exception))
            self.assertEqual(
                (repo / "history" / "history.jsonl").read_text(encoding="utf-8"),
                "concurrent tracked edit\n",
            )
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L3: tracked target replaced with a symlink right before rename (even pointing to
            # identical content) must be rejected via O_NOFOLLOW and restored without deletion.
            sym_target = Path(td) / "identical_copy.jsonl"
            sym_target.write_text(h_lines, encoding="utf-8")
            api_responses_l3 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            real_rename = os.rename

            def _swap_to_symlink_before_rename(src: object, dst: object) -> None:
                p_src = Path(str(src))
                if p_src.name == "history.jsonl" and not p_src.is_symlink():
                    p_src.unlink()
                    p_src.symlink_to(sym_target)
                real_rename(src, dst)  # type: ignore[arg-type]

            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_l3),
                mock.patch("scripts.publish_github.os.rename", side_effect=_swap_to_symlink_before_rename),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
            self.assertTrue((repo / "history" / "history.jsonl").is_symlink())
            (repo / "history" / "history.jsonl").unlink()
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L4: concurrent process holds an open fd to original inode and writes to it
            # right after initial hash check -> post-link re-verify must detect & preserve backup!
            api_responses_l4 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            orig_fd_file = open(repo / "history" / "history.jsonl", "a", encoding="utf-8")
            real_link = os.link

            def _write_old_fd_on_link(src: object, dst: object) -> None:
                real_link(src, dst)  # type: ignore[arg-type]
                if Path(str(dst)).name == "history.jsonl":
                    orig_fd_file.write('{"date":"2026-12-99","concurrent":"old_fd"}\n')
                    orig_fd_file.flush()

            try:
                with (
                    mock.patch("scripts.publish_github._api_request", side_effect=api_responses_l4),
                    mock.patch("scripts.publish_github.os.link", side_effect=_write_old_fd_on_link),
                ):
                    with self.assertRaises(RuntimeError) as ctx:
                        push_tracker_artifacts(
                            repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                        )
                    self.assertIn("preserved backup", str(ctx.exception))
                baks = list((repo / "history").glob(".history.jsonl.bak-*"))
                self.assertEqual(len(baks), 1)
                self.assertIn("old_fd", baks[0].read_text(encoding="utf-8"))
                baks[0].unlink()
            finally:
                orig_fd_file.close()
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L5: old fd rewrites an ALREADY-READ byte in-place (same size!) DURING second hash
            # -> post-hash stat metadata check detects it and preserves backup instead of deleting it!
            api_responses_l5 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            orig_rw = open(repo / "history" / "history.jsonl", "r+b")
            real_os_read = os.read
            read_state = {"after_link": False, "mutated": False}

            def _mark_link_then_real(src: object, dst: object) -> None:
                real_link(src, dst)  # type: ignore[arg-type]
                if Path(str(dst)).name == "history.jsonl":
                    read_state["after_link"] = True

            def _read_then_overwrite_already_read_chunk(fd_num: int, n: int) -> bytes:
                chunk = real_os_read(fd_num, n)
                if read_state["after_link"] and not read_state["mutated"] and chunk:
                    read_state["mutated"] = True
                    time.sleep(0.01)
                    orig_rw.seek(0)
                    orig_rw.write(b"X")  # Same-size in-place overwrite of byte 0 already read!
                    orig_rw.flush()
                return chunk

            try:
                with (
                    mock.patch("scripts.publish_github._api_request", side_effect=api_responses_l5),
                    mock.patch("scripts.publish_github.os.link", side_effect=_mark_link_then_real),
                    mock.patch("scripts.publish_github.os.read", side_effect=_read_then_overwrite_already_read_chunk),
                ):
                    with self.assertRaises(RuntimeError) as ctx:
                        push_tracker_artifacts(
                            repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                        )
                    self.assertIn("preserved backup", str(ctx.exception))
                baks5 = list((repo / "history").glob(".history.jsonl.bak-*"))
                self.assertEqual(len(baks5), 1)
                self.assertTrue(read_state["mutated"])
                self.assertTrue(baks5[0].read_bytes().startswith(b"X"))
                baks5[0].unlink()
            finally:
                orig_rw.close()
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L6: transient EEXIST (concurrent creator unlinks dst right after EEXIST) must NOT delete backup!
            api_responses_l6 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]
            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_l6),
                mock.patch("scripts.publish_github.os.link", side_effect=FileExistsError(17, "File exists")),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn(fake_new_sha, str(ctx.exception))
            baks6 = list((repo / "history").glob(".history.jsonl.bak-*"))
            self.assertEqual(len(baks6), 1)
            baks6[0].unlink()
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case L7: tracked target swapped to a FIFO (no writer) right before rename must NOT block (O_NONBLOCK)
            api_responses_l7 = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": fake_new_sha}}),
            ]

            def _swap_to_fifo_before_rename(src: object, dst: object) -> None:
                p_src = Path(str(src))
                if p_src.name == "history.jsonl":
                    p_src.unlink()
                    os.mkfifo(p_src)
                real_rename(src, dst)  # type: ignore[arg-type]

            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_l7),
                mock.patch("scripts.publish_github.os.rename", side_effect=_swap_to_fifo_before_rename),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
                self.assertIn("not a regular file", str(ctx.exception))
            self.assertTrue((repo / "history" / "history.jsonl").is_fifo())
            (repo / "history" / "history.jsonl").unlink()
            (repo / "history" / "history.jsonl").write_text(h_lines, encoding="utf-8")

            # Case M: PATCH timeout + SIGTERM with uncertain ref verification prints full SHA + recovery cmd before SystemExit(143)
            m_idx = {"n": 0}
            m_resps = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": fake_new_sha}),
            ]

            def _api_patch_timeout_sigterm(*args: object, **kwargs: object) -> object:
                if m_idx["n"] < len(m_resps):
                    r = m_resps[m_idx["n"]]
                    m_idx["n"] += 1
                    return r
                if m_idx["n"] == len(m_resps):
                    self.assertEqual(args[0], "PATCH")
                    self.assertEqual(kwargs.get("retries"), 1)
                    m_idx["n"] += 1
                    os.kill(os.getpid(), signal.SIGTERM)
                    raise RuntimeError("PATCH timed out")
                self.assertEqual(args[0], "GET")
                raise RuntimeError("GET ref check timed out")

            stderr_buf_m = io.StringIO()
            with (
                mock.patch("scripts.publish_github._api_request", side_effect=_api_patch_timeout_sigterm),
                mock.patch("sys.stderr", stderr_buf_m),
            ):
                with self.assertRaises(SystemExit) as sysex_m:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
            self.assertEqual(sysex_m.exception.code, 143)
            self.assertIn(fake_new_sha, stderr_buf_m.getvalue())
            self.assertIn("history/history.jsonl", stderr_buf_m.getvalue())
            self.assertIn("reset --mixed", stderr_buf_m.getvalue())
            self.assertNotIn("checkout --", stderr_buf_m.getvalue())

            # Case N: PATCH timeout + SIGTERM where immediate GET returns old SHA still emits
            # full SHA + ls-remote verification + conditional recovery command before SystemExit(143).
            n_idx = {"n": 0}

            def _api_patch_timeout_old_sha(*args: object, **kwargs: object) -> object:
                if n_idx["n"] < len(m_resps):
                    r = m_resps[n_idx["n"]]
                    n_idx["n"] += 1
                    return r
                if n_idx["n"] == len(m_resps):
                    self.assertEqual(args[0], "PATCH")
                    self.assertEqual(kwargs.get("retries"), 1)
                    n_idx["n"] += 1
                    os.kill(os.getpid(), signal.SIGTERM)
                    raise RuntimeError("PATCH timed out")
                self.assertEqual(args[0], "GET")
                return ref_resp  # old SHA

            stderr_buf_n = io.StringIO()
            with (
                mock.patch("scripts.publish_github._api_request", side_effect=_api_patch_timeout_old_sha),
                mock.patch("sys.stderr", stderr_buf_n),
            ):
                with self.assertRaises(SystemExit) as sysex_n:
                    push_tracker_artifacts(
                        repo, cfg, "msg", "tok", artifact_paths=["history/history.jsonl"], source_root=stage
                    )
            self.assertEqual(sysex_n.exception.code, 143)
            self.assertIn(fake_new_sha, stderr_buf_n.getvalue())
            self.assertIn("ls-remote", stderr_buf_n.getvalue())
            self.assertIn("history/history.jsonl", stderr_buf_n.getvalue())
            self.assertIn("reset --mixed", stderr_buf_n.getvalue())
            self.assertNotIn("checkout --", stderr_buf_n.getvalue())

            # Case O: full happy-path publish of BOTH a tracked file and a brand-new untracked file
            # must succeed cleanly on both macOS and Linux (catches false-positive EAGAIN/F_SETLEASE bugs).
            bare_remote = Path(td) / "remote.git"
            subprocess.run(["git", "init", "--bare", "-b", "main", str(bare_remote)], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["git", "push", str(bare_remote), "HEAD:refs/heads/main"], cwd=repo, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            remote_work = Path(td) / "remote_work"
            subprocess.run(["git", "clone", str(bare_remote), str(remote_work)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=remote_work, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=remote_work, check=True)
            new_hist = h_lines + json.dumps({"date": "2026-12-12", "run_id": "r3"}) + "\n"
            (stage / "history" / "history.jsonl").write_text(new_hist, encoding="utf-8")
            (stage / "reports" / "happy.md").write_text("# Happy\n", encoding="utf-8")
            (remote_work / "history" / "history.jsonl").write_text(new_hist, encoding="utf-8")
            (remote_work / "reports").mkdir(exist_ok=True)
            (remote_work / "reports" / "happy.md").write_text("# Happy\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=remote_work, check=True)
            subprocess.run(["git", "commit", "-m", "publish happy"], cwd=remote_work, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["git", "push", "origin", "main"], cwd=remote_work, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            real_new_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=remote_work, check=True, capture_output=True, text=True
            ).stdout.strip()

            api_responses_o = [
                ref_resp,
                mock.MagicMock(status_code=200, json=lambda: {"tree": {"sha": "t1"}}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b1"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "b2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": "t2"}),
                mock.MagicMock(status_code=201, json=lambda: {"sha": real_new_sha}),
                mock.MagicMock(status_code=200, json=lambda: {"object": {"sha": real_new_sha}}),
            ]

            def _fetch_from_bare_remote(cmd: list[str], *args: object, **kwargs: object) -> object:
                if "fetch" in cmd:
                    patched = [str(bare_remote) if c.startswith("https://github.com/") else c for c in cmd]
                    return real_run(patched, *args, **kwargs)  # type: ignore[arg-type]
                return real_run(cmd, *args, **kwargs)  # type: ignore[arg-type]

            with (
                mock.patch("scripts.publish_github._api_request", side_effect=api_responses_o),
                mock.patch("scripts.publish_github.subprocess.run", side_effect=_fetch_from_bare_remote),
            ):
                got_sha = push_tracker_artifacts(
                    repo,
                    cfg,
                    "msg",
                    "tok",
                    artifact_paths=["history/history.jsonl", "reports/happy.md"],
                    source_root=stage,
                )
            self.assertEqual(got_sha, real_new_sha)
            self.assertEqual((repo / "history" / "history.jsonl").read_text(encoding="utf-8"), new_hist)
            self.assertEqual((repo / "reports" / "happy.md").read_text(encoding="utf-8"), "# Happy\n")
            self.assertEqual(list((repo / "history").glob(".history.jsonl.bak-*")), [])
            self.assertEqual(
                subprocess.run(
                    ["git", "status", "--porcelain", "--untracked-files=all"],
                    cwd=repo,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip(),
                "",
            )

    def test_profiling_diff_flamegraph_and_zero_sample_guard(self) -> None:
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
        with tempfile.TemporaryDirectory() as td:
            svg = Path(td) / "diff.svg"
            self.assertTrue(render_diff_flamegraph_svg(base, cur, "Test Diff", svg))
            text = svg.read_text(encoding="utf-8")
            self.assertIn("Click a frame to zoom", text)
            self.assertIn("libjemalloc.so.2", text)
            # Empty base must return False (refuse bogus diff)
            self.assertFalse(render_diff_flamegraph_svg(Counter(), cur, "Empty", Path(td) / "empty.svg"))

            # Missing done.marker must raise RuntimeError in symbolize_sampler_dir
            sdir = Path(td) / "incomplete_sampler"
            sdir.mkdir()
            (sdir / "samples.bin").write_bytes(b"")
            (sdir / "maps.txt").write_text("", encoding="utf-8")
            with self.assertRaises(RuntimeError) as ctx:
                symbolize_sampler_dir(sdir)
            self.assertIn("done.marker", str(ctx.exception))

            # Truncated header and truncated payload in samples.bin must raise RuntimeError
            trunc_hdr = Path(td) / "trunc_hdr.bin"
            trunc_hdr.write_bytes(b"\x01\x00")
            with self.assertRaises(RuntimeError):
                _read_samples_bin(trunc_hdr)

            trunc_body = Path(td) / "trunc_body.bin"
            # depth=2 (little-endian uint32) followed by only 8 bytes instead of 16
            trunc_body.write_bytes(b"\x02\x00\x00\x00" + b"\x11" * 8)
            with self.assertRaises(RuntimeError):
                _read_samples_bin(trunc_body)

            # Whole-record-boundary truncation (1 valid record present, marker expects 2) must raise RuntimeError
            one_rec = struct.pack("<IQ", 1, 0x401000)
            bdir = Path(td) / "boundary_trunc"
            bdir.mkdir()
            (bdir / "maps.txt").write_text("00400000-00402000 r-xp 00000000 00:00 0 [vdso]\n", encoding="utf-8")
            (bdir / "samples.bin").write_bytes(one_rec)
            (bdir / "done.marker").write_text(
                f"ok\nsamples=2\nbytes={len(one_rec) * 2}\ndropped=0\n", encoding="utf-8"
            )
            with self.assertRaises(RuntimeError) as ctx:
                symbolize_sampler_dir(bdir)
            self.assertIn("byte-length mismatch", str(ctx.exception))

            # Zero-byte samples.bin must raise RuntimeError even if marker declares 0
            zdir = Path(td) / "zero_trunc"
            zdir.mkdir()
            (zdir / "maps.txt").write_text("00400000-00402000 r-xp 00000000 00:00 0 [vdso]\n", encoding="utf-8")
            (zdir / "samples.bin").write_bytes(b"")
            (zdir / "done.marker").write_text("ok\nsamples=0\nbytes=0\ndropped=0\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                symbolize_sampler_dir(zdir)

            # Matching exact sample count and byte size succeeds cleanly
            okdir = Path(td) / "ok_sampler"
            okdir.mkdir()
            (okdir / "maps.txt").write_text("00400000-00402000 r-xp 00000000 00:00 0 [vdso]\n", encoding="utf-8")
            (okdir / "samples.bin").write_bytes(one_rec * 2)
            (okdir / "done.marker").write_text(
                f"ok\nsamples=2\nbytes={len(one_rec) * 2}\ndropped=0\n", encoding="utf-8"
            )
            folded = symbolize_sampler_dir(okdir)
            self.assertEqual(sum(folded.values()), 2)

    def test_run_ab_profile_timeout_and_interrupt_reap_independent_master(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Fake master ignores SIGTERM and sleeps forever to simulate stuck mooncake_master
            fake_master = tmp / "fake_master.py"
            fake_master.write_text(
                "#!/usr/bin/env python3\n"
                "import signal, time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "time.sleep(60)\n",
                encoding="utf-8",
            )
            fake_master.chmod(0o755)

            # Fake runner spawns --base-master with start_new_session=True (like upstream runner)
            # and also ignores SIGTERM to prove SIGKILL escalation + master pgrp reaping work.
            fake_runner = tmp / "fake_runner.py"
            fake_runner.write_text(
                "#!/usr/bin/env python3\n"
                "import signal, subprocess, sys, time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "master = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--base-master=')][0]\n"
                "subprocess.Popen([master], start_new_session=True)\n"
                "time.sleep(60)\n",
                encoding="utf-8",
            )
            fake_runner.chmod(0o755)

            art = BuildArtifact(
                sha="00000000", short_sha="00000000", fingerprint="fp",
                master_bin=fake_master, bench_bin=Path("/bin/true"),
                runner_script=fake_runner, gate_script=Path("/bin/true"),
                profile_dir=tmp, jemalloc_linked=True,
                build_type="RelWithDebInfo", cxx_flags="-O3", build_seconds=0.0, from_cache=True,
            )
            pcfg = {
                "name": "fast25-toolagent",
                "amplify": 2,
                "segment_bytes": 1,
                "eviction_high_watermark_ratio": 0.9,
                "allow_eviction": True,
            }
            bcfg = {
                "runs": 1,
                "seed": 42,
                "speed": 100.0,
                "clone_spread_us": 5000,
                "rpc_timeout_ms": 30000,
                "rpc_threads": 4,
                "eviction_worker_threads": 4,
            }

            # Case 1: timeout reaps both runner and independent-session fake_master
            out_to = tmp / "timeout_case"
            orig_term = _terminate_process_group
            with mock.patch(
                "scripts.run_daily._terminate_process_group",
                side_effect=lambda p, grace_sec, deferred_signals=None, escalate_after_count=0: orig_term(
                    p, grace_sec=0.3, deferred_signals=deferred_signals, escalate_after_count=escalate_after_count
                ),
            ):
                verdict, _, _, _ = run_ab_profile(art, art, pcfg, bcfg, out_to, 51200, runner_timeout=2)
            self.assertEqual(verdict, "invalid")
            entries = _read_pid_file(out_to / "tracked_masters.pids")
            self.assertEqual(len(entries), 1)
            master_pid, master_st = entries[0]
            if Path("/proc").is_dir():
                self.assertIsNotNone(master_st)
                self.assertTrue(master_st.isdigit())
            time.sleep(0.2)
            self.assertFalse(_pid_alive(master_pid))

            # Case 2: signal arriving during cleanup still escalates to SIGKILL and reaps master
            p_sig = subprocess.Popen(
                [sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"],
                start_new_session=True,
            )
            real_wait = p_sig.wait
            calls = {"n": 0}

            def _wait_with_second_interrupt(timeout: float | None = None) -> int:
                calls["n"] += 1
                if calls["n"] == 1:
                    raise KeyboardInterrupt("second signal during cleanup")
                return real_wait(timeout=timeout)

            with mock.patch.object(p_sig, "wait", side_effect=_wait_with_second_interrupt):
                _terminate_process_group(p_sig, grace_sec=10.0)
            self.assertIsNotNone(p_sig.poll())

            # Case 3: leader exits on SIGTERM while same-pgrp child ignores SIGTERM -> SIGKILL must reap child too
            child_pid_file = tmp / "stubborn_child.pid"
            leader_code = (
                "import os, signal, subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, '-c', "
                "'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)'])\n"
                f"open({str(child_pid_file)!r}, 'w').write(str(child.pid))\n"
                "time.sleep(60)\n"
            )
            p_leader = subprocess.Popen([sys.executable, "-c", leader_code], start_new_session=True)
            for _ in range(50):
                if child_pid_file.is_file() and child_pid_file.read_text(encoding="utf-8").strip():
                    break
                time.sleep(0.05)
            stubborn_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            self.assertTrue(_pid_alive(stubborn_pid))
            _terminate_process_group(p_leader, grace_sec=0.3)
            self.assertIsNotNone(p_leader.poll())
            self.assertFalse(_pgrp_alive(p_leader.pid))
            self.assertFalse(_pid_alive(stubborn_pid))

            # Case 4: wrapper refuses to exec master when lock_file is truncated (revoked) OR pid_file is unwritable
            marker_exec = tmp / "master_ran.txt"
            probe_master = tmp / "probe_master.py"
            probe_master.write_text(
                f"#!/usr/bin/env python3\nfrom pathlib import Path\nPath({str(marker_exec)!r}).write_text('RAN')\n",
                encoding="utf-8",
            )
            probe_master.chmod(0o755)
            w_dir = tmp / "wrap_handshake"
            w_pid = tmp / "hs.pids"
            w_lock = tmp / "hs.lock"
            w_lock.write_text("", encoding="utf-8")
            wrapper = _make_exec_wrapper(
                probe_master, None, w_dir, "probe", pid_file=w_pid, lock_file=w_lock
            )
            # 4a: lock_file truncated/empty (revoked in-place by cleanup) -> exits 125, never runs probe_master
            p_stop = subprocess.run([str(wrapper)], check=False)
            self.assertEqual(p_stop.returncode, 125)
            self.assertFalse(marker_exec.exists())

            # 4b: lock_file allows ('1') but pid_file is unwritable (directory) -> exits non-zero, never runs probe_master
            w_lock.write_text("1", encoding="utf-8")
            w_pid.mkdir()
            p_err = subprocess.run([str(wrapper)], stderr=subprocess.DEVNULL, check=False)
            self.assertNotEqual(p_err.returncode, 0)
            self.assertFalse(marker_exec.exists())

            # Case 5: real SIGINT injected inside _defer_termination_signals is captured without aborting
            with _defer_termination_signals() as deferred:
                os.kill(os.getpid(), signal.SIGINT)
                self.assertIn(signal.SIGINT, deferred)

            # Case 6: normal runner exit leaving a surviving runner-pgrp child still reaps the child
            runner_child_pid_file = tmp / "runner_child.pid"
            fast_exit_runner = tmp / "fast_exit_runner.py"
            fast_exit_runner.write_text(
                "#!/usr/bin/env python3\n"
                "import subprocess, sys\n"
                "c = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)'])\n"
                f"open({str(runner_child_pid_file)!r}, 'w').write(str(c.pid))\n",
                encoding="utf-8",
            )
            fast_exit_runner.chmod(0o755)
            art_fast = BuildArtifact(
                sha="00000000", short_sha="00000000", fingerprint="fp",
                master_bin=probe_master, bench_bin=Path("/bin/true"),
                runner_script=fast_exit_runner, gate_script=Path("/bin/true"),
                profile_dir=tmp, jemalloc_linked=True,
                build_type="RelWithDebInfo", cxx_flags="-O3", build_seconds=0.0, from_cache=True,
            )
            with mock.patch(
                "scripts.run_daily._terminate_process_group",
                side_effect=lambda p, grace_sec, deferred_signals=None, escalate_after_count=0: orig_term(
                    p, grace_sec=0.3, deferred_signals=deferred_signals, escalate_after_count=escalate_after_count
                ),
            ):
                run_ab_profile(art_fast, art_fast, pcfg, bcfg, tmp / "fast_exit_case", 51200)
            rc_pid = int(runner_child_pid_file.read_text(encoding="utf-8").strip())
            self.assertFalse(_pid_alive(rc_pid))

            # Case 7: TOCTOU where leader transitions from 'alive' -> 'gone' before cmdline check
            # must still signal the surviving process group AND revoke lock_file in-place.
            t_pid_file = tmp / "toctou.pids"
            t_lock_file = tmp / "toctou.lock"
            t_lock_file.write_text("1", encoding="utf-8")
            t_pid_file.write_text("424242\n", encoding="utf-8")
            signaled: list[tuple[int, int]] = []
            with (
                mock.patch("scripts.run_daily._proc_state_and_starttime", side_effect=[("alive", None), ("gone", None)]),
                mock.patch("scripts.run_daily._pid_matches_expected", return_value=False),
                mock.patch("scripts.run_daily._pgrp_alive", side_effect=[True, False]),
                mock.patch(
                    "scripts.run_daily._signal_pgrp_or_pid",
                    side_effect=lambda pid, sig: signaled.append((pid, sig)),
                ),
            ):
                _reap_tracked_masters(t_pid_file, t_lock_file, {"mooncake_master"}, grace_sec=0.2)
            self.assertEqual(t_lock_file.read_text(encoding="utf-8"), "")
            self.assertIn((424242, signal.SIGTERM), signaled)

            # Case 7b: Linux starttime match reaps master even if cmdline is transiently empty during numactl execve,
            # while mismatched starttime (PID reuse) is skipped.
            st_pid_file = tmp / "st.pids"
            st_lock_file = tmp / "st.lock"
            st_lock_file.write_text("1", encoding="utf-8")
            st_pid_file.write_text("515151 9876543\n616161 1111111\n", encoding="utf-8")
            st_signaled: list[tuple[int, int]] = []
            with (
                mock.patch(
                    "scripts.run_daily._proc_state_and_starttime",
                    side_effect=[("alive", "9876543"), ("alive", "2222222")],
                ),
                mock.patch("scripts.run_daily._pid_matches_expected", return_value=False),
                mock.patch("scripts.run_daily._pgrp_alive", return_value=False),
                mock.patch(
                    "scripts.run_daily._signal_pgrp_or_pid",
                    side_effect=lambda pid, sig: st_signaled.append((pid, sig)),
                ),
            ):
                _reap_tracked_masters(st_pid_file, st_lock_file, {"mooncake_master"}, grace_sec=0.2)
            self.assertIn((515151, signal.SIGTERM), st_signaled)
            self.assertNotIn((616161, signal.SIGTERM), st_signaled)

            # Case 7c: zombie leader with mismatched starttime (PID reuse) must NOT be signaled,
            # AND _read_pid_file preserves two distinct (pid, starttime) records for the same PID.
            zst_pid_file = tmp / "zst.pids"
            zst_lock_file = tmp / "zst.lock"
            zst_lock_file.write_text("1", encoding="utf-8")
            zst_pid_file.write_text("707070 1000\n707070 2000\n", encoding="utf-8")
            self.assertEqual(_read_pid_file(zst_pid_file), [(707070, "1000"), (707070, "2000")])
            zst_signaled: list[tuple[int, int]] = []
            with (
                mock.patch(
                    "scripts.run_daily._proc_state_and_starttime",
                    return_value=("zombie", "9999"),
                ),
                mock.patch("scripts.run_daily._pgrp_alive", return_value=True),
                mock.patch(
                    "scripts.run_daily._signal_pgrp_or_pid",
                    side_effect=lambda pid, sig: zst_signaled.append((pid, sig)),
                ),
            ):
                _reap_tracked_masters(zst_pid_file, zst_lock_file, {"mooncake_master"}, grace_sec=0.2)
            self.assertEqual(zst_signaled, [])

            # Case 8: SIGINT arriving inside Popen() launch window still reaps spawned runner
            real_popen = subprocess.Popen
            spawned_holder: dict[str, int] = {}

            def _popen_then_sigint(*args: object, **kwargs: object) -> subprocess.Popen[object]:
                p = real_popen(*args, **kwargs)  # type: ignore[arg-type]
                spawned_holder["pid"] = p.pid
                os.kill(os.getpid(), signal.SIGINT)
                return p

            with (
                mock.patch("scripts.run_daily.subprocess.Popen", side_effect=_popen_then_sigint),
                mock.patch(
                    "scripts.run_daily._terminate_process_group",
                    side_effect=lambda p, grace_sec, deferred_signals=None, escalate_after_count=0: orig_term(
                        p, grace_sec=0.3, deferred_signals=deferred_signals, escalate_after_count=escalate_after_count
                    ),
                ),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    run_ab_profile(art, art, pcfg, bcfg, tmp / "launch_sigint", 51200)
            self.assertIn("pid", spawned_holder)
            self.assertFalse(_pgrp_alive(spawned_holder["pid"]))

    def test_run_ab_profile_passes_stop_timeout(self) -> None:
        art = BuildArtifact(
            sha="00000000", short_sha="00000000", fingerprint="fp",
            master_bin=Path("/bin/true"), bench_bin=Path("/bin/true"),
            runner_script=Path("/bin/true"), gate_script=Path("/bin/true"),
            profile_dir=Path("/tmp"), jemalloc_linked=True,
            build_type="RelWithDebInfo", cxx_flags="-O3", build_seconds=0.0, from_cache=True,
        )
        pcfg = {
            "name": "fast25-toolagent",
            "amplify": 2,
            "segment_bytes": 1,
            "eviction_high_watermark_ratio": 0.9,
            "allow_eviction": True,
        }
        bcfg = {
            "runs": 1,
            "seed": 42,
            "speed": 100.0,
            "clone_spread_us": 5000,
            "rpc_timeout_ms": 30000,
            "rpc_threads": 4,
            "eviction_worker_threads": 4,
        }
        captured_cmd: list[str] = []

        class _FakeProc:
            pid = 99999
            returncode = 0

            def poll(self) -> int:
                return 0

            def wait(self, timeout: float | None = None) -> int:
                return 0

        def _fake_popen(cmd: list[str], **kwargs: object) -> _FakeProc:
            captured_cmd.extend(cmd)
            return _FakeProc()

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            (out_dir / "baseline.json").write_text('{"ops_per_second": 100}', encoding="utf-8")
            (out_dir / "current.json").write_text('{"ops_per_second": 100}', encoding="utf-8")
            with mock.patch("scripts.run_daily.subprocess.Popen", side_effect=_fake_popen):
                # run_ab_profile unlinks gate.json first, so simulate invalid exit cleanly
                # while still verifying cmd arguments passed to runner_script.
                run_ab_profile(art, art, pcfg, bcfg, out_dir, 51200)
            self.assertIn("--stop-timeout=3", captured_cmd)

            captured_cmd.clear()
            with mock.patch("scripts.run_daily.subprocess.Popen", side_effect=_fake_popen):
                run_ab_profile(art, art, pcfg, dict(bcfg, stop_timeout_sec=5), out_dir, 51200)
            self.assertIn("--stop-timeout=5", captured_cmd)

            for bad_timeout in (0, -1, True, float("nan")):
                with self.assertRaises(ValueError):
                    run_ab_profile(art, art, pcfg, dict(bcfg, stop_timeout_sec=bad_timeout), out_dir, 51200)

    def test_30_day_charts_regression_guards_and_compact_llm_payload(self) -> None:
        self.assertLessEqual(len(_select_tick_indices(31, max_ticks=7)), 7)
        # Verify _compute_sync_bytes_per_key uses median of >=98% peak-key crest and ignores troughs
        snaps = [
            (1_500_000_000, 0, 500_000, 0, 0, 0, 0),    # post-eviction trough (3000 B/key) -> ignored
            (1_250_000_000, 0, 1_000_000, 0, 0, 0, 0),  # crest 1250.0
            (1_260_000_000, 0, 995_000, 0, 0, 0, 0),    # crest 1266.3
            (1_240_000_000, 0, 990_000, 0, 0, 0, 0),    # crest 1252.5
        ]
        self.assertEqual(_compute_sync_bytes_per_key(snaps), 1252.5)
        self.assertIsNone(_compute_sync_bytes_per_key([]))
        # Partial mount / teardown unmount samples (< peak_cap) must not fabricate >100% util
        self.assertEqual(
            _compute_peak_util_pct([(100, 1000), (805, 1000), (2361, 1000 - 500)]),
            (80.5, None, 0),
        )
        # Genuine steady-state >100% reading at peak_cap stays visible and counted
        self.assertEqual(
            _compute_peak_util_pct([(800, 1000), (1045, 1000)]),
            (104.5, 104.5, 1),
        )
        self.assertEqual(_compute_peak_util_pct([]), (None, None, 0))

        # Verify distinct run_ids on the same date are BOTH preserved in history
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "history.jsonl"
            r1 = _sample_run(verdict="regression")
            r1["date"] = "2026-12-15"
            r1["run_id"] = "daily-20261215-114810-a_vs_b"
            r2 = _sample_run(verdict="inconclusive")
            r2["date"] = "2026-12-15"
            r2["run_id"] = "daily-20261215-230008-b_vs_c"
            upsert_history_atomic(hp, r1)
            rows = upsert_history_atomic(hp, r2)
            self.assertEqual(len(rows), 2)
            self.assertEqual([r["run_id"] for r in rows], [r1["run_id"], r2["run_id"]])
            # Updating the same run_id replaces in place
            r2_upd = dict(r2, overall_verdict="pass")
            rows2 = upsert_history_atomic(hp, r2_upd)
            self.assertEqual(len(rows2), 2)
            self.assertEqual(rows2[1]["overall_verdict"], "pass")

        # Verify upsert_history_atomic preserves distinct run_ids on the same date,
        # while _build_series_points collapses duplicate consecutive (head_date, head_short) points.
        with tempfile.TemporaryDirectory() as td:
            h_dedup = Path(td) / "dedup.jsonl"
            r1 = _sample_run(verdict="pass", date="2026-12-12", base="aaaa111100000000", head="bbbb222200000000")
            r2 = _sample_run(verdict="pass", date="2026-12-12", base="bbbb222200000000", head="bbbb222200000000")
            upsert_history_atomic(h_dedup, r1)
            rows = upsert_history_atomic(h_dedup, r2)
            self.assertEqual(len(rows), 2)
            labels, pts = _build_series_points([r1, r2])
            self.assertEqual(len(labels), 2)
            self.assertEqual(len(pts), 2)

            # Scale cohort filtering: switching amplify=2 -> amplify=200 must plot ONLY the 200M cohort
            r_2m = _sample_run(verdict="pass", date="2026-12-13", base="aaaa111100000000", head="bbbb222200000000")
            r_200m = _sample_run(verdict="pass", date="2026-12-14", base="bbbb222200000000", head="cccc333300000000")
            r_200m["profiles"]["fast25-toolagent"]["amplify"] = 200
            cohort = _filter_latest_scale_cohort([r_2m, r_200m])
            self.assertEqual([c["date"] for c in cohort], ["2026-12-14"])
            # Negative zero formatting guard (never emit "+-0.00pp")
            self.assertEqual(_pp(-0.0), "+0.00pp")
            self.assertEqual(_pp(-0.001), "+0.00pp")

        with tempfile.TemporaryDirectory() as td:
            hist = Path(td) / "history.jsonl"
            for day in range(1, 31):
                rec = _sample_run(verdict="pass", date=f"2026-12-{day:02d}", base=f"{day:08x}00000000", head=f"{day+1:08x}00000000")
                if day == 15:
                    # Simulate missing telemetry on one day (None -> NaN, not 0)
                    rec["profiles"]["fast25-toolagent"]["cur_bytes_per_key"] = None
                upsert_history_atomic(hist, rec)
            charts = generate_trend_charts(hist, Path(td) / "charts")
            self.assertEqual(set(charts.keys()), {"throughput", "latency", "memory_eviction"})
            for p in charts.values():
                self.assertGreater(p.stat().st_size, 5000)

        pass_run = _sample_run(verdict="pass")
        reg_run = _sample_run(verdict="regression")
        same_sha_reg = _sample_run(verdict="regression", base="aaaa111100000000", head="aaaa111100000000")
        triage = deterministic_triage(pass_run)
        links = {
            "report_url": "https://example.com/REPORT.md",
            "flamegraph_url": "https://example.com/diff.svg",
            "chart_throughput": "https://example.com/tp.png",
            "chart_latency": "https://example.com/lat.png",
            "chart_memory_eviction": "https://example.com/mem.png",
        }
        # Guard: PASS and same-SHA runs must NOT generate regression alerts
        with self.assertRaises(ValueError):
            render_regression_alert(pass_run, triage, None, links)
        with self.assertRaises(ValueError):
            render_regression_alert(same_sha_reg, triage, None, links)

        title, alert = render_regression_alert(
            reg_run, deterministic_triage(reg_run), None, links, title_prefix="[Custom Prefix]"
        )
        self.assertTrue(title.startswith("[Custom Prefix]"))
        self.assertIn("<!-- mooncake-bench-tracker:alert:", alert)

        # Compact LLM payload must retain bisect & diff_stat even when raw payload is huge
        huge = {**reg_run, "bisect": {"status": "confirmed", "culprit_short": "bbbb2222"}, "diff_stat": "master_service.cpp | 10 +++"}
        compact = build_compact_llm_payload(huge)
        self.assertEqual(compact["bisect"]["culprit_short"], "bbbb2222")
        self.assertIn("master_service.cpp", compact["diff_stat"])

        # Zero-eviction scan_ratio=None must not raise TypeError in deterministic_triage
        zero_evict_run = _sample_run(verdict="pass")
        zero_evict_run["profiles"]["fast25-toolagent"]["cur_scan_ratio_avg"] = None
        zero_evict_run["profiles"]["fast25-toolagent"]["cur_scan_ratio_max"] = None
        zero_evict_md = deterministic_triage(zero_evict_run)
        self.assertIn("scan ratio `N/A`", zero_evict_md)

        # Same-SHA unconfirmed regression must NOT be labeled "Confirmed Regression(s)"
        same_sha_unconf = _sample_run(verdict="regression", base="aaaa111100000000", head="aaaa111100000000")
        same_sha_unconf["confirmed_regression"] = False
        same_sha_unconf["profiles"]["fast25-toolagent"]["confirmed_regression"] = False
        same_sha_md = deterministic_triage(same_sha_unconf)
        self.assertNotIn("Confirmed Regression(s)", same_sha_md)
        self.assertIn("Same-SHA Stability Anomaly (Unconfirmed)", same_sha_md)

        # Cross-SHA unconfirmed regression must also NOT be labeled "Confirmed Regression(s)"
        diff_sha_unconf = _sample_run(verdict="regression", base="aaaa111100000000", head="bbbb222200000000")
        diff_sha_unconf["confirmed_regression"] = False
        diff_sha_unconf["profiles"]["fast25-toolagent"]["confirmed_regression"] = False
        diff_sha_md = deterministic_triage(diff_sha_unconf)
        self.assertNotIn("Confirmed Regression(s)", diff_sha_md)
        self.assertIn("Unconfirmed Regression Signal(s)", diff_sha_md)

        # Confirmed regression MUST be labeled "Confirmed Regression(s)"
        self.assertIn("Confirmed Regression(s)", deterministic_triage(reg_run))

        comment = render_daily_comment(pass_run, triage, None, links)
        body = render_tracking_issue_body("2026-12", pass_run, [pass_run], links)
        arch = render_archive_report(pass_run, triage, None, {"throughput": "charts/tp.png"}, links["flamegraph_url"])
        diagnostic = render_archive_report(
            pass_run, triage, None,
            {"timeline-tool": "summary.png", "timeline-detail-tool": "detail.png"},
            None, timelines={"tool": {"status": "ok"}},
        )
        self.assertIn("![tool timeline](summary.png)", diagnostic)
        self.assertIn("![tool diagnostic details](detail.png)", diagnostic.split("<summary>tool ·")[1])
        self.assertIn("<!-- mooncake-bench-tracker:daily:2026-12-12 -->", comment)
        self.assertIn("<!-- mooncake-bench-tracker:monthly:2026-12 -->", body)
        self.assertIn("Historical Trend Charts", arch)

    def test_latency_2d_paired_p99(self) -> None:
        base = {"runs_put_p99_us": [100, 200, 300]}
        cur = {"runs_put_p99_us": [109, 220, 333]}
        stats = _paired_p99(base, cur, 3)["put"]
        self.assertEqual(stats["changes_pct"], [9, 10, 11])
        self.assertAlmostEqual(stats["mean_pct"], 10)
        lo, hi = stats["ci95_pct"]
        self.assertAlmostEqual(lo, 7.51586, places=4)
        self.assertAlmostEqual(hi, 12.48414, places=4)
        self.assertNotIn("ci95_pct", _paired_p99(base, base, 3)["put"])
        for bad in ([], [109, 220], [109, 0, 333], [109, float("nan"), 333]):
            self.assertEqual(_paired_p99(base, {"runs_put_p99_us": bad}, 3), {})
        one = {"runs_get_p99_us": [123]}
        self.assertNotIn("ci95_pct", _paired_p99(one, one, 1)["get"])

    def test_latency_2d_calibration(self) -> None:
        import yaml

        cfg = yaml.safe_load((Path(__file__).parents[1] / "config/bench.yaml").read_text())
        matrix = cfg["benchmark"]["latency_2d"]
        factor = matrix["ops_per_clone_per_speed"]
        # Project from independent 60k cells, using the factor fitted at 30k.
        for amp, old_speed, measured in [(64, 1875, 76965), (128, 938, 75804), (200, 600, 75798)]:
            speed = compute_orthogonal_speed(60000, amp, factor)
            self.assertAlmostEqual(measured * speed / old_speed, 60000, delta=1200)
        for bad in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                compute_orthogonal_speed(bad, 200, factor)
            with self.assertRaises(ValueError):
                compute_orthogonal_speed(30000, 200, bad)

    def test_latency_2d_orthogonal_speed_charts_and_reports(self) -> None:
        # Verify orthogonal speed calculation: amplify * speed * 0.50 ~= target_ops
        self.assertEqual(compute_orthogonal_speed(0, 200, 0.50), 0)
        self.assertEqual(compute_orthogonal_speed(30000, 64, 0.50), 938)
        self.assertEqual(compute_orthogonal_speed(30000, 128, 0.50), 469)
        self.assertEqual(compute_orthogonal_speed(30000, 200, 0.50), 300)
        self.assertEqual(compute_orthogonal_speed(90000, 200, 0.50), 900)

        scales = [("64M", 64), ("128M", 128), ("200M", 200)]
        loads = [("30k", 30000), ("60k", 60000), ("90k", 90000), ("Max", 0)]
        cells = []
        for s_idx, (slabel, amp) in enumerate(scales):
            for l_idx, (llabel, target) in enumerate(loads):
                spd = compute_orthogonal_speed(target, amp, 0.50)
                if slabel == "128M" and llabel == "90k":
                    # Simulate one invalid cell to verify graceful N/A handling
                    cells.append(
                        {
                            "scale_label": slabel,
                            "amplify": amp,
                            "load_label": llabel,
                            "target_ops_per_sec": target,
                            "speed": spd,
                            "status": "invalid",
                        }
                    )
                    continue
                ops = float(target) if target > 0 else 118000.0
                base_put99 = 3.5 + s_idx * 1.4 + l_idx * 2.3
                cur_put99 = base_put99 * (0.91 if l_idx < 3 else 0.94)
                base_get99 = 0.8 + s_idx * 0.5 + l_idx * 0.7
                cur_get99 = base_get99 * 0.88
                cells.append(
                    {
                        "scale_label": slabel,
                        "amplify": amp,
                        "load_label": llabel,
                        "target_ops_per_sec": target,
                        "speed": spd,
                        "status": "ok",
                        "base_ops_per_sec": ops,
                        "cur_ops_per_sec": ops * 1.02,
                        "base_put_p50_ms": 0.25 + l_idx * 0.2,
                        "cur_put_p50_ms": 0.23 + l_idx * 0.18,
                        "base_put_p99_ms": base_put99,
                        "cur_put_p99_ms": cur_put99,
                        "put_p99_delta_pct": round((cur_put99 - base_put99) / base_put99 * 100.0, 2),
                        "base_get_p50_ms": 0.16 + l_idx * 0.1,
                        "cur_get_p50_ms": 0.15 + l_idx * 0.09,
                        "base_get_p99_ms": base_get99,
                        "cur_get_p99_ms": cur_get99,
                        "get_p99_delta_pct": round((cur_get99 - base_get99) / base_get99 * 100.0, 2),
                    }
                )
        lat2d = {
            "profile": "fast25-toolagent",
            "base_short": "d29059c0",
            "head_short": "7472d4ea",
            "runs_per_cell": 1,
            "ops_per_clone_per_speed": 0.50,
            "scales": [s for s, _ in scales],
            "loads": [l for l, _ in loads],
            "cells": cells,
        }
        with tempfile.TemporaryDirectory() as td:
            c2d = generate_latency_2d_charts(lat2d, Path(td))
            self.assertEqual(set(c2d.keys()), {"latency_2d_curves", "latency_2d_heatmap"})
            for p in c2d.values():
                self.assertGreater(p.stat().st_size, 5000)

        run_with_2d = _sample_run(verdict="pass")
        run_with_2d["latency_2d"] = lat2d
        links = {
            "report_url": "https://example.com/REPORT.md",
            "chart_throughput": "https://example.com/tp.png",
            "chart_latency": "https://example.com/lat.png",
            "chart_memory_eviction": "https://example.com/mem.png",
            "chart_latency_2d_curves": "https://example.com/lat2d_curves.png",
            "chart_latency_2d_heatmap": "https://example.com/lat2d_heatmap.png",
        }
        issue_body = render_tracking_issue_body("2026-12", run_with_2d, [run_with_2d], links)
        self.assertIn("## Trend Charts (200M-Key Saturation Baseline)", issue_body)
        self.assertIn("## 2D Latency Matrix (Scale × Offered Load)", issue_body)
        self.assertIn("https://example.com/lat2d_curves.png", issue_body)
        self.assertIn("https://example.com/lat2d_heatmap.png", issue_body)
        self.assertNotIn("+-0.00", issue_body)
        comment_md = render_daily_comment(run_with_2d, deterministic_triage(run_with_2d), None, links)
        self.assertIn("2D Latency Matrix Table", comment_md)
        archive_md = render_archive_report(
            run_with_2d,
            deterministic_triage(run_with_2d),
            None,
            {"latency_2d_curves": "charts/latency_2d_curves.png", "latency_2d_heatmap": "charts/latency_2d_heatmap.png"},
            None,
        )
        self.assertIn("## 4. 2D Latency Matrix (Scale × Offered Load)", archive_md)

        # End-to-end run_latency_2d_matrix() execution test (exercises _lat_ms + reuse + paced calls)
        from unittest import mock

        fake_art = mock.MagicMock()
        bench_cfg_2d = {
            "speed": 0,
            "latency_2d": {
                "enabled": True,
                "profile": "fast25-toolagent",
                "runs": 3,
                "ops_per_clone_per_speed": 0.50,
                "scales": [
                    {"label": "64M", "amplify": 64, "segment_bytes": 21474836480, "eviction_high_watermark_ratio": 0.8, "allow_eviction": True},
                    {"label": "200M", "amplify": 200, "segment_bytes": 21474836480, "eviction_high_watermark_ratio": 0.8, "allow_eviction": True},
                ],
                "loads": [
                    {"label": "30k", "target_ops_per_sec": 30000},
                    {"label": "Max", "target_ops_per_sec": 0},
                ],
            },
        }
        existing_main = {
            "fast25-toolagent": {
                "amplify": 200,
                "segment_bytes": 21474836480,
                "eviction_high_watermark_ratio": 0.8,
                "runs": 3,
                "paired_p99": {"put": {"mean_pct": -6, "ci95_pct": [-8, -4]}},
                "allow_eviction": True,
                "base_ops_per_sec": 110000.0,
                "cur_ops_per_sec": 116000.0,
                "base_keys_per_sec": 1700000.0,
                "cur_keys_per_sec": 1800000.0,
                "base_put_p50_ms": 2.1,
                "cur_put_p50_ms": 2.0,
                "base_put_p99_ms": 15.0,
                "cur_put_p99_ms": 14.0,
                "put_p99_delta_pct": -6.67,
                "base_get_p50_ms": 0.9,
                "cur_get_p50_ms": 0.85,
                "base_get_p99_ms": 5.0,
                "cur_get_p99_ms": 4.0,
                "get_p99_delta_pct": -20.0,
                "base_exist_p99_ms": 4.8,
                "cur_exist_p99_ms": 3.9,
            }
        }
        fake_rep = {
            "runs": 3,
            "runs_put_p99_us": [4000, 4100, 4200],
            "runs_get_p99_us": [900, 900, 900],
            "completed_ops_per_second": 29500.0,
            "ops_per_second": 31500.0,
            "runs_ops_per_second": [31000, 31500, 31500],
            "missed_deadlines": 42,
            "keys_per_second": 480000.0,
            "put_latency_us": {"p50": 210.0, "p99": 4100.0},
            "get_latency_us": {"p50": 160.0, "p99": 900.0},
            "exist_latency_us": {"p50": 150.0, "p99": 850.0},
        }
        with tempfile.TemporaryDirectory() as td, mock.patch(
            "scripts.run_daily.run_ab_profile", side_effect=[
                ("pass", fake_rep, dict(fake_rep, ops_per_second=30000, runs_ops_per_second=[29900, 30000, 37911]), {}),
                ("pass", fake_rep, dict(fake_rep, runs_get_p99_us=[810, 900, 990]), {}),
                ("pass", dict(fake_rep, ops_per_second=28500, runs_ops_per_second=[28500, 28500, 29000]), fake_rep, {}),
            ]
        ) as m_ab, mock.patch("scripts.run_daily.pick_free_port_base", side_effect=lambda p, **kw: p):
            res_2d = run_latency_2d_matrix(
                base_art=fake_art,
                head_art=fake_art,
                bench_cfg=bench_cfg_2d,
                base_short="d29059c0",
                head_short="7472d4ea",
                work_dir=Path(td),
                base_port=21300,
                existing_profile_summaries=existing_main,
            )
            self.assertIsNotNone(res_2d)
            assert res_2d is not None
            self.assertEqual(len(res_2d["cells"]), 4)
            # (200M, Max) reused main gate, so run_ab_profile called only 3 times
            self.assertEqual(m_ab.call_count, 3)
            self.assertTrue(all(call.kwargs["runs_override"] == 3 for call in m_ab.call_args_list))
            self.assertTrue(all(c["status"] == "ok" for c in res_2d["cells"]))
            self.assertEqual(res_2d["cells"][0]["cur_put_p99_ms"], 4.1)
            off, unpaced, boundary, reused = res_2d["cells"]
            self.assertTrue(reused["reused_main_gate"])
            self.assertTrue(reused["comparable"])
            self.assertIsNone(reused["read_evicted_verdict"])
            self.assertEqual(reused["base_op_samples"], {})
            self.assertEqual(reused["op_samples"], {})
            self.assertFalse(reused["off_target"])
            self.assertIsNone(reused["base_missed_deadlines"])
            self.assertEqual(reused["base_runs_ops_per_sec"], [])
            self.assertTrue(off["off_target"])
            self.assertEqual(off["cur_target_error_pct"], 0)
            self.assertEqual(off["worst_target_error_pct"], 26.37)
            self.assertEqual(off["worst_target_error_side"], "cur")
            self.assertEqual(off["base_runs_ops_per_sec"], [31000.0, 31500.0, 31500.0])
            self.assertEqual(off["cur_runs_ops_per_sec"], [29900.0, 30000.0, 37911.0])
            self.assertEqual(off["base_ops_per_sec"], 31500)
            self.assertEqual(off["cur_missed_deadlines"], 42)
            self.assertIsNone(unpaced["base_target_error_pct"])
            self.assertIsNone(unpaced["worst_target_error_side"])
            self.assertFalse(unpaced["off_target"])
            self.assertFalse(boundary["off_target"])
            table = _latency_2d_section(res_2d, collapsible=False)
            self.assertIn("3 A/B pairs", table)
            self.assertIn("-6.00% [-8.00%, -4.00%]", table)
            self.assertIn("+0.00% [-24.84%, +24.84%]", table)
            self.assertIn("CI unavailable", table)
            self.assertIn("+5.00% → +0.00% **Off target** (worst +26.37%) [cur]", table)
            self.assertIn("-5.00% → +5.00% |", table)
            self.assertIn("42 → 42 |", table)
            generate_latency_2d_charts(res_2d, Path(td))
            bench_cfg_2d["latency_2d"]["scales"][1]["loads"] = ["Max"]
            with mock.patch(
                "scripts.run_daily.run_ab_profile",
                side_effect=[("pass", fake_rep, fake_rep, {}), ("pass", fake_rep, fake_rep, {})],
            ) as m_ab_skip:
                res_skip = run_latency_2d_matrix(
                    base_art=fake_art,
                    head_art=fake_art,
                    bench_cfg=bench_cfg_2d,
                    base_short="d29059c0",
                    head_short="7472d4ea",
                    work_dir=Path(td) / "skip",
                    base_port=21400,
                    existing_profile_summaries=existing_main,
                )
            self.assertEqual(m_ab_skip.call_count, 2)
            assert res_skip is not None
            self.assertEqual([c["status"] for c in res_skip["cells"]], ["ok", "ok", "skipped", "ok"])
            self.assertNotIn("200M` (`amplify=200`) | `30k`", _latency_2d_section(res_skip, collapsible=False))
            generate_latency_2d_charts(res_skip, Path(td) / "skip")
            # Invalid string `loads: "Max"` must raise instead of silently skipping all loads
            bench_cfg_2d["latency_2d"]["scales"][1]["loads"] = "Max"
            with self.assertRaisesRegex(ValueError, "non-empty list"):
                run_latency_2d_matrix(fake_art, fake_art, bench_cfg_2d, "a", "b", Path(td) / "bad", 21500)
            bench_cfg_2d["latency_2d"]["scales"][1]["loads"] = ["BOGUS"]
            with self.assertRaisesRegex(ValueError, "unknown load"):
                run_latency_2d_matrix(fake_art, fake_art, bench_cfg_2d, "a", "b", Path(td) / "bad2", 21500)
            bench_cfg_2d["latency_2d"]["scales"][1]["loads"] = ["Max"]
            bench_cfg_2d["latency_2d"]["runs"] = 2
            with self.assertRaisesRegex(ValueError, "positive odd"):
                run_latency_2d_matrix(fake_art, fake_art, bench_cfg_2d, "a", "b", Path(td), 21300)

    def test_tracker_polish_fixes(self) -> None:
        from unittest import mock
        from scripts.plot_trends import _resolve_trend_annotations

        # 1. Reused main-gate cell inherits read_evicted_verdict / comparable / op_samples
        fake_art = mock.MagicMock()
        bench_cfg_2d = {
            "speed": 0,
            "latency_2d": {
                "enabled": True,
                "profile": "fast25-toolagent",
                "runs": 3,
                "ops_per_clone_per_speed": 0.632,
                "scales": [
                    {"label": "200M", "amplify": 200, "segment_bytes": 1, "eviction_high_watermark_ratio": 0.8, "allow_eviction": True, "loads": ["Max"]},
                ],
                "loads": [{"label": "Max", "target_ops_per_sec": 0}],
            },
        }
        existing_incomp = {
            "fast25-toolagent": {
                "amplify": 200,
                "segment_bytes": 1,
                "eviction_high_watermark_ratio": 0.8,
                "runs": 3,
                "allow_eviction": True,
                "base_op_samples": {"put": 1000, "get": 2000},
                "op_samples": {"put": 1005, "get": 1995},
                "gate_summary": {"read_evicted_verdict": "regression"},
                "paired_p99": {},
            }
        }
        with tempfile.TemporaryDirectory() as td:
            res = run_latency_2d_matrix(
                fake_art, fake_art, bench_cfg_2d, "aaaa", "bbbb", Path(td), 21300,
                existing_profile_summaries=existing_incomp,
            )
            assert res is not None
            cell = res["cells"][0]
            self.assertTrue(cell["reused_main_gate"])
            self.assertFalse(cell["comparable"])
            self.assertEqual(cell["read_evicted_verdict"], "regression")
            self.assertEqual(cell["base_op_samples"], {"put": 1000, "get": 2000})
            self.assertEqual(cell["op_samples"], {"put": 1005, "get": 1995})

        # 2. Heatmap leaves uncertain (CI spans 0) cells uncolored (NaN in image array)
        lat2d_sig = {
            "profile": "fast25-toolagent",
            "base_short": "aaaa",
            "head_short": "bbbb",
            "runs_per_cell": 3,
            "scales": ["64M"],
            "loads": ["30k", "Max"],
            "cells": [
                {
                    "scale_label": "64M", "amplify": 64, "load_label": "30k",
                    "target_ops_per_sec": 30000, "speed": 742, "status": "ok",
                    "comparable": True, "off_target": False,
                    "base_ops_per_sec": 30000.0, "cur_ops_per_sec": 30000.0,
                    "base_put_p99_ms": 5.0, "cur_put_p99_ms": 6.0, "put_p99_delta_pct": 20.0,
                    "base_get_p99_ms": 1.0, "cur_get_p99_ms": 1.2, "get_p99_delta_pct": 20.0,
                    "paired_p99": {
                        "put": {"mean_pct": 20.0, "ci95_pct": [-10.0, 50.0]},  # uncertain
                        "get": {"mean_pct": 20.0, "ci95_pct": [15.0, 25.0]},   # significant
                    },
                },
                {
                    "scale_label": "64M", "amplify": 64, "load_label": "Max",
                    "target_ops_per_sec": 0, "speed": 0, "status": "ok",
                    "comparable": True, "off_target": False,
                    "base_ops_per_sec": 120000.0, "cur_ops_per_sec": 120000.0,
                    "base_put_p99_ms": 8.0, "cur_put_p99_ms": 8.2, "put_p99_delta_pct": 2.5,
                    "base_get_p99_ms": 1.6, "cur_get_p99_ms": 1.7, "get_p99_delta_pct": 6.25,
                    "paired_p99": {
                        "put": {"mean_pct": 2.5, "ci95_pct": [1.0, 4.0]},      # significant
                        "get": {"mean_pct": 6.25, "ci95_pct": [-5.0, 17.5]},   # uncertain
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td, mock.patch("matplotlib.figure.Figure.savefig", autospec=True) as save:
            import numpy as np

            generate_latency_2d_charts(lat2d_sig, Path(td))
            heat_fig = save.call_args_list[-1].args[0]
            put_arr = heat_fig.axes[0].images[0].get_array()
            get_arr = heat_fig.axes[1].images[0].get_array()
            self.assertTrue(np.ma.is_masked(put_arr[0, 0]) or math.isnan(float(put_arr[0, 0])))
            self.assertAlmostEqual(float(put_arr[0, 1]), 2.5)
            self.assertAlmostEqual(float(get_arr[0, 0]), 20.0)
            self.assertTrue(np.ma.is_masked(get_arr[0, 1]) or math.isnan(float(get_arr[0, 1])))

        # 3. Recent Runs table disambiguates same-date runs and mismatched head_date
        r_normal = _sample_run(verdict="pass", date="2026-12-16", base="1111111100000000", head="2222222200000000")
        r_normal["head_date"] = "2026-12-16"
        r_normal["timestamp"] = "2026-12-16T23:00:10+08:00"
        r_catchup = _sample_run(verdict="inconclusive", date="2026-12-19", base="2222222200000000", head="3333333300000000")
        r_catchup["head_date"] = "2026-12-18"
        r_catchup["timestamp"] = "2026-12-19T00:26:48+08:00"
        r_nightly = _sample_run(verdict="pass", date="2026-12-19", base="3333333300000000", head="4444444400000000")
        r_nightly["head_date"] = "2026-12-19"
        r_nightly["timestamp"] = "2026-12-19T23:00:06+08:00"
        r_nightly["archive_key"] = "2026-12-19-230006"
        body = render_tracking_issue_body("2026-12", r_nightly, [r_normal, r_catchup, r_nightly], {})
        self.assertIn("| `2026-12-16` |", body)
        self.assertIn("| `2026-12-19 00:26` (head `12-18`) |", body)
        self.assertIn("| `2026-12-19 23:00` |", body)

        # 4. Trend chart annotations resolve by head_short / date / interpolation and ignore out-of-range
        pts = [
            {"date": "2026-12-14", "sha": "aaaa1111", "run_id": None},
            {"date": "2026-12-16", "sha": "bbbb2222", "run_id": "r1"},
            {"date": "2026-12-19", "sha": "cccc3333", "run_id": "r2"},
        ]
        xs = [0.0, 2.0, 5.0]
        resolved = _resolve_trend_annotations(
            [
                {"head_short": "bbbb2222", "label": "PR #1"},
                {"date": "2026-12-17", "label": "Midpoint"},
                {"date": "2026-12-25", "label": "Future ignored"},
            ],
            pts,
            xs,
        )
        self.assertEqual(resolved, [(2.0, "PR #1"), (3.0, "Midpoint")])
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "history.jsonl"
            for r in (r_normal, r_catchup, r_nightly):
                upsert_history_atomic(hp, r)
            out = generate_trend_charts(
                hp,
                Path(td) / "charts",
                annotations=[{"head_short": "44444444", "label": "PR #6678: TCP pool"}],
            )
            self.assertEqual(set(out.keys()), {"throughput", "latency", "memory_eviction"})
            for p in out.values():
                self.assertGreater(p.stat().st_size, 5000)

    def test_review_fixes_safety_and_budget(self) -> None:
        from unittest import mock
        from scripts.run_daily import _lat_ms, _replay_pending_notifications, _save_pending_notifications, _load_pending_notifications

        # P2-4: _lat_ms returns None when op sample count is 0 or latency missing
        self.assertIsNone(_lat_ms({"get_ops": 0, "get_latency_us": {"p99": 0.0}}, "get", "p99"))
        self.assertIsNone(_lat_ms({"get_ops": 10, "get_latency_us": {}}, "get", "p99"))
        self.assertEqual(_lat_ms({"get_ops": 10, "get_latency_us": {"p99": 1250.0}}, "get", "p99"), 1.25)

        # P1-3: sync_upstream refuses to delete pre-existing non-empty dir without .git
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            src = work / "mooncake-src"
            src.mkdir(parents=True)
            keep = src / "keep.txt"
            keep.write_text("do-not-delete", encoding="utf-8")
            cfg = {
                "paths": {
                    "work_dir": str(work),
                    "build_tmp_dir": str(work / "tmp"),
                    "ccache_dir": str(work / "ccache"),
                    "fetchcontent_dir": str(work / "fc"),
                },
                "upstream": {"url": "https://example.invalid/repo.git", "branch": "main"},
                "build": {"build_type": "Release", "cxx_flags": "-O2", "c_flags": "-O2", "store_use_jemalloc": False, "jobs": 1},
            }
            bm = BuildManager(cfg)
            with self.assertRaisesRegex(RuntimeError, "refusing to delete"):
                bm.sync_upstream()
            self.assertTrue(keep.is_file())
            self.assertEqual(keep.read_text(encoding="utf-8"), "do-not-delete")

        # P1-2: pending notification replay keeps failed items and removes succeeded ones
        with tempfile.TemporaryDirectory() as td:
            qpath = Path(td) / "pending.json"
            items = [
                {"tracker_sha": "aaa", "month_str": "2026-12", "comment_key": "2026-12-19", "tracking_body": "t", "daily_comment": "c", "regression_alert": None, "alert_marker": "m", "ensure_pages": False},
                {"tracker_sha": "bbb", "month_str": "2026-12", "comment_key": "2026-12-19-230000", "tracking_body": "t2", "daily_comment": "c2", "regression_alert": None, "alert_marker": "m2", "ensure_pages": False},
            ]
            _save_pending_notifications(qpath, items)
            with mock.patch("scripts.run_daily.publish_to_upstream_issue", side_effect=[{"ok": 1}, RuntimeError("transient")]):
                _replay_pending_notifications(qpath, {"tracker": {"repo": "o/r"}}, "tok")
            left = _load_pending_notifications(qpath)
            self.assertEqual([x["tracker_sha"] for x in left], ["bbb"])


    def test_master_malloc_conf_and_host_memory_snapshot(self) -> None:
        mconf = "background_thread:true,thp:never,metadata_thp:auto"
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            echo_env = tmp / "echo_env.py"
            echo_env.write_text(
                "#!/usr/bin/env python3\nimport os\nprint(os.environ.get('MALLOC_CONF', ''))\n",
                encoding="utf-8",
            )
            echo_env.chmod(0o755)

            # 1) _make_exec_wrapper injects env_overrides in both pid_file (.py) and shell modes
            pid_file = tmp / "m.pids"
            lock_file = tmp / "m.lock"
            lock_file.write_text("1", encoding="utf-8")
            py_wrap = _make_exec_wrapper(
                echo_env,
                None,
                tmp / "w1",
                "cur-master",
                pid_file=pid_file,
                lock_file=lock_file,
                env_overrides={"MALLOC_CONF": mconf},
            )
            cp_py = subprocess.run([str(py_wrap)], capture_output=True, text=True, check=True)
            self.assertEqual(cp_py.stdout.strip(), mconf)

            sh_wrap = _make_exec_wrapper(
                echo_env,
                None,
                tmp / "w2",
                "cur-master-sh",
                env_overrides={"MALLOC_CONF": mconf},
            )
            cp_sh = subprocess.run([str(sh_wrap)], capture_output=True, text=True, check=True)
            self.assertEqual(cp_sh.stdout.strip(), mconf)

            # Wrapper without env_overrides does not leak MALLOC_CONF
            clean_wrap = _make_exec_wrapper(echo_env, None, tmp / "w3", "bench")
            cp_clean = subprocess.run(
                [str(clean_wrap)],
                capture_output=True,
                text=True,
                check=True,
                env=sanitized_subprocess_env(),
            )
            self.assertEqual(cp_clean.stdout.strip(), "")

            with self.assertRaises(ValueError):
                _make_exec_wrapper(echo_env, None, tmp / "w4", "bad", env_overrides={"BAD;KEY": "1"})

            # 2) host_memory_snapshot parses THP, buddyinfo order>=9, and NUMA meminfo
            sys_root = tmp / "sys"
            proc_root = tmp / "proc"
            thp_dir = sys_root / "kernel" / "mm" / "transparent_hugepage"
            thp_dir.mkdir(parents=True)
            (thp_dir / "enabled").write_text("[always] madvise never\n", encoding="utf-8")
            (thp_dir / "defrag").write_text("always defer [madvise] never\n", encoding="utf-8")
            n0_dir = sys_root / "devices" / "system" / "node" / "node0"
            n0_dir.mkdir(parents=True)
            (n0_dir / "meminfo").write_text("Node 0 MemFree:       10485760 kB\n", encoding="utf-8")
            proc_root.mkdir(parents=True)
            # order 9 = 512 * 2MiB = 1.0 GiB, order 10 = 512 * 4MiB = 2.0 GiB -> 3.0 GiB
            (proc_root / "buddyinfo").write_text(
                "Node 0, zone   Normal 1 2 3 4 5 6 7 8 9 512 512\n",
                encoding="utf-8",
            )
            snap = host_memory_snapshot(0, sys_root=sys_root, proc_root=proc_root)
            self.assertEqual(snap["thp_enabled"], "always")
            self.assertEqual(snap["thp_defrag"], "madvise")
            self.assertEqual(snap["master_numa_node"], 0)
            self.assertEqual(snap["node_free_gib"], 10.0)
            self.assertEqual(snap["node_order9_plus_gib"], 3.0)

            # Graceful fallback when sysfs/procfs paths do not exist
            empty_snap = host_memory_snapshot(0, sys_root=tmp / "missing_sys", proc_root=tmp / "missing_proc")
            self.assertIsNone(empty_snap["thp_enabled"])
            self.assertIsNone(empty_snap["node_order9_plus_gib"])

            # 3) render_report includes host_env concisely and handles missing host_env
            rec = _sample_run()
            rec["host_env"] = {
                "jemalloc_version": "5.2.1_0",
                "thp_enabled": "always",
                "thp_defrag": "madvise",
                "master_numa_node": 0,
                "node_free_gib": 580.0,
                "node_order9_plus_gib": 276.1,
            }
            comment = render_daily_comment(rec, "triage", None, {})
            self.assertIn("jemalloc 5.2.1_0, THP=always/madvise, node0 >=2MiB=276.1/580.0 GiB", comment)
            full_md = render_archive_report(rec, "triage", None, {}, None)
            self.assertIn("jemalloc 5.2.1_0, THP=always/madvise, node0 >=2MiB=276.1/580.0 GiB", full_md)

            # 4) run_observed_pass injects MALLOC_CONF only into master process, never bench
            from scripts.perf_profiler import run_observed_pass
            master_seen = tmp / "master_env.txt"
            bench_seen = tmp / "bench_env.txt"
            fake_master = tmp / "fake_master.py"
            fake_master.write_text(
                "#!/usr/bin/env python3\n"
                "import os, time\n"
                f"tmp_p = {str(master_seen)!r} + '.tmp'\n"
                "with open(tmp_p, 'w') as fh:\n"
                "    fh.write(os.environ.get('MALLOC_CONF', ''))\n"
                f"os.replace(tmp_p, {str(master_seen)!r})\n"
                "time.sleep(30)\n",
                encoding="utf-8",
            )
            fake_master.chmod(0o755)
            fake_bench = tmp / "fake_bench.py"
            fake_bench.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys, time\n"
                f"open({str(bench_seen)!r}, 'w').write(os.environ.get('MALLOC_CONF', ''))\n"
                f"deadline = time.monotonic() + 5.0\n"
                f"while not os.path.exists({str(master_seen)!r}) and time.monotonic() < deadline:\n"
                "    time.sleep(0.02)\n"
                "rf = [a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--result_file=')][0]\n"
                "open(rf, 'w').write(json.dumps({'ops_per_second': 100.0}))\n",
                encoding="utf-8",
            )
            fake_bench.chmod(0o755)
            prof_cfg = {
                "name": "fast25-toolagent",
                "amplify": 2,
                "segment_bytes": 1024,
                "eviction_high_watermark_ratio": 0.8,
                "allow_eviction": True,
            }
            bench_cfg = {
                "seed": 42,
                "speed": 0,
                "rpc_threads": 2,
                "eviction_worker_threads": 1,
                "clone_spread_us": 0,
                "rpc_timeout_ms": 1000,
                "master_numa_node": None,
                "bench_numa_node": None,
                "master_malloc_conf": mconf,
                "stop_timeout_sec": 1,
            }
            with mock.patch("scripts.perf_profiler._wait_ready", return_value=None):
                run_observed_pass(
                    master_bin=fake_master,
                    bench_bin=fake_bench,
                    profile_dir=tmp,
                    profile_cfg=prof_cfg,
                    bench_cfg=bench_cfg,
                    out_dir=tmp / "obs",
                    rpc_port=51290,
                    metrics_port=52290,
                )
            self.assertEqual(master_seen.read_text(encoding="utf-8"), mconf)
            self.assertEqual(bench_seen.read_text(encoding="utf-8"), "")


if __name__ == "__main__":
    unittest.main()
