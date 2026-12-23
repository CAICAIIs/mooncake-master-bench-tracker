# Mooncake Master Daily Benchmark Report — 2026-12-23 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`865bd452 → 5f78db0a`](https://github.com/kvcache-ai/Mooncake/compare/865bd4526200955347be8571047a04f44907e6ae...5f78db0a4786c95fba1179aaeefb0d391b2e0bfb)
- **Run ID**: `daily-20261223-230014-865bd452_vs_5f78db0a` | **Timestamp**: `2026-12-23T23:00:14+08:00` | **Duration**: `12026.2s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `865bd452` → `5f78db0a` (21 commit(s) total; **4** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s -0.09%, Put p99 +3.28%; `qwen-bailian-tob` Ops/s -1.71%, Put p99 +1.76%; `freeinference-agent` Ops/s +16.37%, Put p99 -7.42%; `qwen3.5-9b-coldfill` Ops/s -1.55%, Put p99 +4.53%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 53957 samples @ 99Hz): Top 3 named subsystems account for **47.6%** of on-CPU time — **Locking & Synchronization** (31.6%, +4.28pp), **Memory Allocator & MemOps** (8.1%, +0.08pp), **RPC & Coroutine (coro_rpc/asio)** (7.9%, +0.23pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `899.7 B/key` (+0.11%), peak RSS `136.620 GiB`, alloc_fail `0`, max evict pass `10762.1 ms`, scan ratio `1.73x`/`2.22x`
- `qwen-bailian-tob`: `901.7 B/key` (+0.01%), peak RSS `117.578 GiB`, alloc_fail `0`, max evict pass `3981.8 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `899.2 B/key` (+0.09%), peak RSS `141.531 GiB`, alloc_fail `0`, max evict pass `12888.9 ms`, scan ratio `6.10x`/`10.32x`
- `qwen3.5-9b-coldfill`: `894.3 B/key` (+0.04%), peak RSS `167.137 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `5b35aa7d` [Perf][Store] Hash the sketch key once and mask power-of-two widths (#6779) (*Xuetao Li*)
- `7dcc8503` [Perf][Store] Isolate ObjectRoute read-only header and shard publication counters (#6783) (*CAICAIIs*)
- `f5990e4f` [Store] Remove StoreControl indirection from tenant quota policy (#6616) (*Xuetao Li*)
- `ebd334d7` [Store] Support sparse attention replay with aligned tensor I/O (#5581) (*Cruz Zhao*)

### Notable CPU Self Shifts (Current vs Base, in pp)
- `[libc.so.6]`: `10.18%` → `18.09%` (`+7.91pp`)
- `pthread_rwlock_unlock@GLIBC_2.2.5`: `10.48%` → `12.83%` (`+2.35pp`)
- `pthread_rwlock_rdlock@@GLIBC_2.34`: `10.14%` → `11.98%` (`+1.85pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 181895.0 → 181727.0 (-0.09%, ±2.3%) | 2844010 → 2841370 (-0.09%) | 1.48 / 14.09 (+2.27% / +3.28%) | 0.67 / 2.00 (-3.03% / -18.94%) | 0.60 / 1.50 (+1.68% / -11.79%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 229816.0 → 225884.0 (-1.71%, ±9.2%) | 391455 → 384756 (-1.71%) | 1.33 / 3.76 (+1.91% / +1.76%) | 0.59 / 2.40 (+2.24% / +1.57%) | 0.58 / 2.38 (+2.13% / +1.67%) |
| `freeinference-agent` | 200 | ✅ PASS | 111072.0 → 129250.0 (+16.37%, ±1.7%) | 2422010 → 2818420 (+16.37%) | 1.54 / 14.04 (-15.35% / -7.42%) | 1.59 / 3.78 (-21.98% / -21.33%) | 0.78 / 2.39 (-15.44% / -4.29%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 30015.7 → 29550.1 (-1.55%, ±2.3%) | 3311760 → 3260380 (-1.55%) | 10.01 / 12.67 (+1.48% / +4.53%) | 3.12 / 4.31 (-0.64% / +1.63%) | 2.92 / 8.61 (+0.97% / +0.21%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 141.431 → 136.620 | 898.7 → 899.7 (+0.11%) | 96.7% → 93.3% | 10556.4 → 10762.1 (+1.95%) | 1.73x / 2.22x | 0 | +0.09pp |
| `qwen-bailian-tob` | 117.576 → 117.578 | 901.6 → 901.7 (+0.01%) | 80.1% → 80.1% | 3772.6 → 3981.8 (+5.55%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 138.219 → 141.531 | 898.4 → 899.2 (+0.09%) | 94.5% → 96.7% | 15093.5 → 12888.9 (-14.61%) | 6.10x / 10.32x | 0 | +0.05pp |
| `qwen3.5-9b-coldfill` | 167.063 → 167.137 | 893.9 → 894.3 (+0.04%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.04 (-2.59%)<br>-2.76% [-3.70%, -1.83%] | 0.14 / 0.67 (-1.48%)<br>-1.07% [-2.26%, +0.11%] | 107k → 105k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.20 / 3.37 (-4.75%)<br>-4.65% [-4.94%, -4.35%] | 0.14 / 0.69 (-2.25%)<br>-1.83% [-3.10%, -0.56%] | 255k → 245k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.21 / 3.69 (-7.96%)<br>-8.03% [-8.73%, -7.32%] | 0.14 / 0.74 (-4.04%)<br>-4.01% [-6.50%, -1.52%] | 458k → 436k |
| `64M` (`amplify=64`) | `Max` | `0` | 165,651 → 175,929 | — | 0.35 / 6.07 (-10.57%)<br>-10.35% [-15.52%, -5.18%] | 0.19 / 1.27 (-10.75%)<br>-10.86% [-12.84%, -8.88%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.19 / 3.08 (-2.19%)<br>-2.28% [-2.77%, -1.78%] | 0.14 / 0.70 (-1.00%)<br>-1.28% [-2.30%, -0.26%] | 107k → 105k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,977 | -0.04% → -0.04% | 0.22 / 3.45 (-3.58%)<br>-3.54% [-5.05%, -2.03%] | 0.15 / 0.75 (+1.36%)<br>+0.84% [-4.69%, +6.38%] | 238k → 248k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.23 / 3.78 (-8.43%)<br>-8.44% [-9.18%, -7.70%] | 0.15 / 0.79 (-5.04%)<br>-5.37% [-6.20%, -4.55%] | 448k → 417k |
| `128M` (`amplify=128`) | `Max` | `0` | 181,708 → 181,744 | — | 0.84 / 13.22 (+2.08%)<br>+0.63% [-13.41%, +14.67%] | 0.36 / 1.52 (-16.78%)<br>-12.43% [-35.68%, +10.83%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 181,895 → 181,727 | — | 1.48 / 14.09 (+3.28%)<br>+3.27% [-1.35%, +7.88%] | 0.67 / 2.00 (-18.94%)<br>-18.74% [-22.79%, -14.69%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-23/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=52873 / cur=53957 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **31.58%** | 27.30% | +4.28pp |
| Other / System | **25.68%** | 27.14% | -1.46pp |
| Memory Allocator & MemOps | **8.12%** | 8.04% | +0.08pp |
| RPC & Coroutine (coro_rpc/asio) | **7.90%** | 7.67% | +0.23pp |
| Read & Exist Path (Exist/Get/Lease) | **7.81%** | 7.31% | +0.50pp |
| Route / Hash / Table | **7.57%** | 7.30% | +0.27pp |
| Write Path (PutStart/PutEnd) | **3.36%** | 7.14% | -3.78pp |
| Metrics & Observability | **2.70%** | 2.57% | +0.13pp |
| Allocator & Placement | **2.23%** | 2.15% | +0.08pp |
| Eviction | **1.78%** | 2.26% | -0.47pp |
| Serialization (struct_pack) | **1.27%** | 1.13% | +0.14pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  18.09   80.03    +7.91  [libc.so.6]
  12.83   12.83    +2.35  pthread_rwlock_unlock@GLIBC_2.2.5
  11.98   11.98    +1.85  pthread_rwlock_rdlock@@GLIBC_2.34
   4.02    7.28    +0.27  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.50    3.58    -0.29  [libjemalloc.so.2]
   3.04    3.04    +0.06  sendmsg@@GLIBC_2.2.5
   3.03    3.03    +0.09  pthread_mutex_lock@@GLIBC_2.2.5
   3.01    3.16    +0.28  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.25    2.25    +0.14  pthread_mutex_unlock@@GLIBC_2.2.5
   1.91    3.78    +0.07  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   1.79    1.79    +0.02  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.46    4.16    -4.01  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.46    1.46    +0.02  epoll_wait@@GLIBC_2.3.2
   1.46    1.46    +0.16  mooncake::StorageUsageTracker::GetUsage() const
   1.39    1.80    -0.02  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  47.31    0.03    +4.22  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  46.34    0.21    +4.15  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  46.01    0.11    +4.09  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  21.95    0.13    -4.85  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  13.59    0.16    +6.74  mooncake::WeightStoreManager::ResolveImportMemberTier(mooncake::TenantId const&, std::string, std...
  12.88    0.03    -0.06  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.54    0.01    -0.08  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  12.51    0.07    -0.08  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  11.66    0.29    -3.26  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
   7.70    0.00    -4.02  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
   7.59    0.08    -3.95  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
   7.45    0.26    -3.86  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   7.28    4.02    +0.55  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   7.15    0.38    -0.96  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   6.65    0.88    -3.38  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +7.91   10.18   18.09  [libc.so.6]
   +2.35   10.48   12.83  pthread_rwlock_unlock@GLIBC_2.2.5
   +1.85   10.14   11.98  pthread_rwlock_rdlock@@GLIBC_2.34
   +0.28    2.73    3.01  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   +0.27    3.75    4.02  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   +0.16    1.30    1.46  mooncake::StorageUsageTracker::GetUsage() const
   +0.14    2.11    2.25  pthread_mutex_unlock@@GLIBC_2.2.5
   +0.13    0.27    0.40  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0] [clone .constprop.0]
   +0.10    0.72    0.82  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   +0.09    0.14    0.23  mooncake::MasterService::ReadReplicaList(mooncake::TenantId const&, std::string, std::allocator<c...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -5.11    5.63    0.52  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   -4.01    5.47    1.46  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   -2.84    2.94    0.11  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   -1.83    1.89    0.05  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   -0.29    3.80    3.50  [libjemalloc.so.2]
   -0.24    1.12    0.88  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   -0.14    0.20    0.06  pthread_rwlock_trywrlock@@GLIBC_2.34
   -0.11    0.32    0.21  void std::string, std::allocator<char> >::_M_construct<char*>(char*, char*, std::forward_iterator...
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

