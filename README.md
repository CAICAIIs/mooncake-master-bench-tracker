# Mooncake Master Benchmark Tracker

Automated A/B performance regression tracker, memory/eviction telemetry collector, CPU hotspot profiler, and English GitHub Issue reporter for [kvcache-ai/Mooncake](https://github.com/kvcache-ai/Mooncake) Master, powered by upstream [`master_trace_bench`](https://github.com/kvcache-ai/Mooncake/pull/5893).

## Architecture

- **Clean A/B Regression Gate (200M-Key Scale)**: Directly invokes upstream `master_trace_runner.py` and `master_trace_gate.py` at 200M-key scale (`amplify=200` eviction profiles + `amplify=187` no-evict cold-fill) with interleaved base/current runs, noise-aware statistical gating (`pass` / `regression` / `inconclusive` / `invalid`), and automatic regression confirmation + bounded `git bisect` across `mooncake-store/` & `mooncake-common/` commits.
- **Orthogonal 2D Latency Matrix (`Scale × Offered Load`)**: Runs an independent `64M / 128M / 200M` × `30k / 60k / 90k / Max Ops/s` latency matrix (scaling `--speed` inversely with `amplify` so Scale and Offered QPS stay decoupled), rendered as dedicated faceted Throughput–Latency curves and a 2D `Put/Get p99` delta heatmap strictly separated from the 200M saturation trend charts.
- **Uncontaminated Profiling & Telemetry Pass**: Runs a separate post-gate observation pass per side to collect `/proc/<pid>/status` peak RSS (`B/key`), Prometheus `/metrics` utilization and allocation failures, `[EVICT-RESULT]` eviction pass latency & scan amplification, and rootless 99Hz `SIGPROF` call-stack sampling (`libstack_sampler.so`) -> subsystem CPU breakdown & interactive Diff FlameGraph SVGs.
- **Rolling Monthly Upstream Tracking Issue**: Maintains one rolling monthly tracking issue in `kvcache-ai/Mooncake` (live dashboard + trend charts in the issue body, daily English A/B comment appended) plus standalone alert issues only when a confirmed `REGRESSION` occurs.
- **Schedule Flexibility**: Configured in `config/bench.yaml` and `deploy/crontab.example` for daily `23:00 CST` runs during initial soak testing; switching to weekly requires only changing the cron schedule and `schedule_mode`.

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
