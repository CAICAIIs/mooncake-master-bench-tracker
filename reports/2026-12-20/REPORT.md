# Mooncake Master Daily Benchmark Report — 2026-12-20 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`f455d904 → 250852ef`](https://github.com/kvcache-ai/Mooncake/compare/f455d904a399222d8fee22cdade421d928858e49...250852ef483f08e80e26610ca5cf0bcff9287b87)
- **Run ID**: `daily-20261220-230002-f455d904_vs_250852ef` | **Timestamp**: `2026-12-20T23:00:02+08:00` | **Duration**: `14922.6s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `f455d904` → `250852ef` (3 commit(s) total; **1** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `fast25-toolagent, qwen-bailian-tob` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 54021 samples @ 99Hz): Top 3 named subsystems account for **43.1%** of on-CPU time — **Locking & Synchronization** (25.0%, +6.46pp), **Memory Allocator & MemOps** (9.1%, +0.78pp), **Route / Hash / Table** (9.0%, -14.98pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `906.8 B/key` (+0.11%), peak RSS `120.575 GiB`, alloc_fail `0`, max evict pass `4050.5 ms`, scan ratio `1.49x`/`2.21x`
- `qwen-bailian-tob`: `914.9 B/key` (+1.25%), peak RSS `119.540 GiB`, alloc_fail `0`, max evict pass `4255.4 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `901.4 B/key` (+0.82%), peak RSS `124.524 GiB`, alloc_fail `0`, max evict pass `8062.4 ms`, scan ratio `2.69x`/`10.01x`
- `qwen3.5-9b-coldfill`: `894.0 B/key` (-0.29%), peak RSS `167.093 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `9441990c` [Store] Add IncrementalNodeMap and use incremental linear hashing in ObjectRoute (#6502) (*RuriNyan*)

### Notable CPU Self Shifts (Current vs Base, in pp)
- `std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...`: `0.00%` → `2.97%` (`+2.97pp`)
- `pthread_rwlock_unlock@GLIBC_2.2.5`: `5.54%` → `8.22%` (`+2.67pp`)
- `mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...`: `0.19%` → `2.85%` (`+2.66pp`)
- `pthread_rwlock_rdlock@@GLIBC_2.34`: `6.74%` → `9.33%` (`+2.59pp`)
- `std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...`: `0.15%` → `1.84%` (`+1.69pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ⚠️ INCONCLUSIVE | 125037.0 → 138868.0 (+11.06%, ±12.5%) | 1955000 → 2171260 (+11.06%) | 2.08 / 9.75 (-3.26% / -15.82%) | 0.87 / 3.48 (+21.29% / -20.61%) | 0.72 / 3.26 (+17.89% / -24.41%) |
| `qwen-bailian-tob` | 200 | ⚠️ INCONCLUSIVE | 147944.0 → 143816.0 (-2.79%, ±19.0%) | 251999 → 244967 (-2.79%) | 1.89 / 7.41 (+0.69% / -4.20%) | 0.87 / 4.77 (+25.65% / -3.70%) | 0.86 / 4.74 (+25.77% / -4.12%) |
| `freeinference-agent` | 200 | ✅ PASS | 63361.5 → 77717.4 (+22.66%, ±10.3%) | 1381650 → 1694700 (+22.66%) | 2.34 / 16.36 (+0.86% / -13.32%) | 1.88 / 10.00 (-8.11% / -21.89%) | 0.90 / 9.14 (-1.97% / -15.73%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 24252.4 → 27668.3 (+14.08%, ±9.5%) | 2675870 → 3052760 (+14.08%) | 10.24 / 21.13 (+9.15% / -75.48%) | 3.23 / 10.57 (+8.22% / -75.52%) | 2.97 / 11.34 (+8.04% / -74.44%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 118.699 → 120.575 | 905.8 → 906.8 (+0.11%) | 80.5% → 81.7% | 3702.1 → 4050.5 (+9.41%) | 1.49x / 2.21x | 0 | -0.05pp |
| `qwen-bailian-tob` | 118.590 → 119.540 | 903.6 → 914.9 (+1.25%) | 80.1% → 80.1% | 4085.9 → 4255.4 (+4.15%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 124.531 → 124.524 | 894.1 → 901.4 (+0.82%) | 85.5% → 84.8% | 9994.0 → 8062.4 (-19.33%) | 2.69x / 10.01x | 0 | +0.03pp |
| `qwen3.5-9b-coldfill` | 167.556 → 167.093 | 896.6 → 894.0 (-0.29%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.19 / 3.16 (-24.41%)<br>-24.56% [-25.56%, -23.57%] | 0.14 / 0.69 (-18.92%)<br>-19.10% [-19.72%, -18.47%] | 161k → 109k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.21 / 3.58 (-27.83%)<br>-27.99% [-29.35%, -26.63%] | 0.14 / 0.72 (-25.26%)<br>-24.89% [-26.84%, -22.93%] | 404k → 257k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.22 / 4.02 (-29.64%)<br>-29.69% [-30.14%, -29.23%] | 0.15 / 0.79 (-33.25%)<br>-33.20% [-33.80%, -32.60%] | 790k → 468k |
| `64M` (`amplify=64`) | `Max` | `0` | 139,167 → 156,890 | — | 0.40 / 6.30 (-15.53%)<br>-15.44% [-18.02%, -12.85%] | 0.21 / 1.44 (-9.88%)<br>-9.91% [-10.10%, -9.72%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.20 / 3.21 (-47.49%)<br>-48.05% [-50.24%, -45.85%] | 0.14 / 0.71 (-42.34%)<br>-42.61% [-43.31%, -41.91%] | 241k → 108k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.22 / 3.66 (-53.11%)<br>-53.07% [-54.16%, -51.98%] | 0.15 / 0.77 (-58.93%)<br>-58.88% [-60.64%, -57.12%] | 640k → 254k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.24 / 4.15 (-54.72%)<br>-54.81% [-56.72%, -52.90%] | 0.16 / 0.85 (-65.70%)<br>-65.80% [-66.60%, -65.00%] | 1.43M → 447k |
| `128M` (`amplify=128`) | `Max` | `0` | 156,967 → 179,708 | — | 0.79 / 12.55 (-20.96%)<br>-20.31% [-23.14%, -17.48%] | 0.39 / 2.24 (-22.49%)<br>-23.44% [-31.03%, -15.85%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 125,037 → 138,868 | — | 2.08 / 9.75 (-15.82%)<br>-21.16% [-44.55%, +2.23%] | 0.87 / 3.48 (-20.61%)<br>-13.97% [-76.57%, +48.62%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-20/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=54978 / cur=54021 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Other / System | **26.91%** | 24.26% | +2.65pp |
| Locking & Synchronization | **25.00%** | 18.54% | +6.46pp |
| Memory Allocator & MemOps | **9.11%** | 8.33% | +0.78pp |
| Route / Hash / Table | **8.96%** | 23.94% | -14.98pp |
| Read & Exist Path (Exist/Get/Lease) | **8.38%** | 4.36% | +4.02pp |
| RPC & Coroutine (coro_rpc/asio) | **6.64%** | 6.11% | +0.53pp |
| Write Path (PutStart/PutEnd) | **5.57%** | 4.93% | +0.64pp |
| Eviction | **2.95%** | 3.50% | -0.54pp |
| Metrics & Observability | **2.91%** | 2.64% | +0.27pp |
| Allocator & Placement | **2.35%** | 2.16% | +0.20pp |
| Serialization (struct_pack) | **1.21%** | 1.24% | -0.03pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  11.35   81.30    +0.97  [libc.so.6]
   9.33    9.33    +2.59  pthread_rwlock_rdlock@@GLIBC_2.34
   8.22    8.22    +2.67  pthread_rwlock_unlock@GLIBC_2.2.5
   4.37    4.46    +0.18  [libjemalloc.so.2]
   3.66    6.24    +0.54  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   3.66    4.32    +0.43  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   3.46    6.65    +0.92  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.26    3.26    +0.47  pthread_mutex_lock@@GLIBC_2.2.5
   2.97    3.06    +2.97  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   2.85    5.16    +2.66  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   2.48    2.48    +0.41  pthread_mutex_unlock@@GLIBC_2.2.5
   2.03    2.19    +0.76  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   1.86    1.86    +0.07  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.84    2.45    +1.69  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
   1.75    1.75    +0.04  sendmsg@@GLIBC_2.2.5
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  36.72    0.03    +1.34  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  35.91    0.14    +1.31  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  35.61    0.11    +1.27  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  24.67    0.13    -4.69  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.37    0.00    +0.88  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  14.18    0.15    +0.81  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  13.92    0.49    +0.76  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  13.44    0.23    +1.43  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  12.35    0.03    +1.24  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.30    1.42    +0.88  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
  12.00    0.01    +1.23  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  11.97    0.06    +1.22  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
   8.59    0.52    +0.14  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   8.50    0.01    -0.96  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
   8.47    0.03    -0.97  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse,...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +2.97    0.00    2.97  std::pair<mooncake::IncrementalNodeMap<std::string, std::allocator<char> >, mooncake::route::KeyS...
   +2.67    5.54    8.22  pthread_rwlock_unlock@GLIBC_2.2.5
   +2.66    0.19    2.85  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
   +2.59    6.74    9.33  pthread_rwlock_rdlock@@GLIBC_2.34
   +1.69    0.15    1.84  std::optional<mooncake::route::Guard<(mooncake::LockMode)0> > mooncake::route::ObjectRoute::Acqui...
   +0.97   10.39   11.35  [libc.so.6]
   +0.92    2.55    3.46  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   +0.76    1.26    2.03  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   +0.62    0.18    0.79  std::optional<mooncake::route::Guard<(mooncake::LockMode)1> > mooncake::route::ObjectRoute::Acqui...
   +0.54    3.12    3.66  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
  -11.01   11.01    0.00  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   -6.35    7.32    0.97  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   -1.96    1.96    0.00  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   -0.94    0.94    0.00  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   -0.85    2.27    1.42  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   -0.46    1.46    1.00  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   -0.15    0.89    0.74  pthread_cond_signal@@GLIBC_2.3.2
   -0.10    0.30    0.20  mooncake::MasterService::IsReplicaReadable(mooncake::Replica const&) const
```

## Diagnostic timelines

The headline compares the highest one-second P99 with the median of that operation’s one-second P99s in the same diagnostic replay. Event overlap does not establish cause. [Window counts and observations](summary.json) are under `timelines`.

`fast25-toolagent` timeline unavailable (`build_failed`).

`qwen3.5-9b-coldfill` timeline unavailable (`build_failed`).

