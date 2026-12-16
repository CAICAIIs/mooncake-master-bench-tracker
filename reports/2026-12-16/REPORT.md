# Mooncake Master Daily Benchmark Report — 2026-12-16 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`5bd74bcb → ce794880`](https://github.com/kvcache-ai/Mooncake/compare/5bd74bcbf1d1f709100702f56001a4da7194cd0e...ce794880339e66e971052ee6daec30ccc3d4bd5a)
- **Run ID**: `daily-20261216-230010-5bd74bcb_vs_ce794880` | **Timestamp**: `2026-12-16T23:00:10+08:00` | **Duration**: `21862.2s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `5bd74bcb` → `ce794880` (21 commit(s) total; **7** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s +11.11%, Put p99 -29.89%; `qwen-bailian-tob` Ops/s +3.01%, Put p99 -1.10%; `freeinference-agent` Ops/s +29.59%, Put p99 -19.88%; `qwen3.5-9b-coldfill` Ops/s +34.42%, Put p99 -3.25%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 55930 samples @ 99Hz): Top 3 named subsystems account for **50.7%** of on-CPU time — **Route / Hash / Table** (24.6%, +4.97pp), **Locking & Synchronization** (17.7%, -11.85pp), **Memory Allocator & MemOps** (8.5%, -0.98pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `892.4 B/key` (-0.49%), peak RSS `124.396 GiB`, alloc_fail `0`, max evict pass `16081.6 ms`, scan ratio `3.62x`/`11.56x`
- `qwen-bailian-tob`: `908.4 B/key` (-0.15%), peak RSS `118.808 GiB`, alloc_fail `0`, max evict pass `4318.3 ms`, scan ratio `1.41x`/`2.01x`
- `freeinference-agent`: `894.1 B/key` (+0.02%), peak RSS `122.928 GiB`, alloc_fail `0`, max evict pass `8896.1 ms`, scan ratio `2.70x`/`9.99x`
- `qwen3.5-9b-coldfill`: `890.3 B/key` (-0.25%), peak RSS `166.865 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `ce794880` [Perf][Store] Move decoded coro_rpc responses in Store RPC clients instead of deep-copying (#6481) (*王金旭*)
- `b57d8769` [Store] Refactor LocalSsdManager and enhance tests (#6334) (*Xuetao Li*)
- `809aa97f` [CI/Build] Speed up Linux CI builds, prevent OOM, and relieve ubuntu-22.04 queue contention (#6452) (*Wenjie Xu*)
- `b8d1d34b` [Store] Add weight lineage metadata and revision fencing (#6298) (*Vincent Gao*)
- `929ba961` [Store] Expose MasterClient RPCs through the Rust store bindings (#6456) (*magicYang1573*)
- `69f91d66` [Store][TE] Unify periodic timers onto Asio TimerScheduler and remove teardown sleeps (#6299) (*Wenjie Xu*)
- `fe6ffdab` [Store] Add transport-agnostic multi-producer PiecePut APIs (#5806) (*Wenjie Xu*)

### Notable CPU Self Shifts (Current vs Base, in pp)
- `std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...`: `9.25%` → `11.90%` (`+2.65pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 110483.0 → 122761.0 (+11.11%, ±20.9%) | 1727440 → 1919420 (+11.11%) | 1.84 / 13.64 (-25.60% / -29.89%) | 0.66 / 5.01 (-33.90% / +18.46%) | 0.57 / 4.97 (-36.81% / +20.06%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 143411.0 → 147721.0 (+3.01%, ±10.7%) | 244277 → 251619 (+3.01%) | 1.86 / 7.09 (-5.59% / -1.10%) | 0.89 / 4.49 (+3.63% / -0.99%) | 0.88 / 4.51 (+4.27% / -0.73%) |
| `freeinference-agent` | 200 | ✅ PASS | 61109.8 → 79194.4 (+29.59%, ±19.2%) | 1332550 → 1726900 (+29.59%) | 2.37 / 16.36 (-20.32% / -19.88%) | 2.25 / 11.26 (+1.22% / -10.30%) | 1.13 / 8.99 (+9.04% / -15.28%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 17701.6 → 23794.8 (+34.42%, ±1.9%) | 1953090 → 2625380 (+34.42%) | 9.57 / 84.58 (-33.55% / -3.25%) | 3.08 / 42.73 (-31.73% / -0.35%) | 2.88 / 43.42 (-33.01% / -1.78%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 118.188 → 124.396 | 896.8 → 892.4 (-0.49%) | 80.7% → 86.0% | 3975.3 → 16081.6 (+304.54%) | 3.62x / 11.56x | 0 | -0.11pp |
| `qwen-bailian-tob` | 118.753 → 118.808 | 909.8 → 908.4 (-0.15%) | 80.1% → 86.8% | 4456.6 → 4318.3 (-3.10%) | 1.41x / 2.01x | 0 | +0.00pp |
| `freeinference-agent` | 124.918 → 122.928 | 893.9 → 894.1 (+0.02%) | 85.8% → 84.4% | 12761.5 → 8896.1 (-30.29%) | 2.70x / 9.99x | 0 | +0.33pp |
| `qwen3.5-9b-coldfill` | 166.788 → 166.865 | 892.5 → 890.3 (-0.25%) | 46.7% → 38.6% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M, 128M, 200M keys and 30k, 60k, 90k, Max target loads. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.20 / 4.15 (-1.42%)<br>-1.74% [-2.45%, -1.03%] | 0.15 / 0.83 (-1.42%)<br>-1.57% [-2.62%, -0.52%] |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.21 / 4.98 (-7.21%)<br>-7.47% [-11.63%, -3.31%] | 0.15 / 0.93 (-1.59%)<br>-1.63% [-3.35%, +0.10%] |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.23 / 5.66 (-15.79%)<br>-15.67% [-20.21%, -11.14%] | 0.16 / 1.10 (-4.03%)<br>-3.86% [-7.76%, +0.03%] |
| `64M` (`amplify=64`) | `Max` | `0` | 126,273 → 147,622 | — | 0.34 / 7.88 (-34.84%)<br>-34.66% [-37.48%, -31.83%] | 0.21 / 1.52 (-0.20%)<br>-0.15% [-3.50%, +3.19%] |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.21 / 6.20 (-4.37%)<br>-4.82% [-5.91%, -3.73%] | 0.16 / 1.22 (-0.49%)<br>-1.92% [-6.91%, +3.07%] |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.24 / 7.73 (-16.85%)<br>-16.44% [-21.84%, -11.04%] | 0.17 / 1.60 (+2.17%)<br>+4.03% [-15.39%, +23.46%] |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.29 / 9.09 (-33.19%)<br>-32.03% [-35.44%, -28.62%] | 0.19 / 2.19 (+15.04%)<br>+13.82% [+4.90%, +22.74%] |
| `128M` (`amplify=128`) | `Max` | `0` | 117,458 → 158,249 | — | 0.80 / 15.79 (-31.06%)<br>-30.09% [-32.75%, -27.42%] | 0.39 / 2.64 (+11.25%)<br>+11.28% [+10.02%, +12.54%] |
| `200M` (`amplify=200`) | `30k` | `237` | 29,952 → 29,952 | -0.16% → -0.16% | 0.22 / 7.69 (+2.44%)<br>+5.35% [-73.38%, +84.07%] | 0.17 / 2.70 (+15.86%)<br>+23.42% [-178.27%, +225.10%] |
| `200M` (`amplify=200`) | `60k` | `475` | 60,015 → 60,015 | +0.02% → +0.02% | 0.28 / 10.42 (+6.52%)<br>+6.50% [-22.94%, +35.95%] | 0.20 / 5.01 (+16.18%)<br>+11.98% [-25.56%, +49.52%] |
| `200M` (`amplify=200`) | `90k` | `712` | 89,936 → 89,936 | -0.07% → -0.07% | 0.62 / 10.69 (-37.65%)<br>-29.09% [-47.58%, -10.61%] | 0.26 / 4.86 (-16.05%)<br>-7.57% [-52.69%, +37.55%] |
| `200M` (`amplify=200`) | `Max` | `0` | 110,483 → 122,761 | — | 1.84 / 13.64 (-29.89%)<br>-23.50% [-52.30%, +5.30%] | 0.66 / 5.01 (+18.46%)<br>+6.49% [-54.06%, +67.05%] |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-16/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=65515 / cur=55930 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **24.55%** | 19.58% | +4.97pp |
| Other / System | **23.92%** | 21.16% | +2.76pp |
| Locking & Synchronization | **17.66%** | 29.51% | -11.85pp |
| Memory Allocator & MemOps | **8.53%** | 9.51% | -0.98pp |
| RPC & Coroutine (coro_rpc/asio) | **7.20%** | 4.84% | +2.36pp |
| Write Path (PutStart/PutEnd) | **4.61%** | 3.76% | +0.84pp |
| Read & Exist Path (Exist/Get/Lease) | **4.40%** | 4.18% | +0.22pp |
| Eviction | **3.36%** | 2.56% | +0.81pp |
| Metrics & Observability | **2.57%** | 2.03% | +0.54pp |
| Allocator & Placement | **2.00%** | 1.95% | +0.05pp |
| Serialization (struct_pack) | **1.21%** | 0.93% | +0.27pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  11.90   11.90    +2.65  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   9.79   81.99    +0.86  [libc.so.6]
   7.14    7.14    +1.13  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   6.30    6.30    -5.01  pthread_rwlock_rdlock@@GLIBC_2.34
   4.85    4.85    -7.56  pthread_rwlock_unlock@GLIBC_2.2.5
   4.32    4.40    +1.10  [libjemalloc.so.2]
   2.86    3.44    +1.15  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   2.82    2.82    +0.21  pthread_mutex_lock@@GLIBC_2.2.5
   2.74    4.99    +0.82  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   2.49   10.64    +0.02  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.24    2.24    +0.38  pthread_mutex_unlock@@GLIBC_2.2.5
   2.17   10.62    +0.56  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   1.85    1.85    +0.48  sendmsg@@GLIBC_2.2.5
   1.79    1.79    +0.23  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   1.67    1.67    +0.56  recv@@GLIBC_2.2.5
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  33.16    0.05    -8.80  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  32.33    0.17    -8.89  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  32.02    0.10    -8.94  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  26.77    0.12   +26.77  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  12.70    0.07    +3.48  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.57    0.00    +2.95  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  12.44    0.11    +2.93  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  12.23    0.34    +2.85  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  11.93    0.04    +3.23  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  11.90   11.90    +2.65  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  11.89    0.00    +3.25  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  11.57    0.09   +11.57  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  11.34    0.06    -2.38  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  10.85    0.01    -2.56  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  10.83    0.09    -2.56  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +2.65    9.25   11.90  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   +1.15    1.71    2.86  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   +1.13    6.01    7.14  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   +1.10    3.22    4.32  [libjemalloc.so.2]
   +0.86    8.92    9.79  [libc.so.6]
   +0.82    1.92    2.74  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   +0.60    0.43    1.03  pthread_cond_signal@@GLIBC_2.3.2
   +0.56    1.11    1.67  recv@@GLIBC_2.2.5
   +0.56    1.61    2.17  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   +0.52    0.75    1.27  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -7.56   12.42    4.85  pthread_rwlock_unlock@GLIBC_2.2.5
   -5.01   11.31    6.30  pthread_rwlock_rdlock@@GLIBC_2.34
   -2.90    3.05    0.16  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   -2.64    2.64    0.01  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   -0.34    0.65    0.31  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   -0.27    0.27    0.00  std::_Function_handler<bool (mooncake::Replica const&), mooncake::MasterService::CleanupInvalidMe...
   -0.20    0.20    0.00  mooncake::MasterService::AllocateReplicas(std::string, std::allocator<char> > const&, unsigned lo...
   -0.12    0.23    0.12  mooncake::AllocatedBuffer::AllocatedBuffer(std::shared_ptr<mooncake::BufferAllocatorBase>, void*,...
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

