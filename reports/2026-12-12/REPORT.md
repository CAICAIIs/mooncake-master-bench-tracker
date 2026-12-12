# Mooncake Master Daily Benchmark Report — 2026-12-12 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`e6b51fa7 → e6b51fa7`](https://github.com/kvcache-ai/Mooncake/compare/e6b51fa73d506b91af3c5ee1973975d238deb0b1...e6b51fa73d506b91af3c5ee1973975d238deb0b1)
- **Run ID**: `daily-20261212-230023-e6b51fa7_vs_e6b51fa7` | **Timestamp**: `2026-12-12T23:00:23+08:00` | **Duration**: `1146.6s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** (`e6b51fa7` stability check — no new commits landed on `main` since the previous run).
- **Store Hot-Path Impact**: No commits modified `mooncake-store/` or `mooncake-common/`; all profiles passed within expected noise bounds (`fast25-toolagent` Ops/s +0.49%, Put p99 +0.54%; `qwen-bailian-tob` Ops/s +0.50%, Put p99 -0.24%; `freeinference-agent` Ops/s +0.21%, Put p99 -0.80%; `qwen3.5-9b-coldfill` Ops/s +0.02%, Put p99 -1.48%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 1747 samples @ 99Hz): Top 3 named subsystems account for **48.0%** of on-CPU time — **Route / Hash / Table** (23.4%, +0.36pp), **Memory Allocator & MemOps** (12.9%, +1.67pp), **Locking & Synchronization** (11.8%, -2.38pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `1226.0 B/key` (-4.55%), peak RSS `1.529 GiB`, alloc_fail `0`, max evict pass `63.0 ms`, scan ratio `1.38x`/`2.23x`
- `qwen-bailian-tob`: `1234.1 B/key` (-0.95%), peak RSS `1.468 GiB`, alloc_fail `0`, max evict pass `80.3 ms`, scan ratio `1.36x`/`2.09x`
- `freeinference-agent`: `1226.6 B/key` (-5.27%), peak RSS `1.566 GiB`, alloc_fail `0`, max evict pass `150.8 ms`, scan ratio `2.10x`/`9.58x`
- `qwen3.5-9b-coldfill`: `1043.3 B/key` (-0.28%), peak RSS `2.152 GiB`, alloc_fail `0`

### Notable CPU Self Shifts (Current vs Base, in pp)
- `std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...`: `10.98%` → `12.76%` (`+1.79pp`)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 2 | ✅ PASS | 11201.0 → 11255.5 (+0.49%, ±0.9%) | 172445 → 173284 (+0.49%) | 0.17 / 2.81 (+0.00% / +0.54%) | 0.14 / 0.71 (-0.71% / -0.28%) | 0.07 / 0.34 (-1.52% / -0.88%) |
| `qwen-bailian-tob` | 2 | ✅ PASS | 25877.3 → 26005.8 (+0.50%, ±0.8%) | 44130 → 44349 (+0.50%) | 0.12 / 0.42 (-0.86% / -0.24%) | 0.06 / 0.12 (+0.00% / +0.00%) | 0.05 / 0.09 (+0.00% / +0.00%) |
| `freeinference-agent` | 2 | ✅ PASS | 5350.4 → 5361.7 (+0.21%, ±0.8%) | 114858 → 115100 (+0.21%) | 0.15 / 4.21 (+0.00% / -0.80%) | 0.65 / 1.65 (+0.15% / -1.31%) | 0.07 / 0.74 (+1.43% / -0.94%) |
| `qwen3.5-9b-coldfill` | 2 | ✅ PASS | 2757.8 → 2758.3 (+0.02%, ±1.2%) | 304084 → 304143 (+0.02%) | 1.05 / 1.74 (-0.38% / -1.48%) | 0.38 / 0.70 (+0.26% / -3.44%) | 0.18 / 3.81 (-0.54% / +0.47%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 1.548 → 1.529 | 1284.4 → 1226.0 (-4.55%) | 89.9% → 90.0% | 64.2 → 63.0 (-1.87%) | 1.38x / 2.23x | 0 | -0.00pp |
| `qwen-bailian-tob` | 1.464 → 1.468 | 1245.9 → 1234.1 (-0.95%) | 90.0% → 90.0% | 76.8 → 80.3 (+4.64%) | 1.36x / 2.09x | 0 | +0.00pp |
| `freeinference-agent` | 1.565 → 1.566 | 1294.9 → 1226.6 (-5.27%) | 89.5% → 90.4% | 154.2 → 150.8 (-2.17%) | 2.10x / 9.58x | 0 | -0.01pp |
| `qwen3.5-9b-coldfill` | 2.144 → 2.152 | 1046.2 → 1043.3 (-0.28%) | 38.0% → 37.0% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-12/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=1722 / cur=1747 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **23.35%** | 23.00% | +0.36pp |
| Other / System | **20.32%** | 18.64% | +1.68pp |
| Memory Allocator & MemOps | **12.88%** | 11.21% | +1.67pp |
| Locking & Synchronization | **11.79%** | 14.17% | -2.38pp |
| RPC & Coroutine (coro_rpc/asio) | **11.45%** | 13.65% | -2.20pp |
| Read & Exist Path (Exist/Get/Lease) | **7.61%** | 6.21% | +1.40pp |
| Allocator & Placement | **3.55%** | 3.25% | +0.30pp |
| Write Path (PutStart/PutEnd) | **3.32%** | 3.89% | -0.57pp |
| Serialization (struct_pack) | **2.58%** | 2.21% | +0.37pp |
| Metrics & Observability | **1.83%** | 1.80% | +0.03pp |
| Eviction | **1.32%** | 1.97% | -0.66pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  12.76   12.76    +1.79  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   7.27    7.27    +1.35  [libjemalloc.so.2]
   7.21   74.81    -0.10  [libc.so.6]
   6.53    6.53    -0.09  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   4.75    4.75    -1.06  pthread_rwlock_rdlock@@GLIBC_2.34
   3.61    9.90    +0.12  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   3.15    3.15    -0.74  sendmsg@@GLIBC_2.2.5
   2.35    2.35    -0.03  recv@@GLIBC_2.2.5
   2.23    2.23    +0.66  pthread_mutex_unlock@@GLIBC_2.2.5
   2.23    2.23    -1.37  epoll_wait@@GLIBC_2.3.2
   1.83    2.40    +0.09  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   1.77    1.77    +0.21  [vdso]
   1.66    1.66    -0.20  pthread_mutex_lock@@GLIBC_2.2.5
   1.55    1.55    +0.27  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.43    1.43    -1.41  pthread_rwlock_unlock@GLIBC_2.2.5
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  29.59    0.00    +0.79  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  28.33    0.06    +0.87  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  28.22    0.11    +1.10  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  25.13    0.11    +0.16  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.48    0.11    +1.13  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.94    0.06    -0.07  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse,...
  12.94    0.00    -0.19  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.94    0.11    +1.09  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  12.76   12.76    +1.79  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  12.65    0.00    +0.86  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  12.08    0.11    +0.06  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  11.73    0.23    +1.22  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
  11.28    0.17    +0.82  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  11.16    0.00    -0.05  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  11.16    0.06    +0.01  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +1.79   10.98   12.76  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   +1.35    5.92    7.27  [libjemalloc.so.2]
   +0.66    1.57    2.23  pthread_mutex_unlock@@GLIBC_2.2.5
   +0.63    0.00    0.63  std::__detail::__variant::__gen_vtable_impl<std::__detail::__variant::_Multi_array<std::__detail:...
   +0.57    0.41    0.97  _init
   +0.46    0.06    0.52  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
   +0.45    0.75    1.20  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
   +0.39    0.70    1.09  mooncake::MasterService::AllocateReplicas(std::string, std::allocator<char> > const&, unsigned lo...
   +0.34    0.52    0.86  mooncake::ObjectMetadata::CommitPendingSoftPin(std::chrono::time_point<std::chrono::_V2::system_c...
   +0.34    0.29    0.63  mooncake::MasterService::ReadExistence(mooncake::ObjectMetadata const&, std::optional<std::chrono...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.41    2.85    1.43  pthread_rwlock_unlock@GLIBC_2.2.5
   -1.37    3.60    2.23  epoll_wait@@GLIBC_2.3.2
   -1.06    5.81    4.75  pthread_rwlock_rdlock@@GLIBC_2.34
   -0.83    2.15    1.32  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   -0.74    3.89    3.15  sendmsg@@GLIBC_2.2.5
   -0.64    0.70    0.06  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
   -0.59    1.34    0.74  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   -0.59    0.99    0.40  asio::detail::scheduler::do_run_one(asio::detail::conditionally_enabled_mutex::scoped_lock&, asio...
```

