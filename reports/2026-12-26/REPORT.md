# Mooncake Master Daily Benchmark Report — 2026-12-26 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`64d61c9e → 05c91adc`](https://github.com/kvcache-ai/Mooncake/compare/64d61c9e508a178f4d5260d0ca4239d362e6d38b...05c91adc0674d3b622154fc78076257279730dc5)
- **Run ID**: `daily-20261226-230008-64d61c9e_vs_05c91adc` | **Timestamp**: `2026-12-26T23:00:08+08:00` | **Duration**: `12215.2s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True, MALLOC_CONF=background_thread:true,thp:never,metadata_thp:auto), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM) (jemalloc 5.2.1_0, THP=always/madvise, node0 >=2MiB=276.7/563.3 GiB)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `64d61c9e` → `05c91adc` (10 commit(s) total; **0** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: No commits modified `mooncake-store/` or `mooncake-common/`; all profiles passed within expected noise bounds (`fast25-toolagent` Ops/s -3.92%, Put p99 +4.98%; `qwen-bailian-tob` Ops/s +2.00%, Put p99 -1.09%; `freeinference-agent` Ops/s +0.55%, Put p99 -1.08%; `qwen3.5-9b-coldfill` Ops/s +0.38%, Put p99 -0.10%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 54373 samples @ 99Hz): Top 3 named subsystems account for **46.8%** of on-CPU time — **Locking & Synchronization** (30.7%, -0.51pp), **Memory Allocator & MemOps** (8.2%, +0.15pp), **RPC & Coroutine (coro_rpc/asio)** (7.9%, +0.37pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `897.0 B/key` (+0.02%), peak RSS `123.002 GiB`, alloc_fail `0`, max evict pass `4731.7 ms`, scan ratio `1.57x`/`2.21x`
- `qwen-bailian-tob`: `892.9 B/key` (+0.01%), peak RSS `116.411 GiB`, alloc_fail `0`, max evict pass `3133.3 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `896.8 B/key` (-0.02%), peak RSS `135.972 GiB`, alloc_fail `0`, max evict pass `9922.2 ms`, scan ratio `6.05x`/`10.27x`
- `qwen3.5-9b-coldfill`: `884.4 B/key` (+0.00%), peak RSS `165.933 GiB`, alloc_fail `0`

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 188489.0 → 181093.0 (-3.92%, ±4.7%) | 2947110 → 2831460 (-3.92%) | 1.52 / 14.43 (+4.55% / +4.98%) | 0.68 / 1.67 (+3.66% / +1.03%) | 0.61 / 1.22 (+4.07% / +1.33%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 235884.0 → 240610.0 (+2.00%, ±2.4%) | 401791 → 409840 (+2.00%) | 1.25 / 3.46 (-1.80% / -1.09%) | 0.56 / 2.22 (-1.77% / -1.03%) | 0.54 / 2.20 (-2.00% / -0.99%) |
| `freeinference-agent` | 200 | ✅ PASS | 127352.0 → 128050.0 (+0.55%, ±1.8%) | 2777030 → 2792240 (+0.55%) | 1.56 / 14.43 (-0.83% / -1.08%) | 1.59 / 3.66 (-0.38% / -0.27%) | 0.79 / 2.35 (-0.63% / +0.51%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 29740.1 → 29853.7 (+0.38%, ±1.5%) | 3281350 → 3293880 (+0.38%) | 9.93 / 12.20 (-0.34% / -0.10%) | 3.09 / 3.95 (-0.45% / +0.74%) | 2.88 / 8.99 (-0.65% / -0.60%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 123.389 → 123.002 | 896.8 → 897.0 (+0.02%) | 84.5% → 84.2% | 4863.1 → 4731.7 (-2.70%) | 1.57x / 2.21x | 0 | +0.05pp |
| `qwen-bailian-tob` | 116.411 → 116.411 | 892.8 → 892.9 (+0.01%) | 80.1% → 80.1% | 3177.5 → 3133.3 (-1.39%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 132.318 → 135.972 | 897.0 → 896.8 (-0.02%) | 90.6% → 93.1% | 8325.0 → 9922.2 (+19.19%) | 6.05x / 10.27x | 0 | +0.03pp |
| `qwen3.5-9b-coldfill` | 165.944 → 165.933 | 884.4 → 884.4 (+0.00%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.10 (+0.26%)<br>+0.04% [-1.43%, +1.51%] | 0.14 / 0.65 (+0.31%)<br>-0.06% [-1.59%, +1.47%] | 106k → 107k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.20 / 3.44 (-0.03%)<br>-0.02% [-0.12%, +0.09%] | 0.14 / 0.68 (-0.44%)<br>-0.40% [-1.48%, +0.69%] | 249k → 250k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.21 / 3.73 (+0.05%)<br>+0.24% [-0.67%, +1.16%] | 0.15 / 0.71 (+0.00%)<br>-0.10% [-1.25%, +1.05%] | 439k → 439k |
| `64M` (`amplify=64`) | `Max` | `0` | 179,085 → 178,002 | — | 0.35 / 6.13 (+0.53%)<br>-1.27% [-14.97%, +12.42%] | 0.19 / 1.21 (-0.17%)<br>-0.29% [-1.96%, +1.38%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.19 / 3.13 (-0.06%)<br>+0.01% [-0.22%, +0.24%] | 0.14 / 0.68 (+0.30%)<br>+0.21% [-2.83%, +3.25%] | 105k → 105k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.21 / 3.48 (+0.61%)<br>+0.26% [-0.60%, +1.12%] | 0.15 / 0.72 (+0.00%)<br>+0.58% [-4.12%, +5.28%] | 244k → 245k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,931 | -0.08% → -0.08% | 0.24 / 3.80 (-0.18%)<br>-0.07% [-0.84%, +0.70%] | 0.16 / 0.77 (-0.90%)<br>-0.55% [-3.21%, +2.10%] | 432k → 427k |
| `128M` (`amplify=128`) | `Max` | `0` | 181,983 → 179,411 | — | 0.88 / 13.90 (+7.35%)<br>+5.60% [-21.97%, +33.17%] | 0.36 / 1.37 (-14.62%)<br>-6.78% [-53.58%, +40.02%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 188,489 → 181,093 | — | 1.52 / 14.43 (+4.98%)<br>+2.79% [-5.24%, +10.83%] | 0.68 / 1.67 (+1.03%)<br>+0.77% [-1.31%, +2.86%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-26/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=53597 / cur=54373 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **30.71%** | 31.22% | -0.51pp |
| Other / System | **27.34%** | 26.87% | +0.48pp |
| Memory Allocator & MemOps | **8.20%** | 8.05% | +0.15pp |
| RPC & Coroutine (coro_rpc/asio) | **7.88%** | 7.52% | +0.37pp |
| Route / Hash / Table | **7.49%** | 7.59% | -0.09pp |
| Read & Exist Path (Exist/Get/Lease) | **7.09%** | 6.81% | +0.28pp |
| Write Path (PutStart/PutEnd) | **2.81%** | 2.96% | -0.15pp |
| Metrics & Observability | **2.78%** | 2.87% | -0.10pp |
| Eviction | **2.32%** | 2.63% | -0.31pp |
| Allocator & Placement | **2.16%** | 2.35% | -0.19pp |
| Serialization (struct_pack) | **1.22%** | 1.13% | +0.08pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  20.07   80.38    +0.77  [libc.so.6]
  12.50   12.50    -0.03  pthread_rwlock_unlock@GLIBC_2.2.5
  11.56   11.56    -0.28  pthread_rwlock_rdlock@@GLIBC_2.34
   3.58    3.68    -0.14  [libjemalloc.so.2]
   3.24    6.31    +0.10  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.08    3.08    -0.15  pthread_mutex_lock@@GLIBC_2.2.5
   2.94    2.94    +0.15  sendmsg@@GLIBC_2.2.5
   2.83    2.96    -0.01  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.11    3.87    +0.12  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   2.09    2.09    -0.02  pthread_mutex_unlock@@GLIBC_2.2.5
   1.64    1.64    -0.12  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.62    1.62    +0.16  epoll_wait@@GLIBC_2.3.2
   1.44    1.44    +0.02  mooncake::StorageUsageTracker::GetUsage() const
   1.34    4.08    -0.06  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.30    1.80    -0.04  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  47.76    0.01    +0.58  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  46.89    0.21    +0.70  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  46.56    0.10    +0.74  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  20.81    0.12    +0.03  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  15.34    0.13    +0.60  mooncake::WeightStoreManager::ResolveImportMemberTier(mooncake::TenantId const&, std::string, std...
  11.60    0.02    -0.18  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  11.33    0.19    +0.05  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  11.28    0.01    -0.20  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  11.27    0.05    -0.20  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
   8.55    0.00    -1.19  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
   8.40    0.09    -1.19  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
   8.21    0.38    -1.16  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   7.05    1.11    -0.98  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   6.36    0.24    -0.08  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   6.31    3.24    +0.06  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.77   19.30   20.07  [libc.so.6]
   +0.16    1.46    1.62  epoll_wait@@GLIBC_2.3.2
   +0.15    2.79    2.94  sendmsg@@GLIBC_2.2.5
   +0.12    1.98    2.11  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   +0.10    0.35    0.45  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0] [clone .constprop.0]
   +0.10    3.15    3.24  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   +0.10    1.02    1.12  malloc
   +0.09    0.52    0.61  pthread_mutex_trylock@GLIBC_2.2.5
   +0.07    0.60    0.68  [vdso]
   +0.07    0.65    0.72  std::optional<mooncake::route::Guard<(mooncake::LockMode)1> > mooncake::route::ObjectRoute::Acqui...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.35    0.35    0.00  clock_nanosleep@@GLIBC_2.17
   -0.28   11.83   11.56  pthread_rwlock_rdlock@@GLIBC_2.34
   -0.15    3.23    3.08  pthread_mutex_lock@@GLIBC_2.2.5
   -0.14    0.69    0.54  pthread_rwlock_wrlock@GLIBC_2.2.5
   -0.14    1.25    1.11  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   -0.14    3.72    3.58  [libjemalloc.so.2]
   -0.12    1.76    1.64  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   -0.12    0.30    0.19  mooncake::BufferAllocatorBase::RecordDeallocation(unsigned long)
```

## Diagnostic timelines

The headline compares the highest one-second P99 with the median of that operation’s one-second P99s in the same diagnostic replay. Event overlap does not establish cause. [Window counts and observations](summary.json) are under `timelines`.

![fast25-toolagent timeline](charts/timeline-fast25-toolagent.png)

<details>
<summary>fast25-toolagent · Memory, resident keys and growth counts</summary>

![fast25-toolagent diagnostic details](charts/timeline-detail-fast25-toolagent.png)

</details>

![qwen3.5-9b-coldfill timeline](charts/timeline-qwen3.5-9b-coldfill.png)

<details>
<summary>qwen3.5-9b-coldfill · Memory, resident keys and growth counts</summary>

![qwen3.5-9b-coldfill diagnostic details](charts/timeline-detail-qwen3.5-9b-coldfill.png)

</details>

