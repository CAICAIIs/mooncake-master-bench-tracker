# Mooncake Master Daily Benchmark Report — 2026-12-14 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`f6efa278 → d29059c0`](https://github.com/kvcache-ai/Mooncake/compare/f6efa278f3378df138c344f24754ace021e0f8e4...d29059c0453579b15f31fc8d9caba7529759b6ff)
- **Run ID**: `daily-20261214-230028-f6efa278_vs_d29059c0` | **Timestamp**: `2026-12-14T23:00:28+08:00` | **Duration**: `10520.6s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `f6efa278` → `d29059c0` (28 commit(s) total; **9** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `qwen-bailian-tob, freeinference-agent` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 61989 samples @ 99Hz): Top 3 named subsystems account for **55.8%** of on-CPU time — **Locking & Synchronization** (29.8%, +4.55pp), **Route / Hash / Table** (15.5%, -1.92pp), **Memory Allocator & MemOps** (10.5%, -0.90pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `929.0 B/key` (-0.56%), peak RSS `122.682 GiB`, alloc_fail `0`, max evict pass `12240.0 ms`, scan ratio `4.67x`/`30.46x`
- `qwen-bailian-tob`: `940.7 B/key` (-0.34%), peak RSS `123.211 GiB`, alloc_fail `0`, max evict pass `4358.2 ms`, scan ratio `1.41x`/`2.03x`
- `freeinference-agent`: `926.8 B/key` (+0.06%), peak RSS `125.146 GiB`, alloc_fail `0`, max evict pass `8056.3 ms`, scan ratio `2.86x`/`9.85x`
- `qwen3.5-9b-coldfill`: `926.0 B/key` (+0.00%), peak RSS `173.060 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `d29059c0` [Store] Catch incompatible Master RPC payload changes in CI (#6300) (*Teng Ma*)
- `6585fea6` [Store] Extract self-contained DfsManager and KvcsManager from MasterService (#6290) (*Xuetao Li*)
- `adf6fa3c` [Store] Refactor standby pipeline into a strict unidirectional DAG (#6288) (*Xuwei Yang*)
- `b3c0411e` [Bugfix][Store] Fix SSD promotion eviction wakeup and SerialCursor ordering (#6196) (*DHX98*)
- `bde42959` [Bugfix][Store] Wait for eviction thread to re-park in HighWatermarkWriteWakesEvictionImmediately (#6404) (*Xuwei Yang*)
- `9ce9078b` [Store] Deflake SSD heal tests by covering the disk read in the lease (#6429) (*Wenjie Xu*)
- `a8b08962` [Store] Extract HaJournal from MasterService (#6253) (*shizuku-desir7e*)
- `ba1308c0` [Store] Replace the session dispatcher callback with a pull-based RetiredSessionQueue in ClientSessionRegistry (#6286) (*Weixuan Liu*)
- `ef5a4585` [Store] Improve etcd HA client startup UX (#5532) (*Icedcoco*)

### Notable CPU Self Shifts (Current vs Base, in pp)
- `pthread_rwlock_rdlock@@GLIBC_2.34`: `8.31%` → `11.19%` (`+2.87pp`)
- `pthread_rwlock_unlock@GLIBC_2.2.5`: `10.56%` → `12.58%` (`+2.01pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 121992.0 → 112980.0 (-7.39%, ±28.8%) | 1907400 → 1766480 (-7.39%) | 2.11 / 17.23 (+0.76% / +12.94%) | 0.80 / 5.77 (+0.50% / +2.18%) | 0.71 / 5.70 (+3.96% / +2.04%) |
| `qwen-bailian-tob` | 200 | ⚠️ INCONCLUSIVE | 144678.0 → 142155.0 (-1.74%, ±28.0%) | 246435 → 242138 (-1.74%) | 2.19 / 6.71 (+16.94% / -11.05%) | 0.87 / 4.22 (+4.56% / -14.11%) | 0.88 / 4.23 (+6.17% / -14.40%) |
| `freeinference-agent` | 200 | ⚠️ INCONCLUSIVE | 69033.7 → 70086.0 (+1.52%, ±29.9%) | 1505340 → 1528290 (+1.52%) | 3.27 / 16.50 (+51.34% / -9.05%) | 2.40 / 9.57 (+8.30% / -21.91%) | 1.39 / 7.73 (+40.90% / -26.74%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 20152.7 → 18759.0 (-6.92%, ±5.5%) | 2223530 → 2069760 (-6.92%) | 14.31 / 62.21 (+9.00% / -0.47%) | 4.47 / 30.21 (+7.79% / -0.50%) | 4.20 / 30.33 (+8.59% / -1.28%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 124.673 → 122.682 | 934.2 → 929.0 (-0.56%) | 82.0% → 81.1% | 10463.1 → 12240.0 (+16.98%) | 4.67x / 30.46x | 0 | +0.09pp |
| `qwen-bailian-tob` | 123.283 → 123.211 | 943.9 → 940.7 (-0.34%) | 85.6% → 80.1% | 4781.3 → 4358.2 (-8.85%) | 1.41x / 2.03x | 0 | +0.01pp |
| `freeinference-agent` | 127.069 → 125.146 | 926.2 → 926.8 (+0.06%) | 84.3% → 82.9% | 8564.3 → 8056.3 (-5.93%) | 2.86x / 9.85x | 0 | +0.23pp |
| `qwen3.5-9b-coldfill` | 173.054 → 173.060 | 926.0 → 926.0 (+0.00%) | 38.4% → 40.3% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-14/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=64750 / cur=61989 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **29.75%** | 25.20% | +4.55pp |
| Other / System | **22.55%** | 22.99% | -0.44pp |
| Route / Hash / Table | **15.50%** | 17.41% | -1.92pp |
| Memory Allocator & MemOps | **10.54%** | 11.45% | -0.90pp |
| RPC & Coroutine (coro_rpc/asio) | **5.49%** | 5.01% | +0.49pp |
| Read & Exist Path (Exist/Get/Lease) | **4.45%** | 4.74% | -0.29pp |
| Write Path (PutStart/PutEnd) | **4.09%** | 3.61% | +0.48pp |
| Eviction | **2.44%** | 3.07% | -0.63pp |
| Metrics & Observability | **2.20%** | 2.28% | -0.08pp |
| Allocator & Placement | **2.01%** | 3.26% | -1.25pp |
| Serialization (struct_pack) | **0.98%** | 0.98% | +-0.00pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  12.58   12.58    +2.01  pthread_rwlock_unlock@GLIBC_2.2.5
  11.19   11.19    +2.87  pthread_rwlock_rdlock@@GLIBC_2.34
   9.37   81.72    -1.35  [libc.so.6]
   7.13    7.13    -1.15  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   4.95    4.95    -0.56  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   3.52    3.60    -0.36  [libjemalloc.so.2]
   3.04    3.09    -0.15  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   2.75    2.75    -0.23  pthread_mutex_lock@@GLIBC_2.2.5
   2.66    6.36    -0.09  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   2.42    6.96    -0.14  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.09    4.52    -0.11  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.92    1.92    -0.04  pthread_mutex_unlock@@GLIBC_2.2.5
   1.70    2.28    -0.11  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   1.49    1.49    +0.24  sendmsg@@GLIBC_2.2.5
   1.42    1.42    +0.01  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  40.09    0.03    +0.88  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  39.36    0.09    +0.95  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  39.11    0.09    +0.96  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  24.11    0.10   +24.11  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.00    0.03    +2.03  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  13.69    0.02    +2.05  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  13.67    0.06    +2.04  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  13.36    0.07   +13.36  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  10.20    0.00    -2.53  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  10.08    0.06    -2.51  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
   9.95    0.23    -2.48  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   8.73    1.42    -2.23  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   8.58    0.05    -1.16  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
   8.01    0.03    -1.06  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
   7.99    0.88    +0.30  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +2.87    8.31   11.19  pthread_rwlock_rdlock@@GLIBC_2.34
   +2.01   10.56   12.58  pthread_rwlock_unlock@GLIBC_2.2.5
   +1.26    0.00    1.26  mooncake::StorageUsageTracker::GetUsage() const
   +0.53    0.36    0.88  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   +0.38    0.00    0.38  std::_Function_handler<void (mooncake::Replica&), mooncake::MasterService::PutEnd(std::pair<unsig...
   +0.24    1.25    1.49  sendmsg@@GLIBC_2.2.5
   +0.18    1.08    1.26  recv@@GLIBC_2.2.5
   +0.17    0.00    0.17  mooncake::MasterService::AllocateReplicas(std::string, std::allocator<char> > const&, unsigned lo...
   +0.12    0.95    1.07  epoll_wait@@GLIBC_2.3.2
   +0.10    0.00    0.10  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.35   10.72    9.37  [libc.so.6]
   -1.33    1.33    0.00  mooncake::MasterService::AllocateReplicas(std::string, std::allocator<char> > const&, unsigned lo...
   -1.15    8.28    7.13  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   -0.56    5.50    4.95  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   -0.37    0.37    0.00  std::_Function_handler<void (mooncake::Replica&), mooncake::MasterService::PutEnd(std::pair<unsig...
   -0.36    3.88    3.52  [libjemalloc.so.2]
   -0.34    1.76    1.42  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   -0.27    0.93    0.66  mooncake::MasterService::ReadReplicaList(mooncake::TenantId const&, std::string, std::allocator<c...
```

