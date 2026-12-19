# Mooncake Master Benchmark Tracker

Automated A/B performance regression tracker, memory/eviction telemetry collector, CPU hotspot profiler, and English GitHub Issue reporter for [kvcache-ai/Mooncake](https://github.com/kvcache-ai/Mooncake) Master, powered by upstream [`master_trace_bench`](https://github.com/kvcache-ai/Mooncake/pull/5893).

## Architecture

- **Clean A/B Regression Gate (200M-Key Scale)**: Directly invokes upstream `master_trace_runner.py` and `master_trace_gate.py` at 200M-key scale (`amplify=200` eviction profiles + `amplify=187` no-evict cold-fill) with interleaved base/current runs, noise-aware statistical gating (`pass` / `regression` / `inconclusive` / `invalid`), and automatic regression confirmation + bounded `git bisect` across `mooncake-store/` & `mooncake-common/` commits.
- **2D latency matrix** runs ToolAgent at 64M and 128M keys across 30k, 60k, 90k and unpaced Max, plus unpaced Max at 200M (reused from the main A/B gate; paced 200M cells are skipped due to high eviction/growth variance and ~85 min runtime). Both builds use the same replay speed for each paced target. The curves use measured attempted ops/s. If any run misses the target by more than 5%, the heatmap shows the latency in gray and the table reports both deviations. This warning leaves the main gate unchanged.
  - Each cell runs three pairs in alternating order (A/B, B/A, A/B). Max can reuse a matching main run. The table retains median latencies and their relative change. It also shows the mean of the three paired P99 changes, each computed as `100 * (current / base - 1)`, with a two-sided 95% Student t interval. This estimates variability across runs of the same trace, assuming independent, roughly normal paired changes. With three pairs the estimate is preliminary. Intervals are per metric, with no adjustment for multiple comparisons.
  - Heatmap cells stay gray if the interval spans zero, disagrees with the median direction, or cannot be estimated (missing samples, fewer than three pairs or zero sample variance). Raw paired changes are saved in `summary.json`. These intervals do not change regression verdicts.
  - To recalibrate after a profile or seed change, use unsaturated runs. Take the median of `ops_per_second / (amplify * speed)` across scales and set `benchmark.latency_2d.ops_per_clone_per_speed`. Check a second load before deploying. Attempted ops include reads skipped after eviction. The matrix records missed pacing deadlines separately in `summary.json`.
- **Uncontaminated Profiling & Telemetry Pass**: Runs a separate post-gate observation pass per side to collect `/proc/<pid>/status` peak RSS (`B/key`), Prometheus `/metrics` utilization and allocation failures, `[EVICT-RESULT]` eviction pass latency & scan amplification, and rootless 99Hz `SIGPROF` call-stack sampling (`libstack_sampler.so`) -> subsystem CPU breakdown & interactive Diff FlameGraph SVGs.
- **Rolling Monthly Upstream Tracking Issue**: Maintains one rolling monthly tracking issue in `kvcache-ai/Mooncake` (live dashboard + trend charts in the issue body, daily English A/B comment appended) plus standalone alert issues only when a confirmed `REGRESSION` occurs.
- **Schedule Flexibility**: Configured in `config/bench.yaml` and `deploy/crontab.example` for daily `23:00 CST` runs during initial soak testing; switching to weekly requires only changing the cron schedule and `schedule_mode`.

## Diagnostic timeline

After the A/B suite, the tracker builds the current commit in a separate cache entry and runs each profile in `benchmark.timeline_profiles` once. The defaults cover ToolAgent with eviction and Qwen coldfill without eviction. Set the list to `[]` to skip this extra build and both replays. Smoke runs skip them automatically. Only the temporary diagnostic checkout receives the probes. If upstream code changes invalidate a probe, the report marks that replay unavailable.

Open the diagnostic charts in `reports/YYYY-MM-DD/REPORT.md`. The overview compares the largest one-second P99 to the median of the same operation’s valid one-second P99s for this replay. Expand the details for sample counts at the peak, memory, resident keys and growth counts. A spike overlapping a stripe expansion or eviction is a lead to investigate. The probes and page-table scans can affect timing, so the main gate continues to use clean binaries.

- P99 is computed over completed batches per second across all clones. Check each window's sample count in `summary.json` under `timelines`, especially for the partial last second. Empty windows have no latency estimate.
- `growth_intervals` contains [previous scrape time, current scrape time, number of SlotMap bucket increases]. The counter excludes initial allocation and measures growth frequency, not lock hold time.
- `eviction_intervals` contains [trigger time, result time, evicted objects, visited objects] from paired Master log events.
- All times are seconds relative to replay start. Samples include key count and RSS, plus Linux `AnonHugePages` from `smaps_rollup` at most once per second. Missing values stay null. AnonHugePages measures resident anonymous huge pages, not the number of splits.

## Quick Start

```bash
# 1. Create Python environment (uv)
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python pyyaml requests matplotlib

# 2. Build the rootless SIGPROF stack sampler
g++ -O2 -shared -fPIC -fno-omit-frame-pointer -pthread \
  profiler/stack_sampler.cpp -o profiler/libstack_sampler.so -ldl

# 3. Configure GitHub token (0600, never committed)
mkdir -p ~/.config/mooncake-bench
# Write a PAT with repo / issues scope to ~/.config/mooncake-bench/github.token

# 4. Run a full A/B benchmark & publish
.venv/bin/python scripts/run_daily.py --config config/bench.yaml
```

## Directory Layout

- `config/bench.yaml` — benchmark profiles, build flags, gate & issue settings
- `profiler/stack_sampler.cpp` — rootless `LD_PRELOAD` 99Hz `SIGPROF` frame-pointer sampler
- `scripts/` — build cache manager, suite orchestrator, profiler/flamegraph generator, trend plotter, triage engine, report renderer, and GitHub publisher
- `history/history.jsonl` — structured daily benchmark history for the active 200M-key scale cohort (legacy 2M-key runs archived in `history/archive-2m.jsonl`)
- `reports/YYYY-MM-DD/` — archived English reports, 200M trend charts, and 2D Scale × Load latency charts
- `docs/` — GitHub Pages root hosting interactive Diff FlameGraph SVGs
