import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.run_daily import run_timelines
from scripts.timeline import _p99_ms, _peak_window, align, plot
from scripts.timeline_probe import instrument


class TestTimeline(unittest.TestCase):
    def test_join_and_missing_data(self):
        bench = {
            "timeline_epoch_us": 100_000_000, "seconds": 2.5,
            "timeline": [{"put": {"count": 2, "p99_us": 501}}, None,
                         {"get": {"count": 3, "p99_us": 701}}],
            "put_ops": 2, "get_ops": 3, "exist_ops": 0,
        }
        points = [
            {"time": 99.9, "growth": 2},
            {"time": 100.1, "growth": 6, "keys": 50, "rss_bytes": 100, "thp_bytes": 0},
            {"time": 101.4, "growth": 8, "keys": 55, "rss_bytes": 110},
            {"time": 103, "growth": 8},
        ]
        events = [(90, 91, 1, 1), (100.7, 101.8, 5, 10)]
        data = align(bench, points, events)
        self.assertEqual(data["growth_intervals"], [[-.1, .1, 4], [.1, 1.4, 2]])
        self.assertEqual(data["eviction_intervals"], [[.7, 1.8, 5, 10]])
        self.assertEqual(data["samples"], [[.1, 50, 100, 0], [1.4, 55, 110, None]])
        self.assertEqual(_peak_window(data), (.701, 2, "get", 3))
        self.assertIsNone(_peak_window({"windows": [None, {"put": {"count": 0, "p99_us": 999}}]}))
        empty = align(bench, [], [])
        self.assertFalse(empty["growth_available"])
        with tempfile.TemporaryDirectory() as td:
            for i, series in enumerate((data, empty)):
                image = Path(td) / f"{i}.png"
                plot(series, "fixture", "test", image)
                self.assertGreater(image.stat().st_size, 5000)
        with self.assertRaisesRegex(ValueError, "incomplete put"):
            align(dict(bench, put_ops=3), points, events)

    def test_missing_samples_and_rounded_runtime(self):
        windows = [{"get": {"count": 0, "p99_us": 99000}}, {"get": {"count": 1, "p99_us": None}},
                   {"get": {"count": 2, "p99_us": 2000}}]
        for window in windows[:2]:
            self.assertTrue(math.isnan(_p99_ms(window, "get")))
        data = dict(windows=windows, duration_s=2, samples=[], growth_intervals=[],
                    eviction_intervals=[], growth_available=False)
        self.assertEqual(_peak_window(data), (2, 2, "get", 2))
        with patch("matplotlib.figure.Figure.savefig", autospec=True) as save:
            plot(data, "fixture", "test", Path("plot.png"))
            fig = save.call_args.args[0]
            self.assertEqual(fig.axes[0].get_xlim(), (0, 3))
            self.assertTrue(any("2–3 s" in t.get_text() for t in fig.texts))

    def test_overview_uses_same_operation_median(self):
        windows = [{"put": {"count": 200, "p99_us": v}, "get": {"count": 50, "p99_us": 50}}
                   for v in [1000, 3000, 1000]]
        data = dict(windows=windows, duration_s=3, samples=[], growth_intervals=[(.9, 1.1, 9)],
                    eviction_intervals=[(2, 2.3, 2, 3)], growth_available=True)
        with patch("matplotlib.figure.Figure.savefig", autospec=True) as save:
            plot(data, "fixture", "test", Path("plot.png"))
            fig = save.call_args.args[0]
            self.assertEqual(len(fig.axes), 2)
            labels = " ".join(t.get_text() for t in fig.texts)
            self.assertIn("3.0×", labels)
            self.assertIn("Peak precedes 1 eviction pass", labels)
            plot(data, "fixture", "test", Path("detail.png"), detail=True)
            detail_fig = save.call_args.args[0]
            self.assertEqual(len(detail_fig.axes), 5)
            self.assertEqual(detail_fig.axes[1].get_yscale(), "linear")

            burst_data = dict(
                data,
                growth_intervals=[(0.0, 0.2, 3077), (1.5, 1.7, 42)],
            )
            plot(burst_data, "fixture", "test", Path("detail-log.png"), detail=True)
            burst_fig = save.call_args.args[0]
            self.assertEqual(burst_fig.axes[1].get_yscale(), "log")
            self.assertTrue(any("(log)" in t.get_text() for t in burst_fig.texts))

    def test_diagnostic_isolation(self):
        builder = Mock()
        cfg = {"profiles": [{"name": "a"}, {"name": "b"}], "timeline_profiles": ["a", "b"]}
        with patch("scripts.run_daily.pick_free_port_base", return_value=21500), patch(
            "scripts.run_daily.run_observed_pass",
            side_effect=[RuntimeError("fixture"), {"timeline": {"windows": [1]}}],
        ) as observed:
            results = run_timelines(builder, "head", cfg, Path("out"), 21500)
            builder.ensure_built.assert_called_once_with("head", timeline=True)
            self.assertTrue(observed.call_args.kwargs["timeline"])
            self.assertEqual(results["a"]["status"], "replay_failed")
            self.assertEqual(results["b"]["windows"], [1])
            builder.ensure_built.side_effect = ValueError("unsupported upstream")
            self.assertEqual(run_timelines(builder, "head", cfg, Path("out"), 21500)["b"]["status"], "build_failed")
            self.assertEqual(run_timelines(builder, "head", {}, Path("out"), 21500), {})
            self.assertEqual(observed.call_count, 2)

    def test_probe_fails_before_writing_on_source_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bench = root / "mooncake-store/benchmarks/master_trace_bench.cpp"
            bench.parent.mkdir(parents=True)
            bench.write_text("unsupported source")
            with self.assertRaisesRegex(ValueError, "source layout"):
                instrument(root)
            self.assertEqual(bench.read_text(), "unsupported source")

    def test_probe_supports_incremental_node_map_legacy_and_graceful_fallback(self):
        bench_src = "\n".join([
            "    const auto started = std::chrono::steady_clock::now();",
            "put_latencies[clone].push_back(us);",
            "get_latencies[clone].push_back(us);",
            "exist_latencies[clone].push_back(us);",
            "    Json::Value result;",
        ])
        metrics_src = "    serialize_metric(allocator_metric_);\n"

        for route_line, expect_growth in (
            ("    const auto [it, created] = stripe.slots.try_emplace(key);\n", True),
            ("    const auto [it, created] = stripe.slots.try_emplace(std::string(key));\n", True),
            ("    // future refactored ObjectRoute without try_emplace\n", False),
        ):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                bench = root / "mooncake-store/benchmarks/master_trace_bench.cpp"
                route = root / "mooncake-store/include/metadata/object_route.h"
                metrics = root / "mooncake-store/src/master_metric_manager.cpp"
                counter = root / "mooncake-store/include/tracker_slot_growth.h"
                for p, content in ((bench, bench_src), (route, route_line), (metrics, metrics_src)):
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content)
                instrument(root)
                self.assertIn("timeline_epoch_us", bench.read_text())
                if expect_growth:
                    self.assertTrue(counter.is_file())
                    self.assertIn("tracker_slot_growth.fetch_add(1", route.read_text())
                    self.assertIn("tracker_slot_growth_total", metrics.read_text())
                else:
                    self.assertFalse(counter.exists())
                    self.assertEqual(route.read_text(), route_line)
                    self.assertEqual(metrics.read_text(), metrics_src)
