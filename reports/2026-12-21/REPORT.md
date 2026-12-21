# Mooncake Master Daily Benchmark Report — 2026-12-21 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`250852ef → 30c4fd06`](https://github.com/kvcache-ai/Mooncake/compare/250852ef483f08e80e26610ca5cf0bcff9287b87...30c4fd0638ccba0fdfd90e03dc5f9afd6096082a)
- **Run ID**: `daily-20261221-230006-250852ef_vs_30c4fd06` | **Timestamp**: `2026-12-21T23:00:06+08:00` | **Duration**: `12315.1s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `250852ef` → `30c4fd06` (21 commit(s) total; **5** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s -0.94%, Put p99 +1.12%; `qwen-bailian-tob` Ops/s +0.03%, Put p99 -0.24%; `freeinference-agent` Ops/s -0.64%, Put p99 +0.35%; `qwen3.5-9b-coldfill` Ops/s -0.84%, Put p99 +1.65%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 53762 samples @ 99Hz): Top 3 named subsystems account for **44.9%** of on-CPU time — **Locking & Synchronization** (29.1%, +0.79pp), **Memory Allocator & MemOps** (7.9%, -0.22pp), **RPC & Coroutine (coro_rpc/asio)** (7.9%, -0.25pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `899.0 B/key` (+0.02%), peak RSS `140.664 GiB`, alloc_fail `0`, max evict pass `9878.9 ms`, scan ratio `1.89x`/`2.22x`
- `qwen-bailian-tob`: `901.9 B/key` (+0.00%), peak RSS `117.592 GiB`, alloc_fail `0`, max evict pass `3734.1 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `898.2 B/key` (+0.03%), peak RSS `141.839 GiB`, alloc_fail `0`, max evict pass `16683.3 ms`, scan ratio `6.19x`/`10.51x`
- `qwen3.5-9b-coldfill`: `894.1 B/key` (-0.01%), peak RSS `167.108 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `6e27f7f6` [Bugfix][Store][TE] Use mmap+THP for Ascend O_DIRECT offload and allow HugeTLB staging (#6539) (*Xiao You*)
- `e23902a2` [Store] Avoid TCP MasterClient pool pipelining collapse above 160 concurrent RPCs (#6678) (*Xuwei Yang*)
- `47e9b5b5` [Store] Add opt-in client-side raw DEFLATE KV codec with QAT backend (#6029) (*Yuan Wu*)
- `d98a0a3c` [Store] Bypass loopback RPC for same-process local SSD reads (#6509) (*DHX98*)
- `36d71767` [Store] Add bounded per-disk parallel I/O for multi-SSD buckets (#6424) (*DHX98*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 182240.0 → 180531.0 (-0.94%, ±2.7%) | 2849390 → 2822680 (-0.94%) | 1.47 / 13.89 (+1.24% / +1.12%) | 0.69 / 2.38 (+0.72% / -0.75%) | 0.60 / 1.70 (+1.18% / -0.35%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 225758.0 → 225832.0 (+0.03%, ±1.0%) | 384543 → 384669 (+0.03%) | 1.34 / 3.69 (-0.07% / -0.24%) | 0.59 / 2.36 (+0.17% / -0.17%) | 0.58 / 2.35 (+0.00% / -0.13%) |
| `freeinference-agent` | 200 | ✅ PASS | 109055.0 → 108361.0 (-0.64%, ±2.0%) | 2378040 → 2362900 (-0.64%) | 1.82 / 15.66 (+0.72% / +0.35%) | 2.07 / 5.24 (+1.02% / +1.12%) | 0.93 / 2.95 (+0.65% / +0.44%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 29087.3 → 28843.2 (-0.84%, ±3.7%) | 3209330 → 3182390 (-0.84%) | 10.28 / 12.65 (+0.97% / +1.65%) | 3.26 / 4.38 (+0.09% / -0.43%) | 3.01 / 8.75 (+0.80% / -0.23%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 141.245 → 140.664 | 898.8 → 899.0 (+0.02%) | 96.6% → 96.1% | 10193.6 → 9878.9 (-3.09%) | 1.89x / 2.22x | 0 | +0.00pp |
| `qwen-bailian-tob` | 117.584 → 117.592 | 901.9 → 901.9 (+0.00%) | 80.1% → 80.1% | 3742.2 → 3734.1 (-0.22%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 141.802 → 141.839 | 897.9 → 898.2 (+0.03%) | 97.0% → 97.0% | 16768.7 → 16683.3 (-0.51%) | 6.19x / 10.51x | 0 | -0.01pp |
| `qwen3.5-9b-coldfill` | 167.111 → 167.108 | 894.2 → 894.1 (-0.01%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.16 (+0.35%)<br>+0.18% [-0.20%, +0.56%] | 0.14 / 0.69 (+0.29%)<br>+0.07% [-1.65%, +1.79%] | 109k → 108k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.20 / 3.58 (+0.08%)<br>+0.06% [-1.05%, +1.18%] | 0.14 / 0.72 (-0.14%)<br>-0.38% [-2.13%, +1.37%] | 258k → 256k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.22 / 4.03 (-0.10%)<br>-0.30% [-2.02%, +1.42%] | 0.15 / 0.79 (+0.13%)<br>+0.15% [-1.42%, +1.73%] | 467k → 468k |
| `64M` (`amplify=64`) | `Max` | `0` | 155,147 → 156,476 | — | 0.40 / 6.32 (-1.16%)<br>-1.32% [-5.22%, +2.58%] | 0.22 / 1.47 (+0.83%)<br>+0.65% [-3.18%, +4.47%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.20 / 3.20 (+0.03%)<br>-0.24% [-2.25%, +1.78%] | 0.14 / 0.71 (-0.28%)<br>-0.57% [-1.54%, +0.41%] | 108k → 108k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.22 / 3.65 (+0.14%)<br>+0.12% [-0.98%, +1.23%] | 0.15 / 0.77 (+1.05%)<br>+0.46% [-2.97%, +3.89%] | 249k → 254k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.25 / 4.16 (-0.14%)<br>-0.09% [-1.07%, +0.90%] | 0.16 / 0.87 (-0.57%)<br>-0.62% [-0.70%, -0.54%] | 463k → 460k |
| `128M` (`amplify=128`) | `Max` | `0` | 177,131 → 176,719 | — | 0.82 / 13.22 (+1.26%)<br>+1.40% [-14.95%, +17.75%] | 0.39 / 2.10 (-3.27%)<br>-2.55% [-14.64%, +9.54%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 182,240 → 180,531 | — | 1.47 / 13.89 (+1.12%)<br>+0.49% [-2.39%, +3.38%] | 0.69 / 2.38 (-0.75%)<br>-0.64% [-2.74%, +1.45%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-21/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=52260 / cur=53762 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **29.10%** | 28.31% | +0.79pp |
| Other / System | **25.53%** | 25.34% | +0.19pp |
| Memory Allocator & MemOps | **7.91%** | 8.13% | -0.22pp |
| RPC & Coroutine (coro_rpc/asio) | **7.86%** | 8.11% | -0.25pp |
| Read & Exist Path (Exist/Get/Lease) | **7.49%** | 7.85% | -0.37pp |
| Route / Hash / Table | **7.44%** | 7.73% | -0.29pp |
| Write Path (PutStart/PutEnd) | **7.29%** | 7.08% | +0.20pp |
| Metrics & Observability | **2.64%** | 2.68% | -0.03pp |
| Allocator & Placement | **2.17%** | 2.12% | +0.04pp |
| Eviction | **1.48%** | 1.42% | +0.06pp |
| Serialization (struct_pack) | **1.09%** | 1.22% | -0.13pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  11.93   11.93    +0.51  pthread_rwlock_unlock@GLIBC_2.2.5
  10.80   10.80    +0.08  pthread_rwlock_rdlock@@GLIBC_2.34
   9.86   80.50    -0.24  [libc.so.6]
   5.47    7.91    +0.37  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   5.33    5.83    +0.24  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   3.64    6.61    -0.25  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.64    3.72    -0.12  [libjemalloc.so.2]
   2.86    2.86    -0.02  sendmsg@@GLIBC_2.2.5
   2.77    2.77    +0.05  pthread_mutex_lock@@GLIBC_2.2.5
   2.77    2.88    -0.11  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.14    2.14    +0.10  pthread_mutex_unlock@@GLIBC_2.2.5
   2.07    2.07    +0.15  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   2.02    3.81    -0.01  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   1.92    1.92    +0.01  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.53    1.53    -0.09  epoll_wait@@GLIBC_2.3.2
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  44.60    0.02    +0.14  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  43.73    0.17    +0.25  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  43.43    0.07    +0.26  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  27.26    0.12    +0.01  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  15.30    0.28    +0.31  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  14.31    0.03    -0.07  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  13.94    0.01    -0.08  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  13.92    0.06    -0.07  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
   8.79    0.47    -0.08  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   8.28    0.00    +0.15  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
   8.27    0.03    +0.16  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse,...
   7.91    5.47    +0.28  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   7.44    0.08    +0.17  mooncake::WrappedMasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char>...
   7.30    0.25    +0.17  mooncake::MasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std...
   7.18    0.08    +0.07  mooncake::WeightStoreManager::ResolveImportMemberTier(mooncake::TenantId const&, std::string, std...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.51   11.42   11.93  pthread_rwlock_unlock@GLIBC_2.2.5
   +0.37    5.10    5.47  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   +0.24    5.10    5.33  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   +0.15    1.92    2.07  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   +0.12    1.38    1.50  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   +0.10    2.03    2.14  pthread_mutex_unlock@@GLIBC_2.2.5
   +0.08   10.71   10.80  pthread_rwlock_rdlock@@GLIBC_2.34
   +0.06    1.37    1.43  mooncake::StorageUsageTracker::GetUsage() const
   +0.06    0.67    0.73  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.25    3.88    3.64  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   -0.24   10.10    9.86  [libc.so.6]
   -0.12    3.75    3.64  [libjemalloc.so.2]
   -0.11    2.88    2.77  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   -0.10    1.11    1.01  malloc
   -0.09    1.19    1.10  recv@@GLIBC_2.2.5
   -0.09    1.62    1.53  epoll_wait@@GLIBC_2.3.2
   -0.06    0.42    0.36  _init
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

