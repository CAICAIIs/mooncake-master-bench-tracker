"""Instrument only the tracker's disposable diagnostic checkout."""
from pathlib import Path


def _replace(text: str, anchor: str, replacement: str) -> str:
    if text.count(anchor) != 1:
        raise ValueError(f"unsupported timeline source layout at {anchor!r}")
    return text.replace(anchor, replacement)


# Each clone owns its sample vectors. Store cumulative end offsets per second
# instead of another timestamp for every operation. Merge only after join.
_RECORD = """
    const auto timeline_epoch_us = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    const auto record_end = [&](std::vector<size_t>& ends, size_t count) {
        const auto second = std::chrono::duration_cast<std::chrono::seconds>(
            std::chrono::steady_clock::now() - started).count();
        ends.resize(static_cast<size_t>(second) + 1, count - 1);
        ends.back() = count;
    };
"""

_SUMMARY = """
    result["timeline_epoch_us"] = Json::Int64(timeline_epoch_us);
    auto& windows = result["timeline"];
    windows = Json::Value(Json::arrayValue);
    const auto merge_windows = [&](const char* op, const auto& values,
                                   const auto& offsets) {
        size_t length = 0;
        for (const auto& ends : offsets) length = std::max(length, ends.size());
        for (size_t s = 0; s < length; ++s) {
            std::vector<double> samples;
            for (size_t i = 0; i < offsets.size(); ++i) {
                const auto& ends = offsets[i];
                if (s >= ends.size()) continue;
                const size_t first = s == 0 ? 0 : ends[s - 1];
                samples.insert(samples.end(), values[i].begin() + first,
                               values[i].begin() + ends[s]);
            }
            if (samples.empty()) continue;
            const auto summary = Summarize(std::move(samples));
            auto& item = windows[static_cast<Json::ArrayIndex>(s)][op];
            item["count"] = Json::UInt64(summary.count);
            item["p99_us"] = summary.p99;
        }
    };
"""


def instrument(checkout: Path) -> None:
    store = checkout / "mooncake-store"
    bench = store / "benchmarks/master_trace_bench.cpp"
    route = store / "include/metadata/object_route.h"
    metrics = store / "src/master_metric_manager.cpp"
    counter = store / "include/tracker_slot_growth.h"
    for path in (bench, route, metrics, counter):
        if path.resolve() != checkout.resolve() / path.relative_to(checkout):
            raise ValueError(f"unexpected symlink in timeline path: {path}")
    start = "    const auto started = std::chrono::steady_clock::now();"
    declarations, merge = "", _SUMMARY
    source = bench.read_text()
    for op in ("put", "get", "exist"):
        declarations += f"    std::vector<std::vector<size_t>> {op}_ends(FLAGS_amplify);\n"
        push = f"{op}_latencies[clone].push_back(us);"
        source = _replace(source, push, push + f"\n                            record_end({op}_ends[clone], {op}_latencies[clone].size());")
        merge += f'    merge_windows("{op}", {op}_latencies, {op}_ends);\n'
    source = _replace(source, start, declarations + start + _RECORD)
    source = _replace(source, "    Json::Value result;", "    Json::Value result;" + merge)

    # Observe completed bucket growth under the existing stripe lock. Exclude
    # initial allocation. No logging or extra clock calls in this critical path.
    # Support both PR #6502 IncrementalNodeMap (transparent key) and legacy
    # std::unordered_map (std::string(key)); if upstream refactors ObjectRoute
    # further, skip only the optional growth counter so P99/RSS/eviction
    # timelines keep working with growth_available=False.
    insert_anchors = (
        "    const auto [it, created] = stripe.slots.try_emplace(key);",
        "    const auto [it, created] = stripe.slots.try_emplace(std::string(key));",
    )
    anchor = "    serialize_metric(allocator_metric_);"
    route_text: str | None = None
    metrics_text: str | None = None
    if route.is_file() and metrics.is_file():
        raw_route = route.read_text()
        matched_insert = next((a for a in insert_anchors if raw_route.count(a) == 1), None)
        raw_metrics = metrics.read_text()
        if matched_insert is not None and raw_metrics.count(anchor) == 1:
            route_text = _replace(
                raw_route,
                matched_insert,
                """    const auto old_buckets = stripe.slots.bucket_count();
"""
                + matched_insert
                + """
    if (old_buckets > 1 && stripe.slots.bucket_count() > old_buckets) {
        tracker_slot_growth.fetch_add(1, std::memory_order_relaxed);
    }""",
            )
            metrics_text = _replace(
                raw_metrics,
                anchor,
                anchor
                + """
    ss << "tracker_slot_growth_total "
       << tracker_slot_growth.load(std::memory_order_relaxed) << "\\n";""",
            )
        else:
            print(
                "[timeline] warning: optional slot-growth probe anchor not found; "
                "building diagnostic replay without growth counter",
                flush=True,
            )

    if route_text is not None and metrics_text is not None:
        with counter.open("x") as out:
            out.write("#pragma once\n#include <atomic>\ninline std::atomic<unsigned long long> tracker_slot_growth{0};\n")
        for path, text in ((route, route_text), (metrics, metrics_text)):
            path.write_text('#include "tracker_slot_growth.h"\n' + text)
    bench.write_text(source)
