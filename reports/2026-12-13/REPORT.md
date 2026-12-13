# Mooncake Master Daily Benchmark Report — 2026-12-13 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`e6b51fa7 → f6efa278`](https://github.com/kvcache-ai/Mooncake/compare/e6b51fa73d506b91af3c5ee1973975d238deb0b1...f6efa278f3378df138c344f24754ace021e0f8e4)
- **Run ID**: `daily-20261213-230023-e6b51fa7_vs_f6efa278` | **Timestamp**: `2026-12-13T23:00:23+08:00` | **Duration**: `1143.2s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `e6b51fa7` → `f6efa278` (2 commit(s) total; **1** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s -0.01%, Put p99 -0.84%; `qwen-bailian-tob` Ops/s -0.25%, Put p99 -0.24%; `freeinference-agent` Ops/s +0.49%, Put p99 +0.17%; `qwen3.5-9b-coldfill` Ops/s +0.41%, Put p99 -1.41%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 1724 samples @ 99Hz): Top 3 named subsystems account for **50.4%** of on-CPU time — **Route / Hash / Table** (22.4%, +0.56pp), **Memory Allocator & MemOps** (14.3%, +0.61pp), **RPC & Coroutine (coro_rpc/asio)** (13.7%, -0.09pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `1286.7 B/key` (+0.87%), peak RSS `1.536 GiB`, alloc_fail `0`, max evict pass `62.7 ms`, scan ratio `1.39x`/`2.22x`
- `qwen-bailian-tob`: `1206.9 B/key` (-3.35%), peak RSS `1.482 GiB`, alloc_fail `0`, max evict pass `76.6 ms`, scan ratio `1.36x`/`2.09x`
- `freeinference-agent`: `1233.8 B/key` (-5.26%), peak RSS `1.569 GiB`, alloc_fail `0`, max evict pass `151.7 ms`, scan ratio `2.10x`/`9.65x`
- `qwen3.5-9b-coldfill`: `1047.1 B/key` (+0.26%), peak RSS `2.146 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `f6efa278` [Bugfix][Store] Fail closed when standby OpLog range skips past durable prefix (#6127) (*JimmyMeng*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 2 | ✅ PASS | 11152.0 → 11150.9 (-0.01%, ±0.8%) | 171690 → 171674 (-0.01%) | 0.17 / 2.82 (+0.00% / -0.84%) | 0.14 / 0.71 (+0.71% / -0.70%) | 0.07 / 0.34 (+0.00% / -0.87%) |
| `qwen-bailian-tob` | 2 | ✅ PASS | 26022.9 → 25956.8 (-0.25%, ±1.8%) | 44378 → 44265 (-0.25%) | 0.12 / 0.41 (+0.00% / -0.24%) | 0.06 / 0.12 (+1.79% / -0.85%) | 0.05 / 0.09 (+0.00% / -1.11%) |
| `freeinference-agent` | 2 | ✅ PASS | 5470.8 → 5497.6 (+0.49%, ±0.8%) | 117443 → 118018 (+0.49%) | 0.15 / 4.16 (-0.68% / +0.17%) | 0.63 / 1.59 (-0.78% / -1.12%) | 0.07 / 0.71 (+0.00% / -0.98%) |
| `qwen3.5-9b-coldfill` | 2 | ✅ PASS | 2794.9 → 2806.4 (+0.41%, ±0.7%) | 308177 → 309446 (+0.41%) | 1.05 / 1.75 (+0.10% / -1.41%) | 0.38 / 0.69 (-0.26% / -0.29%) | 0.18 / 3.66 (+0.00% / +0.00%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 1.569 → 1.536 | 1275.6 → 1286.7 (+0.87%) | 89.9% → 89.8% | 62.0 → 62.7 (+1.21%) | 1.39x / 2.22x | 0 | +0.00pp |
| `qwen-bailian-tob` | 1.476 → 1.482 | 1248.7 → 1206.9 (-3.35%) | 89.9% → 90.0% | 76.1 → 76.6 (+0.59%) | 1.36x / 2.09x | 0 | -0.00pp |
| `freeinference-agent` | 1.570 → 1.569 | 1302.3 → 1233.8 (-5.26%) | 89.9% → 90.1% | 146.0 → 151.7 (+3.87%) | 2.10x / 9.65x | 0 | +0.01pp |
| `qwen3.5-9b-coldfill` | 2.150 → 2.146 | 1044.4 → 1047.1 (+0.26%) | 37.0% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-13/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=1713 / cur=1724 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **22.39%** | 21.83% | +0.56pp |
| Other / System | **17.69%** | 17.10% | +0.59pp |
| Memory Allocator & MemOps | **14.33%** | 13.72% | +0.61pp |
| RPC & Coroutine (coro_rpc/asio) | **13.69%** | 13.78% | -0.09pp |
| Locking & Synchronization | **11.77%** | 13.60% | -1.83pp |
| Read & Exist Path (Exist/Get/Lease) | **7.54%** | 7.12% | +0.42pp |
| Write Path (PutStart/PutEnd) | **3.83%** | 3.79% | +0.03pp |
| Allocator & Placement | **2.67%** | 2.98% | -0.31pp |
| Serialization (struct_pack) | **2.49%** | 2.22% | +0.28pp |
| Metrics & Observability | **1.91%** | 2.34% | -0.42pp |
| Eviction | **1.68%** | 1.52% | +0.16pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  11.77   11.77    +1.03  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   7.77    7.77    +0.13  [libjemalloc.so.2]
   7.02   74.19    -0.80  [libc.so.6]
   6.55    6.55    -0.10  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   4.70    4.70    -0.50  pthread_rwlock_rdlock@@GLIBC_2.34
   4.12    4.12    -0.03  sendmsg@@GLIBC_2.2.5
   3.31    9.63    +0.15  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.78    2.78    -0.25  epoll_wait@@GLIBC_2.3.2
   2.32    2.32    -0.48  pthread_rwlock_unlock@GLIBC_2.2.5
   2.26    3.02    +0.63  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   2.09    2.09    -0.54  recv@@GLIBC_2.2.5
   1.80    1.97    +0.57  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   1.74    1.74    -0.59  pthread_mutex_unlock@@GLIBC_2.2.5
   1.57    4.41    +0.28  mooncake::MasterService::ReadReplicaList(mooncake::TenantId const&, std::string, std::allocator<c...
   1.51    1.51    +0.05  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  28.19    0.00    -0.18  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  26.16    0.17    -1.04  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  25.93    0.06    -1.22  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  23.67    0.06    -0.56  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  14.50    0.12    +2.53  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  14.33    0.00    +2.42  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse,...
  13.40    0.29    +0.91  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.12    0.00    +1.67  mooncake::WrappedMasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char>...
  12.06    0.52    +1.79  mooncake::MasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std...
  11.89    0.12    +1.38  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  11.77    0.00    +1.38  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  11.77   11.77    +1.03  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  11.31    0.06    -1.77  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  10.67    0.29    -1.53  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<...
  10.67    0.00    -1.59  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +1.03   10.74   11.77  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   +0.63    1.63    2.26  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   +0.57    1.23    1.80  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   +0.52    0.70    1.22  epoll_ctl@@GLIBC_2.3.2
   +0.46    0.82    1.28  [vdso]
   +0.29    0.12    0.41  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, fals...
   +0.29    0.06    0.35  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   +0.29    0.00    0.29  coro_rpc::coro_connection::send_data(coro_rpc::coro_connection::send_data<asio::basic_stream_sock...
   +0.28    0.82    1.10  pthread_mutex_trylock@GLIBC_2.2.5
   +0.28    1.28    1.57  mooncake::MasterService::ReadReplicaList(mooncake::TenantId const&, std::string, std::allocator<c...
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.80    7.82    7.02  [libc.so.6]
   -0.59    2.34    1.74  pthread_mutex_unlock@@GLIBC_2.2.5
   -0.59    0.93    0.35  mooncake::AllocatedBuffer::AllocatedBuffer(std::shared_ptr<mooncake::BufferAllocatorBase>, void*,...
   -0.54    2.63    2.09  recv@@GLIBC_2.2.5
   -0.50    5.20    4.70  pthread_rwlock_rdlock@@GLIBC_2.34
   -0.48    2.80    2.32  pthread_rwlock_unlock@GLIBC_2.2.5
   -0.41    0.58    0.17  coro_rpc::protocol::router<coro_rpc::protocol::coro_rpc_protocol, std::unordered_map>::route_coro...
   -0.41    0.53    0.12  std::__shared_count<(__gnu_cxx::_Lock_policy)2>::__shared_count(std::__weak_count<(__gnu_cxx::_Lo...
```

