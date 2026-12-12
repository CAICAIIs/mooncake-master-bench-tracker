# Mooncake Master Daily Benchmark Report — 2026-12-12 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`e6b51fa7 → e6b51fa7`](https://github.com/kvcache-ai/Mooncake/compare/e6b51fa73d506b91af3c5ee1973975d238deb0b1...e6b51fa73d506b91af3c5ee1973975d238deb0b1)
- **Run ID**: `daily-20261212-234608-e6b51fa7_vs_e6b51fa7` | **Timestamp**: `2026-12-12T23:46:08+08:00` | **Duration**: `783.0s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** (`e6b51fa7` stability check — no new commits landed on `main` since the previous run).
- **Store Hot-Path Impact**: No commits modified `mooncake-store/` or `mooncake-common/`; all profiles passed within expected noise bounds (`fast25-toolagent` Ops/s -0.20%, Put p99 +1.08%; `qwen-bailian-tob` Ops/s -0.08%, Put p99 +0.00%; `freeinference-agent` Ops/s -0.17%, Put p99 -0.22%; `qwen3.5-9b-coldfill` Ops/s -0.48%, Put p99 +2.12%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 1697 samples @ 99Hz): Top 3 named subsystems account for **48.3%** of on-CPU time — **Route / Hash / Table** (21.0%, -1.43pp), **RPC & Coroutine (coro_rpc/asio)** (13.7%, +1.11pp), **Locking & Synchronization** (13.6%, +0.93pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `1277.9 B/key` (+0.69%), peak RSS `1.538 GiB`, alloc_fail `0`, max evict pass `61.8 ms`, scan ratio `1.38x`/`2.21x`
- `qwen-bailian-tob`: `1250.3 B/key` (-0.84%), peak RSS `1.478 GiB`, alloc_fail `0`, max evict pass `76.3 ms`, scan ratio `1.36x`/`2.09x`
- `freeinference-agent`: `1293.6 B/key` (-1.07%), peak RSS `1.550 GiB`, alloc_fail `0`, max evict pass `151.6 ms`, scan ratio `2.10x`/`9.55x`
- `qwen3.5-9b-coldfill`: `1064.5 B/key` (+0.77%), peak RSS `2.165 GiB`, alloc_fail `0`

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 2 | ✅ PASS | 11258.7 → 11236.5 (-0.20%, ±0.3%) | 173333 → 172992 (-0.20%) | 0.17 / 2.82 (+0.00% / +1.08%) | 0.14 / 0.71 (+0.72% / -0.56%) | 0.07 / 0.34 (+0.00% / +0.89%) |
| `qwen-bailian-tob` | 2 | ✅ PASS | 26102.2 → 26080.3 (-0.08%, ±0.8%) | 44513 → 44476 (-0.08%) | 0.12 / 0.42 (+0.00% / +0.00%) | 0.06 / 0.12 (-1.75% / +0.00%) | 0.05 / 0.09 (+0.00% / +0.00%) |
| `freeinference-agent` | 2 | ✅ PASS | 5506.8 → 5497.6 (-0.17%, ±0.5%) | 118216 → 118018 (-0.17%) | 0.15 / 4.13 (+0.68% / -0.22%) | 0.63 / 1.59 (-0.16% / +0.31%) | 0.07 / 0.70 (+1.45% / -0.56%) |
| `qwen3.5-9b-coldfill` | 2 | ✅ PASS | 2810.5 → 2797.2 (-0.48%, ±0.9%) | 309893 → 308421 (-0.48%) | 1.04 / 1.74 (+0.38% / +2.12%) | 0.38 / 0.69 (+1.06% / +1.61%) | 0.18 / 3.70 (+2.21% / +0.63%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 1.542 → 1.538 | 1269.1 → 1277.9 (+0.69%) | 89.6% → 89.8% | 62.2 → 61.8 (-0.58%) | 1.38x / 2.21x | 0 | +0.01pp |
| `qwen-bailian-tob` | 1.482 → 1.478 | 1260.9 → 1250.3 (-0.84%) | 90.0% → 90.0% | 78.1 → 76.3 (-2.25%) | 1.36x / 2.09x | 0 | +0.00pp |
| `freeinference-agent` | 1.568 → 1.550 | 1307.6 → 1293.6 (-1.07%) | 89.8% → 89.5% | 150.4 → 151.6 (+0.80%) | 2.10x / 9.55x | 0 | +0.01pp |
| `qwen3.5-9b-coldfill` | 2.153 → 2.165 | 1056.4 → 1064.5 (+0.77%) | 37.5% → 37.3% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-12/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=1727 / cur=1697 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **20.98%** | 22.41% | -1.43pp |
| Other / System | **19.80%** | 19.05% | +0.75pp |
| RPC & Coroutine (coro_rpc/asio) | **13.73%** | 12.62% | +1.11pp |
| Locking & Synchronization | **13.55%** | 12.62% | +0.93pp |
| Memory Allocator & MemOps | **13.02%** | 13.03% | -0.01pp |
| Read & Exist Path (Exist/Get/Lease) | **6.78%** | 7.70% | -0.92pp |
| Write Path (PutStart/PutEnd) | **3.36%** | 4.23% | -0.87pp |
| Allocator & Placement | **3.18%** | 2.72% | +0.46pp |
| Serialization (struct_pack) | **2.71%** | 1.91% | +0.80pp |
| Metrics & Observability | **1.65%** | 1.91% | -0.26pp |
| Eviction | **1.24%** | 1.80% | -0.56pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  10.84   10.84    +0.13  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   7.60   73.90    -0.68  [libc.so.6]
   7.48    7.60    +1.06  [libjemalloc.so.2]
   6.36    6.36    -0.99  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   6.01    6.01    +1.49  pthread_rwlock_rdlock@@GLIBC_2.34
   4.36    4.36    -0.39  sendmsg@@GLIBC_2.2.5
   3.48    9.43    +0.41  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.95    2.95    +0.57  epoll_wait@@GLIBC_2.3.2
   2.12    2.12    +0.50  pthread_rwlock_unlock@GLIBC_2.2.5
   2.06    2.36    +0.09  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   2.00    2.00    +0.09  recv@@GLIBC_2.2.5
   1.71    1.71    -0.67  pthread_mutex_unlock@@GLIBC_2.2.5
   1.71    1.71    +0.49  [vdso]
   1.65    1.65    -0.43  pthread_mutex_lock@@GLIBC_2.2.5
   1.41    1.53    +0.55  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  27.87    0.00    -1.14  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  26.22    0.18    -1.28  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  25.75    0.06    -1.35  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  23.75    0.12    -0.05  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  13.61    0.06    +1.16  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  13.26    0.12    -0.75  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.73    0.00    -0.07  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse,...
  12.73    0.00    -0.18  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.61    0.12    +1.09  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  12.61    0.00    +1.09  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
  11.79    0.35    +0.96  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectM...
  11.49    0.06    -0.73  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  11.43    0.00    -0.73  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  10.84   10.84    +0.13  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  10.31    0.00    +0.58  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +1.49    4.52    6.01  pthread_rwlock_rdlock@@GLIBC_2.34
   +1.06    6.43    7.48  [libjemalloc.so.2]
   +0.57    2.37    2.95  epoll_wait@@GLIBC_2.3.2
   +0.55    0.87    1.41  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
   +0.54    0.69    1.24  mooncake::OffsetBufferAllocator::allocate(unsigned long)
   +0.54    0.29    0.82  mooncake::ObjectMetadata::GrantReadLease(std::chrono::duration<long, std::ratio<1l, 1000l> >) const
   +0.50    1.62    2.12  pthread_rwlock_unlock@GLIBC_2.2.5
   +0.49    1.22    1.71  [vdso]
   +0.42    0.17    0.59  async_simple::coro::Lazy<std::pair<coro_rpc::err_code, std::string, std::allocator<char> > > >::s...
   +0.41    3.07    3.48  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.99    7.35    6.36  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   -0.68    8.28    7.60  [libc.so.6]
   -0.67    2.37    1.71  pthread_mutex_unlock@@GLIBC_2.2.5
   -0.61    1.91    1.30  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   -0.46    0.81    0.35  mooncake::MasterService::ReadExistence(mooncake::ObjectMetadata const&, std::optional<std::chrono...
   -0.43    2.08    1.65  pthread_mutex_lock@@GLIBC_2.2.5
   -0.40    0.46    0.06  mooncake::MasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std...
   -0.39    1.39    1.00  malloc
```

