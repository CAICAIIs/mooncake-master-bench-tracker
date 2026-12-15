# Mooncake Master Daily Benchmark Report — 2026-12-15 (❌ REGRESSION)

- **Verdict**: ❌ **REGRESSION**
- **Range**: [`d29059c0 → 7472d4ea`](https://github.com/kvcache-ai/Mooncake/compare/d29059c0453579b15f31fc8d9caba7529759b6ff...7472d4eafd1d9d10fd0c73d67c1530576a4b3892)
- **Run ID**: `daily-20261215-114810-d29059c0_vs_7472d4ea` | **Timestamp**: `2026-12-15T11:48:10+08:00` | **Duration**: `13469.7s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **REGRESSION** comparing `d29059c0` → `7472d4ea` (6 commit(s) total; **3** touching `mooncake-store/` or `mooncake-common/`).
- **Confirmed Regression(s)**: `qwen3.5-9b-coldfill` [exist_p99, get_p99, put_p99] (Ops/s -4.83%, Put p99 +41.10%, Get p99 +42.50%).
- **Automated Bisect Culprit**: `7472d4ea` — [Store] Inline per-object Lease in ObjectMetadata and make lease accessors lock-free (#6328) (verified in 3 step(s)).
- **Noise Gate Note**: `fast25-toolagent, freeinference-agent` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 67844 samples @ 99Hz): Top 3 named subsystems account for **58.8%** of on-CPU time — **Locking & Synchronization** (28.8%, +4.30pp), **Route / Hash / Table** (20.8%, +2.51pp), **Memory Allocator & MemOps** (9.3%, -1.38pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `895.2 B/key` (-3.69%), peak RSS `119.836 GiB`, alloc_fail `0`, max evict pass `4899.7 ms`, scan ratio `1.44x`/`2.21x`
- `qwen-bailian-tob`: `910.1 B/key` (-4.16%), peak RSS `119.316 GiB`, alloc_fail `0`, max evict pass `4046.5 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `894.3 B/key` (-3.66%), peak RSS `120.498 GiB`, alloc_fail `0`, max evict pass `12713.9 ms`, scan ratio `5.94x`/`31.63x`
- `qwen3.5-9b-coldfill`: `896.1 B/key` (-3.21%), peak RSS `167.476 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `7472d4ea` [Store] Inline per-object Lease in ObjectMetadata and make lease accessors lock-free (#6328) (*王金旭*)
- `d291ffa4` [Store] Add opt-in bounded parallel bucket offload writes (#5339) (*ygr9237*)
- `a1c85b89` [TransferEngine][Ascend] A5 dual-engine, pairwise all-engine, host pin, and local copy optimization (#6176) (*Xiao You*)

### Notable CPU Self Shifts (Current vs Base, in pp)
- `pthread_rwlock_unlock@GLIBC_2.2.5`: `8.89%` → `12.24%` (`+3.35pp`)
- `pthread_rwlock_rdlock@@GLIBC_2.34`: `9.10%` → `10.87%` (`+1.76pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ⚠️ INCONCLUSIVE | 110777.0 → 116410.0 (+5.08%, ±20.4%) | 1732040 → 1820120 (+5.09%) | 2.42 / 16.14 (-1.82% / +17.07%) | 1.02 / 4.04 (+15.58% / -25.74%) | 0.94 / 3.90 (+27.16% / -27.65%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 148105.0 → 149114.0 (+0.68%, ±19.7%) | 252273 → 253991 (+0.68%) | 1.88 / 6.72 (-0.79% / -4.22%) | 0.91 / 4.33 (-5.22% / -3.39%) | 0.90 / 4.35 (-5.28% / -3.01%) |
| `freeinference-agent` | 200 | ⚠️ INCONCLUSIVE | 66279.5 → 59921.8 (-9.59%, ±17.9%) | 1445280 → 1306650 (-9.59%) | 3.47 / 18.57 (+13.72% / +5.36%) | 2.65 / 11.49 (+5.71% / +0.75%) | 1.34 / 9.46 (+12.23% / -3.20%) |
| `qwen3.5-9b-coldfill` | 187 | ❌ REGRESSION | 18798.1 → 17890.8 (-4.83%, ±3.5%) | 2074080 → 1973970 (-4.83%) | 14.24 / 87.02 (-0.33% / +41.10%) | 4.47 / 42.99 (+0.11% / +42.50%) | 4.22 / 44.04 (+2.01% / +44.54%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 122.301 → 119.836 | 929.5 → 895.2 (-3.69%) | 123.0% → 84.1% | 13029.5 → 4899.7 (-62.40%) | 1.44x / 2.21x | 0 | -0.12pp |
| `qwen-bailian-tob` | 124.061 → 119.316 | 949.6 → 910.1 (-4.16%) | 125.8% → 80.1% | 4474.7 → 4046.5 (-9.57%) | 1.41x / 2.02x | 0 | +0.00pp |
| `freeinference-agent` | 134.124 → 120.498 | 928.3 → 894.3 (-3.66%) | 105.2% → 82.8% | 11754.3 → 12713.9 (+8.16%) | 5.94x / 31.63x | 0 | -0.33pp |
| `qwen3.5-9b-coldfill` | 173.022 → 167.476 | 925.8 → 896.1 (-3.21%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-15/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=58430 / cur=67844 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **28.77%** | 24.47% | +4.30pp |
| Other / System | **21.71%** | 23.10% | -1.39pp |
| Route / Hash / Table | **20.81%** | 18.29% | +2.51pp |
| Memory Allocator & MemOps | **9.26%** | 10.63% | -1.38pp |
| RPC & Coroutine (coro_rpc/asio) | **4.65%** | 6.08% | -1.44pp |
| Read & Exist Path (Exist/Get/Lease) | **4.10%** | 5.12% | -1.02pp |
| Write Path (PutStart/PutEnd) | **3.28%** | 4.45% | -1.17pp |
| Eviction | **2.63%** | 2.37% | +0.26pp |
| Metrics & Observability | **1.99%** | 2.15% | -0.16pp |
| Allocator & Placement | **1.96%** | 2.21% | -0.26pp |
| Serialization (struct_pack) | **0.85%** | 1.11% | -0.26pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  12.24   12.24    +3.35  pthread_rwlock_unlock@GLIBC_2.2.5
  10.87   10.87    +1.76  pthread_rwlock_rdlock@@GLIBC_2.34
  10.09   10.09    +1.07  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   9.89   83.60    +0.94  [libc.so.6]
   6.14    6.14    +0.55  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   3.32    3.39    -1.04  [libjemalloc.so.2]
   2.93    3.01    +1.09  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   2.59    6.24    +0.91  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   2.48    2.48    -0.40  pthread_mutex_lock@@GLIBC_2.2.5
   2.47    9.05    -0.05  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   1.85    1.85    -0.26  pthread_mutex_unlock@@GLIBC_2.2.5
   1.67    9.42    +0.40  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   1.59    3.64    -0.57  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.52    1.52    +0.69  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   1.44    2.03    -0.47  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  39.03    0.02    +3.22  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  38.35    0.11    +3.31  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  38.12    0.08    +3.38  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  24.53    0.07    -0.58  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.07    0.04    +0.70  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  13.76    0.01    +0.75  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  13.74    0.06    +0.76  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  12.09    0.04    -1.00  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  10.80    0.00    +1.40  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  10.69    0.09    +1.39  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  10.60    0.06    -0.26  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  10.57    0.24    +1.41  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  10.09   10.09    +1.07  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  10.02    0.04    -0.15  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
   9.98    0.00    -0.12  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +3.35    8.89   12.24  pthread_rwlock_unlock@GLIBC_2.2.5
   +1.76    9.10   10.87  pthread_rwlock_rdlock@@GLIBC_2.34
   +1.09    1.83    2.93  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   +1.07    9.02   10.09  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   +0.94    8.94    9.89  [libc.so.6]
   +0.91    1.68    2.59  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   +0.69    0.83    1.52  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   +0.55    5.59    6.14  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   +0.40    1.27    1.67  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   +0.25    0.55    0.79  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.04    4.36    3.32  [libjemalloc.so.2]
   -0.70    0.80    0.10  mooncake::MasterService::ReadReplicaList(mooncake::TenantId const&, std::string, std::allocator<c...
   -0.60    1.12    0.52  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   -0.57    2.16    1.59  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   -0.47    1.91    1.44  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   -0.47    1.01    0.54  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   -0.44    0.78    0.34  pthread_cond_signal@@GLIBC_2.3.2
   -0.40    2.88    2.48  pthread_mutex_lock@@GLIBC_2.2.5
```

