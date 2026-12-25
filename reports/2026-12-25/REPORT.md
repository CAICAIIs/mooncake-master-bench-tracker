# Mooncake Master Daily Benchmark Report — 2026-12-25 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`5f78db0a → 64d61c9e`](https://github.com/kvcache-ai/Mooncake/compare/5f78db0a4786c95fba1179aaeefb0d391b2e0bfb...64d61c9e508a178f4d5260d0ca4239d362e6d38b)
- **Run ID**: `daily-20261225-230001-5f78db0a_vs_64d61c9e` | **Timestamp**: `2026-12-25T23:00:01+08:00` | **Duration**: `11923.6s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `5f78db0a` → `64d61c9e` (27 commit(s) total; **8** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `fast25-toolagent` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 54399 samples @ 99Hz): Top 3 named subsystems account for **49.0%** of on-CPU time — **Locking & Synchronization** (32.3%, +0.65pp), **RPC & Coroutine (coro_rpc/asio)** (8.3%, +0.51pp), **Memory Allocator & MemOps** (8.3%, +0.14pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `901.5 B/key` (+0.16%), peak RSS `121.724 GiB`, alloc_fail `0`, max evict pass `4376.6 ms`, scan ratio `1.52x`/`2.21x`
- `qwen-bailian-tob`: `901.7 B/key` (-0.02%), peak RSS `117.612 GiB`, alloc_fail `0`, max evict pass `3147.0 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `899.7 B/key` (+0.10%), peak RSS `133.632 GiB`, alloc_fail `0`, max evict pass `8819.4 ms`, scan ratio `6.07x`/`10.31x`
- `qwen3.5-9b-coldfill`: `894.0 B/key` (-0.01%), peak RSS `167.087 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `f8052ed2` [Store] Partition multi-buffer peer batches and use SubmitScatterNative for range reads (#6709) (*Xiao You*)
- `4a729293` [Store] Support compressed reads into preallocated host buffers (#6777) (*Yuan Wu*)
- `acb02c27` [Store] Sliding-window io_uring reads across buckets for bucket loads (#5204) (*Michael*)
- `c5e6d02e` [Perf][Store] Submit local O_DIRECT extending and small in-place io_uring writes as one SQE (#6831) (*Xuetao Li*)
- `77b3002b` [Store] Parallelize DFS BatchRead for adapters without batch I/O (#5283) (*zhangqiang*)
- `8a63f76e` [Store] Coalesce overlapping Bucket io_uring read windows (#6148) (*ygr9237*)
- `212bd8fd` [CI/Build][Store] Reduce CTest runtime and fix timing-sensitive tests (#6605) (*Stary*)
- `83779f65` [Store] Batch local CUDA copies with AcceleratorDevice::CopyBatch (#6376) (*Zachary Zhao*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ⚠️ INCONCLUSIVE | 179913.0 → 177777.0 (-1.19%, ±4.5%) | 2813020 → 2779620 (-1.19%) | 1.44 / 14.09 (-0.35% / +0.22%) | 0.65 / 3.99 (-1.07% / +48.36%) | 0.58 / 3.50 (-1.19% / +77.85%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 239143.0 → 240797.0 (+0.69%, ±3.2%) | 407341 → 410158 (+0.69%) | 1.24 / 3.51 (+0.65% / +0.69%) | 0.55 / 2.23 (+0.92% / -0.18%) | 0.54 / 2.22 (+1.13% / -0.14%) |
| `freeinference-agent` | 200 | ✅ PASS | 127833.0 → 126810.0 (-0.80%, ±1.8%) | 2787510 → 2765200 (-0.80%) | 1.57 / 14.41 (+1.22% / +1.05%) | 1.61 / 3.82 (+0.87% / +0.08%) | 0.80 / 2.42 (+1.14% / +0.29%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 29685.2 → 29968.7 (+0.96%, ±2.7%) | 3275290 → 3306570 (+0.96%) | 9.87 / 12.29 (-0.97% / -1.56%) | 3.09 / 4.24 (-0.64% / -1.83%) | 2.89 / 8.58 (-0.58% / -0.24%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 132.700 → 121.724 | 900.1 → 901.5 (+0.16%) | 90.6% → 82.9% | 8242.0 → 4376.6 (-46.90%) | 1.52x / 2.21x | 0 | +0.25pp |
| `qwen-bailian-tob` | 117.581 → 117.612 | 901.9 → 901.7 (-0.02%) | 80.1% → 80.1% | 3996.1 → 3147.0 (-21.25%) | 1.41x / 2.02x | 0 | +0.01pp |
| `freeinference-agent` | 142.371 → 133.632 | 898.8 → 899.7 (+0.10%) | 97.3% → 91.2% | 13596.7 → 8819.4 (-35.14%) | 6.07x / 10.31x | 0 | +0.13pp |
| `qwen3.5-9b-coldfill` | 167.088 → 167.087 | 894.1 → 894.0 (-0.01%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.08 (+1.15%)<br>+1.06% [+0.10%, +2.01%] | 0.14 / 0.68 (+0.45%)<br>+0.89% [-0.92%, +2.69%] | 106k → 107k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.20 / 3.38 (+0.21%)<br>+0.20% [-0.99%, +1.38%] | 0.14 / 0.70 (+0.14%)<br>-0.02% [-0.62%, +0.58%] | 247k → 248k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.21 / 3.70 (-0.08%)<br>-0.07% [-1.26%, +1.13%] | 0.14 / 0.74 (-0.67%)<br>-0.65% [-0.94%, -0.35%] | 439k → 437k |
| `64M` (`amplify=64`) | `Max` | `0` | 175,114 → 174,096 | — | 0.35 / 6.30 (+3.99%)<br>+4.11% [+2.71%, +5.51%] | 0.19 / 1.29 (+0.86%)<br>+1.39% [-10.73%, +13.50%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.19 / 3.09 (-1.78%)<br>-7.24% [-31.39%, +16.90%] | 0.14 / 0.69 (-5.85%)<br>-8.67% [-28.57%, +11.23%] | 112k → 106k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.21 / 3.45 (+0.55%)<br>+0.93% [-0.47%, +2.32%] | 0.15 / 0.73 (-0.81%)<br>-0.65% [-3.04%, +1.74%] | 244k → 237k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,931 | -0.08% → -0.08% | 0.24 / 3.80 (+0.79%)<br>+1.32% [-0.82%, +3.46%] | 0.16 / 0.81 (+1.51%)<br>+1.76% [-1.46%, +4.97%] | 427k → 432k |
| `128M` (`amplify=128`) | `Max` | `0` | 183,487 → 181,103 | — | 0.85 / 13.19 (+0.37%)<br>-0.17% [-12.99%, +12.66%] | 0.36 / 1.63 (+2.84%)<br>+0.07% [-16.16%, +16.31%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 179,913 → 177,777 | — | 1.44 / 14.09 (+0.22%)<br>+0.16% [-8.67%, +8.99%] | 0.65 / 3.99 (+48.36%)<br>+18.47% [-127.19%, +164.14%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-25/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=51918 / cur=54399 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **32.32%** | 31.67% | +0.65pp |
| Other / System | **24.06%** | 25.45% | -1.39pp |
| RPC & Coroutine (coro_rpc/asio) | **8.35%** | 7.84% | +0.51pp |
| Memory Allocator & MemOps | **8.30%** | 8.16% | +0.14pp |
| Read & Exist Path (Exist/Get/Lease) | **7.85%** | 7.85% | -0.01pp |
| Route / Hash / Table | **7.65%** | 7.72% | -0.07pp |
| Write Path (PutStart/PutEnd) | **3.22%** | 3.42% | -0.20pp |
| Metrics & Observability | **2.67%** | 2.73% | -0.07pp |
| Allocator & Placement | **2.24%** | 2.20% | +0.05pp |
| Eviction | **2.14%** | 1.82% | +0.32pp |
| Serialization (struct_pack) | **1.21%** | 1.14% | +0.07pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  16.60   78.74    -1.45  [libc.so.6]
  13.41   13.41    +0.40  pthread_rwlock_unlock@GLIBC_2.2.5
  12.31   12.31    +0.37  pthread_rwlock_rdlock@@GLIBC_2.34
   3.85    6.74    +0.00  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.75    3.83    +0.15  [libjemalloc.so.2]
   3.12    3.12    +0.22  sendmsg@@GLIBC_2.2.5
   2.97    2.97    -0.02  pthread_mutex_lock@@GLIBC_2.2.5
   2.65    2.79    -0.21  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.13    2.13    -0.07  pthread_mutex_unlock@@GLIBC_2.2.5
   2.07    4.02    -0.04  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   1.73    1.73    -0.11  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.69    1.69    +0.22  epoll_wait@@GLIBC_2.3.2
   1.46    1.46    +0.07  mooncake::StorageUsageTracker::GetUsage() const
   1.39    4.04    -0.14  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.36    1.83    -0.21  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  44.53    0.03    -1.52  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  43.60    0.21    -1.49  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  43.28    0.13    -1.52  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  21.11    0.14    -0.07  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  13.24    0.04    +0.18  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.88    0.01    +0.22  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  12.86    0.06    +0.21  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  12.15    0.12    -1.30  mooncake::WeightStoreManager::ResolveImportMemberTier(mooncake::TenantId const&, std::string, std...
  11.56    0.32    +0.06  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
   7.99    0.00    +0.10  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
   7.84    0.10    +0.05  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
   7.65    0.39    +0.02  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   7.24    0.28    +0.03  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   6.74    3.85    -0.18  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   6.48    1.01    -0.27  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.40   13.01   13.41  pthread_rwlock_unlock@GLIBC_2.2.5
   +0.37   11.94   12.31  pthread_rwlock_rdlock@@GLIBC_2.34
   +0.22    2.89    3.12  sendmsg@@GLIBC_2.2.5
   +0.22    1.47    1.69  epoll_wait@@GLIBC_2.3.2
   +0.18    0.84    1.01  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   +0.15    3.60    3.75  [libjemalloc.so.2]
   +0.12    0.00    0.12  mooncake::offset_allocator::__Allocator::allocate(unsigned int, bool)
   +0.12    0.35    0.47  std::_Function_handler<bool (mooncake::Replica const&), mooncake::MasterService::CleanupInvalidMe...
   +0.12    0.68    0.80  std::optional<mooncake::route::Guard<(mooncake::LockMode)1> > mooncake::route::ObjectRoute::Acqui...
   +0.12    0.00    0.12  mooncake::offset_allocator::OffsetAllocator::allocateImpl(unsigned long, bool)
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.45   18.05   16.60  [libc.so.6]
   -0.21    1.57    1.36  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
   -0.21    2.86    2.65  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   -0.17    0.17    0.00  mooncake::offset_allocator::__Allocator::allocate(unsigned int)
   -0.14    1.52    1.39  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   -0.11    1.84    1.73  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   -0.11    0.39    0.28  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   -0.10    0.10    0.00  mooncake::offset_allocator::OffsetAllocator::allocate(unsigned long)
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

