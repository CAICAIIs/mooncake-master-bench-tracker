# Mooncake Master Daily Benchmark Report — 2026-12-15 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`7472d4ea → 5bd74bcb`](https://github.com/kvcache-ai/Mooncake/compare/7472d4eafd1d9d10fd0c73d67c1530576a4b3892...5bd74bcbf1d1f709100702f56001a4da7194cd0e)
- **Run ID**: `daily-20261215-230008-7472d4ea_vs_5bd74bcb` | **Timestamp**: `2026-12-15T23:00:08+08:00` | **Duration**: `14383.1s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `7472d4ea` → `5bd74bcb` (6 commit(s) total; **3** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `freeinference-agent` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 67214 samples @ 99Hz): Top 3 named subsystems account for **59.5%** of on-CPU time — **Locking & Synchronization** (30.8%, -0.66pp), **Route / Hash / Table** (19.1%, +0.57pp), **Memory Allocator & MemOps** (9.6%, -0.29pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `898.5 B/key` (-0.88%), peak RSS `118.229 GiB`, alloc_fail `0`, max evict pass `14419.2 ms`, scan ratio `3.68x`/`21.49x`
- `qwen-bailian-tob`: `902.3 B/key` (-0.55%), peak RSS `118.475 GiB`, alloc_fail `0`, max evict pass `4093.7 ms`, scan ratio `1.41x`/`2.02x`
- `freeinference-agent`: `894.2 B/key` (+0.01%), peak RSS `121.007 GiB`, alloc_fail `0`, max evict pass `13555.0 ms`, scan ratio `5.28x`/`22.16x`
- `qwen3.5-9b-coldfill`: `893.3 B/key` (+0.01%), peak RSS `166.941 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `450ed774` [Store] storage_backend_bench: wire io_uring, cold-cache modes, multi-disk paths, and timing/error fixes (#6469) (*Chizheng Fang*)
- `1f41b8cd` [Bugfix][Store] Register verify_disk_replica on shared client RPC listener (#5941) (*DHX98*)
- `9238a93a` [Store] Fix kvcs_manager_test build after lease inlining (#6484) (*Yufeng He*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 111347.0 → 103641.0 (-6.92%, ±8.4%) | 1740960 → 1620460 (-6.92%) | 2.42 / 16.86 (+2.76% / -12.67%) | 0.88 / 6.21 (-1.90% / +10.11%) | 0.79 / 6.16 (-2.85% / +10.19%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 148461.0 → 146575.0 (-1.27%, ±8.4%) | 252879 → 249668 (-1.27%) | 1.99 / 6.67 (+6.24% / -1.13%) | 0.91 / 4.26 (+8.38% / -1.75%) | 0.90 / 4.26 (+7.57% / -2.14%) |
| `freeinference-agent` | 200 | ⚠️ INCONCLUSIVE | 63295.4 → 57853.7 (-8.60%, ±22.2%) | 1380210 → 1261550 (-8.60%) | 3.60 / 21.04 (+14.84% / +12.91%) | 2.67 / 13.18 (+10.68% / +14.31%) | 1.52 / 11.35 (+31.95% / +18.73%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 17840.5 → 17725.1 (-0.65%, ±3.4%) | 1968420 → 1955680 (-0.65%) | 14.38 / 87.61 (+0.64% / +0.64%) | 4.52 / 42.63 (+0.44% / +0.46%) | 4.28 / 44.10 (+0.71% / +0.46%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 118.362 → 118.229 | 906.5 → 898.5 (-0.88%) | 88.4% → 85.6% | 3506.5 → 14419.2 (+311.21%) | 3.68x / 21.49x | 0 | +0.01pp |
| `qwen-bailian-tob` | 118.707 → 118.475 | 907.3 → 902.3 (-0.55%) | 80.1% → 80.1% | 4208.3 → 4093.7 (-2.72%) | 1.41x / 2.02x | 0 | +0.01pp |
| `freeinference-agent` | 123.958 → 121.007 | 894.1 → 894.2 (+0.01%) | 85.2% → 83.1% | 9745.3 → 13555.0 (+39.09%) | 5.28x / 22.16x | 0 | -0.71pp |
| `qwen3.5-9b-coldfill` | 166.920 → 166.941 | 893.2 → 893.3 (+0.01%) | 38.6% → 40.0% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

Orthogonal sweep on `fast25-toolagent` across **Key Scale** (`64M / 128M / 200M`) × **Target Offered Load** (`30k / 60k / 90k / Max`). Lower scale bound is `64M` (`64` clones ≥ `64` Master RPC threads) and `--speed` is scaled inversely with `amplify` so Scale and Offered QPS stay decoupled.

| Key Scale | Target Load | `--speed` | Measured Ops/s (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `938` | 38,525 → 38,525 | 0.21 / 4.58 (-1.08%) | 0.16 / 0.93 (-0.95%) |
| `64M` (`amplify=64`) | `60k` | `1875` | 76,965 → 76,965 | 0.24 / 6.10 (+2.62%) | 0.17 / 1.11 (+1.55%) |
| `64M` (`amplify=64`) | `90k` | `2812` | 115,360 → 115,360 | 0.33 / 8.18 (+0.70%) | 0.20 / 1.41 (-0.14%) |
| `64M` (`amplify=64`) | `Max` | `0` | 125,827 → 129,206 | 0.43 / 11.46 (-5.67%) | 0.22 / 1.56 (+0.58%) |
| `128M` (`amplify=128`) | `30k` | `469` | 37,921 → 37,921 | 0.22 / 7.20 (+0.98%) | 0.18 / 1.39 (+0.87%) |
| `128M` (`amplify=128`) | `60k` | `938` | 75,804 → 75,804 | 0.30 / 10.79 (-1.94%) | 0.21 / 1.77 (-0.28%) |
| `128M` (`amplify=128`) | `90k` | `1406` | 113,569 → 113,569 | 1.02 / 18.12 (-0.24%) | 0.38 / 2.21 (-0.76%) |
| `128M` (`amplify=128`) | `Max` | `0` | 120,015 → 120,096 | 1.17 / 22.48 (-0.01%) | 0.49 / 2.46 (+0.78%) |
| `200M` (`amplify=200`) | `30k` | `300` | 37,911 → 37,911 | 0.25 / 9.18 (+19.06%) | 0.20 / 4.56 (+96.72%) |
| `200M` (`amplify=200`) | `60k` | `600` | 75,798 → 75,798 | 0.32 / 9.84 (-44.42%) | 0.22 / 4.15 (-35.36%) |
| `200M` (`amplify=200`) | `90k` | `900` | 104,224 → 98,099 | 2.28 / 19.20 (-5.05%) | 0.81 / 6.51 (+15.09%) |
| `200M` (`amplify=200`) | `Max` | `0` | 111,347 → 103,641 | 2.42 / 16.86 (-12.67%) | 0.88 / 6.21 (+10.11%) |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-15/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=66777 / cur=67214 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Locking & Synchronization | **30.80%** | 31.46% | -0.66pp |
| Other / System | **20.99%** | 20.53% | +0.46pp |
| Route / Hash / Table | **19.07%** | 18.50% | +0.57pp |
| Memory Allocator & MemOps | **9.58%** | 9.87% | -0.29pp |
| RPC & Coroutine (coro_rpc/asio) | **4.57%** | 4.72% | -0.15pp |
| Read & Exist Path (Exist/Get/Lease) | **4.21%** | 4.34% | -0.13pp |
| Write Path (PutStart/PutEnd) | **3.53%** | 3.93% | -0.40pp |
| Eviction | **2.46%** | 1.91% | +0.54pp |
| Metrics & Observability | **2.01%** | 2.01% | +0.01pp |
| Allocator & Placement | **1.92%** | 1.88% | +0.04pp |
| Serialization (struct_pack) | **0.87%** | 0.86% | +0.01pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  13.69   13.69    -0.35  pthread_rwlock_unlock@GLIBC_2.2.5
  11.51   11.51    -0.44  pthread_rwlock_rdlock@@GLIBC_2.34
   9.11    9.11    +0.37  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   8.73   82.60    +0.49  [libc.so.6]
   5.63    5.63    +0.05  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   3.24    3.31    +0.03  [libjemalloc.so.2]
   3.24    3.30    -0.35  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   2.79    6.20    -0.28  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   2.62    9.05    -0.05  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.54    2.54    +0.06  pthread_mutex_lock@@GLIBC_2.2.5
   1.87    1.87    +0.09  pthread_mutex_unlock@@GLIBC_2.2.5
   1.81    4.01    -0.19  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   1.65    2.13    -0.02  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   1.58    1.58    +0.06  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   1.54    8.06    +0.37  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  41.57    0.03    -2.30  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  40.88    0.11    -2.26  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  40.63    0.09    -2.21  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  25.09    0.07    -1.30  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.12    0.03    -0.71  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  13.85    0.01    -0.71  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  13.83    0.07    -0.72  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  12.50    0.03    -1.04  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
   9.44    0.00    +2.50  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
   9.36    0.08    +2.50  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
   9.33    0.04    +0.45  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
   9.23    0.26    +2.47  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   9.11    9.11    +0.37  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   9.05    2.62    -0.13  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   8.85    0.03    +0.49  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.49    8.24    8.73  [libc.so.6]
   +0.37    8.74    9.11  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   +0.37    1.17    1.54  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   +0.16    0.55    0.71  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   +0.14    0.03    0.17  mooncake::MasterService::ResolveRequestTenantId(mooncake::TenantId const&) const
   +0.14    0.51    0.65  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   +0.09    1.78    1.87  pthread_mutex_unlock@@GLIBC_2.2.5
   +0.07    0.65    0.73  [vdso]
   +0.07    0.19    0.26  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
   +0.06    2.48    2.54  pthread_mutex_lock@@GLIBC_2.2.5
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.44   11.95   11.51  pthread_rwlock_rdlock@@GLIBC_2.34
   -0.35    3.59    3.24  mooncake::MasterService::PrepareWriteStart(std::pair<unsigned long, unsigned long> const&, std::s...
   -0.35   14.04   13.69  pthread_rwlock_unlock@GLIBC_2.2.5
   -0.28    3.07    2.79  mooncake::MasterService::AllocateMemoryReplicas(mooncake::ReplicaAllocationRequest const&, moonca...
   -0.19    2.00    1.81  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   -0.18    1.36    1.19  mooncake::StorageUsageTracker::GetUsage() const
   -0.12    0.71    0.59  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   -0.10    1.53    1.43  sendmsg@@GLIBC_2.2.5
```

