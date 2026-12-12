# Mooncake Master Daily Benchmark Report — 2026-12-12 (✅ PASS)

- **Verdict**: ✅ **PASS**
- **Range**: [`f3baa6c5 → e6b51fa7`](https://github.com/kvcache-ai/Mooncake/compare/f3baa6c53461d51038d671a3317f1f6f0e8016e0...e6b51fa73d506b91af3c5ee1973975d238deb0b1)
- **Run ID**: `daily-20261212-170027-f3baa6c5_vs_e6b51fa7` | **Timestamp**: `2026-12-12T17:00:27` | **Duration**: `762.5s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **PASS** comparing `f3baa6c5` → `e6b51fa7` (11 commit(s) total; **4** touching `mooncake-store/` or `mooncake-common/`).
- **Store Hot-Path Impact**: All profiles passed the noise-aware A/B gate (`fast25-toolagent` Ops/s +0.29%, Put p99 +0.86%; `qwen-bailian-tob` Ops/s -0.16%, Put p99 +2.15%; `freeinference-agent` Ops/s -0.49%, Put p99 -0.07%; `qwen3.5-9b-coldfill` Ops/s -0.38%, Put p99 +0.06%).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 1710 samples @ 99Hz): Top 3 named subsystems account for **50.6%** of on-CPU time — **Route / Hash / Table** (23.4%, +1.84%), **RPC & Coroutine (coro_rpc/asio)** (14.4%, -0.46%), **Locking & Synchronization** (12.8%, -0.97%).

### Memory & Eviction Observations
- `fast25-toolagent`: `1323.7 B/key` (+0.37%), peak RSS `1.546 GiB`, alloc_fail `0`, max evict pass `62.7 ms`, scan ratio `1.38x`/`2.22x`
- `qwen-bailian-tob`: `1262.8 B/key` (-0.82%), peak RSS `1.479 GiB`, alloc_fail `0`, max evict pass `76.8 ms`, scan ratio `1.36x`/`2.09x`
- `freeinference-agent`: `1328.7 B/key` (+1.03%), peak RSS `1.555 GiB`, alloc_fail `0`, max evict pass `153.9 ms`, scan ratio `2.10x`/`9.62x`
- `qwen3.5-9b-coldfill`: `1078.5 B/key` (+0.79%), peak RSS `2.156 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `b5e7c879` [Store] Remove objects by multiple literal key prefixes (#6103) (*Teng Ma*)
- `c5a92b45` [Bugfix] Fix buffer ownership on failed and concurrent registration (#5854) (*Teng Ma*)
- `51d9d3fe` [Store] Optionally pack SSD offload buckets in enqueue order (#5817) (*Zhewen Li*)
- `4ee8cf4a` [Store] Read an owner's LOCAL_DISK batch in bounded chunks (opt-in) (#5825) (*Zhewen Li*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 2 | ✅ PASS | 11211.6 → 11244.3 (+0.29%) | 172609 → 173112 (+0.29%) | 0.17 / 2.82 (-1.14% / +0.86%) | 0.14 / 0.72 (-0.71% / +1.41%) | 0.07 / 0.34 (-1.52% / -0.29%) |
| `qwen-bailian-tob` | 2 | ✅ PASS | 25834.6 → 25793.9 (-0.16%) | 44057 → 43987 (-0.16%) | 0.12 / 0.43 (+0.00% / +2.15%) | 0.06 / 0.12 (+0.00% / +0.85%) | 0.05 / 0.09 (+0.00% / +1.10%) |
| `freeinference-agent` | 2 | ✅ PASS | 5509.8 → 5483.0 (-0.49%) | 118280 → 117703 (-0.49%) | 0.15 / 4.17 (-0.68% / -0.07%) | 0.64 / 1.61 (+1.27% / +1.26%) | 0.07 / 0.71 (+0.00% / -0.28%) |
| `qwen3.5-9b-coldfill` | 2 | ✅ PASS | 2709.7 → 2699.5 (-0.38%) | 298777 → 297654 (-0.38%) | 1.07 / 1.82 (+0.19% / +0.06%) | 0.39 / 0.73 (+2.08% / +5.18%) | 0.19 / 3.88 (+1.59% / -1.07%) |

### Memory & Eviction Health (`jemalloc`, observed pass)

| Profile | Peak RSS (base → cur GiB) | Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 1.541 → 1.546 | 1318.8 → 1323.7 (+0.37%) | 89.7% → 89.7% | 64.9 → 62.7 (-3.50%) | 1.38x / 2.22x | 0 | +0.01pp |
| `qwen-bailian-tob` | 1.491 → 1.479 | 1273.3 → 1262.8 (-0.82%) | 90.0% → 90.0% | 70.8 → 76.8 (+8.49%) | 1.36x / 2.09x | 0 | -0.00pp |
| `freeinference-agent` | 1.555 → 1.555 | 1315.2 → 1328.7 (+1.03%) | 90.8% → 89.9% | 151.1 → 153.9 (+1.87%) | 2.10x / 9.62x | 0 | +0.01pp |
| `qwen3.5-9b-coldfill` | 2.139 → 2.156 | 1070.0 → 1078.5 (+0.79%) | 37.6% → 38.1% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-12/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover any frame to inspect)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=1698 / cur=1710 samples)

| Subsystem | Current CPU% | Base CPU% | Δ% |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **23.39%** | 21.55% | +1.84% |
| Other / System | **19.42%** | 19.96% | -0.55% |
| RPC & Coroutine (coro_rpc/asio) | **14.44%** | 14.90% | -0.46% |
| Locking & Synchronization | **12.81%** | 13.78% | -0.97% |
| Memory Allocator & MemOps | **11.17%** | 12.43% | -1.26% |
| Read & Exist Path (Exist/Get/Lease) | **5.67%** | 5.48% | +0.20% |
| Write Path (PutStart/PutEnd) | **3.92%** | 3.71% | +0.21% |
| Serialization (struct_pack) | **3.10%** | 2.24% | +0.86% |
| Allocator & Placement | **2.51%** | 2.89% | -0.37% |
| Eviction | **1.87%** | 1.59% | +0.28% |
| Metrics & Observability | **1.70%** | 1.47% | +0.22% |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%   Delta%  Function
  11.11   11.11    +0.75  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::route::KeySlot...
   7.54    7.54    +0.59  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   6.37   73.33    -1.16  [libc.so.6]
   6.20    6.37    -0.87  [libjemalloc.so.2]
   5.44    5.44    -0.22  pthread_rwlock_rdlock@@GLIBC_2.34
   4.04    4.04    +0.03  sendmsg@@GLIBC_2.2.5
   3.39    3.39    +0.09  epoll_wait@@GLIBC_2.3.2
   3.39   16.02    +0.45  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncake::MasterS...
   2.22    2.51    +0.63  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, false>::deseri...
   2.05    2.05    -0.78  recv@@GLIBC_2.2.5
   1.99    1.99    -0.90  pthread_rwlock_unlock@GLIBC_2.2.5
   1.93    1.93    +0.28  pthread_mutex_lock@@GLIBC_2.2.5
   1.70    1.99    +0.34  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(std::vector<...
   1.64    1.64    +0.46  [vdso]
   1.64    1.64    -0.66  pthread_mutex_unlock@@GLIBC_2.2.5
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%   Delta%  Function
  27.37    0.23    -0.84  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std::vector<s...
  27.02    0.35    -0.84  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, std::allocat...
  16.02    3.39    +1.01  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncake::MasterS...
  12.51    0.23    +1.44  mooncake::MasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<mooncake::...
  12.51    0.00    +1.44  mooncake::WrappedMasterService::BatchPutEnd(std::pair<unsigned long, unsigned long> const&, std::vector<moo...
  11.81    0.06    +2.04  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allocat...
  11.58    0.00    +1.98  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allocator<std:...
  11.40    0.23    -1.55  coro_io::post_helper<async_simple::Try<std::vector<tl::expected<mooncake::GetReplicaListResponse, mooncake:...
  11.11    0.58    +1.28  mooncake::MasterService::PutEnd(std::pair<unsigned long, unsigned long> const&, mooncake::ObjectMeta const&...
  11.11   11.11    +0.75  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::route::KeySlot...
  10.18    0.18    +1.52  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::allocator<...
  10.06    0.18    -0.01  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<...
   9.12    0.06    -1.65  mooncake::WrappedMasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std::a...
   9.06    0.18    -1.42  mooncake::MasterService::BatchGetReplicaList(std::vector<std::string, std::allocator<char> >, std::allocato...
   6.37    6.20    -0.81  [libjemalloc.so.2]
```

#### A/B Top Self CPU% Increases (`current - base`)

```text
  Delta%   Base%    Cur%  Function
   +0.75   10.37   11.11  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::route::KeySlot...
   +0.64    0.29    0.94  pthread_rwlock_wrlock@GLIBC_2.2.5
   +0.63    1.59    2.22  struct_pack::err_code struct_pack::detail::unpacker<struct_pack::detail::memory_reader, 0ul, false>::deseri...
   +0.59    6.95    7.54  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   +0.47    0.18    0.64  coro_rpc::internal::execute_coro(coro_rpc::internal::execute_coro<coro_rpc::protocol::coro_rpc_protocol, co...
   +0.47    0.18    0.64  mooncake::MasterService::ReadExistence(mooncake::ObjectMetadata const&, std::optional<std::chrono::time_poi...
   +0.46    1.18    1.64  [vdso]
   +0.45    2.94    3.39  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncake::MasterS...
   +0.34    1.35    1.70  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(std::vector<...
   +0.28    1.65    1.93  pthread_mutex_lock@@GLIBC_2.2.5
   +0.23    0.00    0.23  void struct_pack::serialize_to<0ul, std::string, std::allocator<char> >, std::vector<tl::expected<bool, moo...
   +0.23    0.24    0.47  pthread_cond_wait@@GLIBC_2.3.2
```

