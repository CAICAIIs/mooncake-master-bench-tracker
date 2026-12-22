# Mooncake Master Daily Benchmark Report — 2026-12-22 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`30c4fd06 → 865bd452`](https://github.com/kvcache-ai/Mooncake/compare/30c4fd0638ccba0fdfd90e03dc5f9afd6096082a...865bd4526200955347be8571047a04f44907e6ae)
- **Run ID**: `daily-20261222-230012-30c4fd06_vs_865bd452` | **Timestamp**: `2026-12-22T23:00:12+08:00` | **Duration**: `11967.6s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `30c4fd06` → `865bd452` (15 commit(s) total; **2** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s -1.09%, Put p99 +1.44%; `qwen-bailian-tob` Ops/s -0.39%, Put p99 +0.52%; `freeinference-agent` Ops/s -0.40%, Put p99 +0.03%; `qwen3.5-9b-coldfill` Ops/s -1.26%, Put p99 +1.30%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 49760 samples @ 99Hz): Top 3 named subsystems account for **41.3%** of on-CPU time — **Locking & Synchronization** (25.1%, -1.36pp), **RPC & Coroutine (coro_rpc/asio)** (8.3%, +0.13pp), **Write Path (PutStart/PutEnd)** (7.8%, +0.44pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `899.7 B/key` (-0.03%), peak RSS `137.786 GiB`, alloc_fail `0`, max evict pass `7805.0 ms`, scan ratio `1.90x`/`2.22x`
- `qwen-bailian-tob`: `901.8 B/key` (+0.00%), peak RSS `117.568 GiB`, alloc_fail `0`, max evict pass `3764.1 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `898.8 B/key` (+0.04%), peak RSS `137.930 GiB`, alloc_fail `0`, max evict pass `14320.5 ms`, scan ratio `6.15x`/`10.48x`
- `qwen3.5-9b-coldfill`: `894.3 B/key` (+0.03%), peak RSS `167.129 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `865bd452` [Bugfix][Store] Rotate protected buckets in BucketStorageBackend FIFO eviction (#6270) (*Tyko Niemi*)
- `1da39228` [Store] Support filesystem-path Unix sockets for dummy/real client IPC (#5306) (*zhangqiang*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 187684.0 → 185640.0 (-1.09%, ±2.2%) | 2934520 → 2902560 (-1.09%) | 1.45 / 13.14 (+1.33% / +1.44%) | 0.70 / 2.19 (+0.87% / +0.50%) | 0.60 / 1.37 (+1.18% / +0.00%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 241537.0 → 240589.0 (-0.39%, ±2.6%) | 411420 → 409804 (-0.39%) | 1.25 / 3.47 (+0.40% / +0.52%) | 0.56 / 2.22 (+0.36% / +0.41%) | 0.54 / 2.20 (+0.37% / +0.50%) |
| `freeinference-agent` | 200 | ✅ PASS | 111173.0 → 110727.0 (-0.40%, ±1.1%) | 2424210 → 2414500 (-0.40%) | 1.83 / 15.21 (+0.55% / +0.03%) | 2.04 / 4.84 (+0.84% / +1.00%) | 0.93 / 2.51 (+0.43% / +0.64%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 30085.5 → 29705.8 (-1.26%, ±2.1%) | 3319460 → 3277560 (-1.26%) | 9.97 / 12.31 (+1.34% / +1.30%) | 3.16 / 4.25 (+1.02% / +0.09%) | 2.92 / 8.60 (+1.25% / +0.22%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 137.451 → 137.786 | 900.0 → 899.7 (-0.03%) | 93.8% → 94.0% | 7701.5 → 7805.0 (+1.34%) | 1.90x / 2.22x | 0 | +0.01pp |
| `qwen-bailian-tob` | 117.584 → 117.568 | 901.8 → 901.8 (+0.00%) | 80.1% → 80.1% | 3724.2 → 3764.1 (+1.07%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 138.244 → 137.930 | 898.4 → 898.8 (+0.04%) | 94.5% → 94.3% | 15119.4 → 14320.5 (-5.28%) | 6.15x / 10.48x | 0 | -0.01pp |
| `qwen3.5-9b-coldfill` | 167.070 → 167.129 | 894.0 → 894.3 (+0.03%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.12 (+0.03%)<br>-0.12% [-0.86%, +0.62%] | 0.14 / 0.68 (+0.15%)<br>-0.14% [-1.24%, +0.96%] | 108k → 108k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.20 / 3.52 (+0.03%)<br>+0.16% [-1.78%, +2.10%] | 0.14 / 0.71 (+0.42%)<br>+0.04% [-2.41%, +2.48%] | 252k → 255k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.22 / 3.99 (+0.08%)<br>+0.23% [-0.85%, +1.31%] | 0.14 / 0.78 (+0.91%)<br>+0.60% [-0.82%, +2.02%] | 458k → 461k |
| `64M` (`amplify=64`) | `Max` | `0` | 164,937 → 162,504 | — | 0.36 / 6.69 (-1.63%)<br>-0.39% [-4.59%, +3.82%] | 0.21 / 1.44 (+2.63%)<br>+1.09% [-4.16%, +6.34%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.19 / 3.15 (-0.10%)<br>+0.06% [-1.50%, +1.61%] | 0.14 / 0.70 (+0.57%)<br>+0.52% [-3.23%, +4.27%] | 106k → 106k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,977 → 59,978 | -0.04% → -0.04% | 0.21 / 3.60 (+0.25%)<br>+0.44% [-0.64%, +1.51%] | 0.15 / 0.74 (+0.68%)<br>+0.66% [-2.50%, +3.83%] | 240k → 245k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.24 / 4.09 (+0.42%)<br>+0.20% [-1.46%, +1.85%] | 0.16 / 0.83 (+0.12%)<br>-0.04% [-3.72%, +3.65%] | 447k → 441k |
| `128M` (`amplify=128`) | `Max` | `0` | 184,576 → 187,062 | — | 0.80 / 12.34 (-2.48%)<br>-0.85% [-11.80%, +10.10%] | 0.39 / 1.83 (+0.22%)<br>+0.96% [-5.48%, +7.40%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 187,684 → 185,640 | — | 1.45 / 13.14 (+1.44%)<br>+1.74% [-2.49%, +5.97%] | 0.70 / 2.19 (+0.50%)<br>+0.43% [-1.26%, +2.12%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-22/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=52320 / cur=49760 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Other / System | **27.62%** | 27.40% | +0.23pp |
| Locking & Synchronization | **25.15%** | 26.52% | -1.36pp |
| RPC & Coroutine (coro_rpc/asio) | **8.33%** | 8.20% | +0.13pp |
| Write Path (PutStart/PutEnd) | **7.79%** | 7.35% | +0.44pp |
| Memory Allocator & MemOps | **7.69%** | 7.69% | +0.00pp |
| Route / Hash / Table | **7.54%** | 7.51% | +0.03pp |
| Read & Exist Path (Exist/Get/Lease) | **7.53%** | 7.22% | +0.31pp |
| Metrics & Observability | **2.71%** | 2.57% | +0.14pp |
| Allocator & Placement | **2.27%** | 2.13% | +0.14pp |
| Eviction | **2.21%** | 2.19% | +0.03pp |
| Serialization (struct_pack) | **1.16%** | 1.24% | -0.08pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
   9.42    9.42    -0.56  pthread_rwlock_rdlock@@GLIBC_2.34
   9.31    9.31    -1.03  pthread_rwlock_unlock@GLIBC_2.2.5
   9.30   81.33    +0.06  [libc.so.6]
   6.39    6.95    +0.17  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   5.90    8.33    +0.28  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   3.76    6.77    +0.24  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.52    3.61    -0.10  [libjemalloc.so.2]
   3.05    3.24    -0.19  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   2.98    2.98    -0.17  sendmsg@@GLIBC_2.2.5
   2.84    2.93    +0.10  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.81    2.81    +0.10  pthread_mutex_lock@@GLIBC_2.2.5
   2.16    2.16    +0.13  pthread_mutex_unlock@@GLIBC_2.2.5
   2.15    2.15    +0.17  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   1.96    3.73    +0.07  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   1.81    1.81    +0.29  epoll_wait@@GLIBC_2.3.2
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  42.30    0.02    +0.74  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  41.39    0.21    +0.78  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  41.07    0.07    +0.76  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  27.77    0.15    +1.23  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  15.36    0.35    +0.50  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  12.89    0.03    -0.20  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.56    0.01    -0.15  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  12.55    0.06    -0.15  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  11.86    0.00    -0.30  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  11.67    0.09    -0.33  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  11.49    0.38    -0.30  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  10.23    1.08    -0.31  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   8.47    0.45    +0.18  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   8.33    5.90    +0.33  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   8.00    0.01    +0.10  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.29    1.52    1.81  epoll_wait@@GLIBC_2.3.2
   +0.28    5.62    5.90  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   +0.24    3.51    3.76  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   +0.17    6.22    6.39  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   +0.17    1.97    2.15  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   +0.13    2.03    2.16  pthread_mutex_unlock@@GLIBC_2.2.5
   +0.11    0.96    1.07  malloc
   +0.10    2.71    2.81  pthread_mutex_lock@@GLIBC_2.2.5
   +0.10    2.74    2.84  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   +0.08    0.65    0.73  std::optional<mooncake::route::Guard<(mooncake::LockMode)1> > mooncake::route::ObjectRoute::Acqui...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.03   10.34    9.31  pthread_rwlock_unlock@GLIBC_2.2.5
   -0.56    9.98    9.42  pthread_rwlock_rdlock@@GLIBC_2.34
   -0.19    3.24    3.05  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   -0.17    3.16    2.98  sendmsg@@GLIBC_2.2.5
   -0.10    3.61    3.52  [libjemalloc.so.2]
   -0.08    1.49    1.41  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
   -0.07    0.28    0.20  mooncake::MasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std...
   -0.06    0.47    0.41  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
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

