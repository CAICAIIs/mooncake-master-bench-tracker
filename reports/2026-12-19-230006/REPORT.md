# Mooncake Master Daily Benchmark Report — 2026-12-19 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`5370adc8 → f455d904`](https://github.com/kvcache-ai/Mooncake/compare/5370adc8975ad6971fc1fa35938d3ae5beef39e8...f455d904a399222d8fee22cdade421d928858e49)
- **Run ID**: `daily-20261219-230006-5370adc8_vs_f455d904` | **Timestamp**: `2026-12-19T23:00:06+08:00` | **Duration**: `16505.1s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `5370adc8` → `f455d904` (1 commit(s) total; **0** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `freeinference-agent` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 57135 samples @ 99Hz): Top 3 named subsystems account for **50.5%** of on-CPU time — **Route / Hash / Table** (25.5%, -0.28pp), **Locking & Synchronization** (16.4%, +0.20pp), **Memory Allocator & MemOps** (8.7%, -0.08pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `896.6 B/key` (-0.22%), peak RSS `118.063 GiB`, alloc_fail `0`, max evict pass `13270.6 ms`, scan ratio `3.79x`/`22.47x`
- `qwen-bailian-tob`: `909.6 B/key` (-0.13%), peak RSS `118.789 GiB`, alloc_fail `0`, max evict pass `4118.8 ms`, scan ratio `1.41x`/`2.03x`
- `freeinference-agent`: `894.4 B/key` (+0.00%), peak RSS `123.063 GiB`, alloc_fail `0`, max evict pass `12816.8 ms`, scan ratio `6.13x`/`28.78x`
- `qwen3.5-9b-coldfill`: `896.8 B/key` (+0.02%), peak RSS `167.601 GiB`, alloc_fail `0`

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ✅ PASS | 136495.0 → 126110.0 (-7.61%, ±12.6%) | 2134160 → 1971770 (-7.61%) | 1.96 / 12.32 (+0.10% / -3.45%) | 0.55 / 5.16 (-18.69% / +15.76%) | 0.46 / 5.11 (-17.58% / +16.24%) |
| `qwen-bailian-tob` | 200 | ✅ PASS | 142769.0 → 142428.0 (-0.24%, ±13.0%) | 243183 → 242602 (-0.24%) | 1.99 / 6.77 (+1.48% / -7.73%) | 0.93 / 4.19 (+0.11% / -11.48%) | 0.93 / 4.19 (-0.22% / -11.35%) |
| `freeinference-agent` | 200 | ⚠️ INCONCLUSIVE | 72441.9 → 61840.2 (-14.63%, ±31.6%) | 1579660 → 1348480 (-14.63%) | 3.37 / 17.13 (+21.67% / +1.82%) | 2.48 / 11.91 (+4.87% / +10.18%) | 1.43 / 9.69 (+13.27% / +16.05%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 23914.9 → 23579.7 (-1.40%, ±2.8%) | 2638630 → 2601650 (-1.40%) | 10.02 / 86.89 (+4.19% / +1.37%) | 3.22 / 42.67 (+4.21% / -0.67%) | 3.01 / 44.01 (+5.18% / -0.29%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 117.823 → 118.063 | 898.6 → 896.6 (-0.22%) | 80.5% → 80.6% | 13542.0 → 13270.6 (-2.00%) | 3.79x / 22.47x | 0 | +0.02pp |
| `qwen-bailian-tob` | 118.903 → 118.789 | 910.8 → 909.6 (-0.13%) | 80.1% → 80.1% | 4263.8 → 4118.8 (-3.40%) | 1.41x / 2.03x | 0 | +0.01pp |
| `freeinference-agent` | 121.988 → 123.063 | 894.4 → 894.4 (+0.00%) | 83.8% → 84.5% | 9015.6 → 12816.8 (+42.16%) | 6.13x / 28.78x | 0 | +0.27pp |
| `qwen3.5-9b-coldfill` | 167.553 → 167.601 | 896.6 → 896.8 (+0.02%) | 38.4% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M: 30k, 60k, 90k, Max; 128M: 30k, 60k, 90k, Max; 200M: Max. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) | Missed Deadlines (base → cur) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.20 / 4.19 (+0.12%)<br>+0.05% [-0.21%, +0.30%] | 0.15 / 0.85 (-0.35%)<br>+0.16% [-1.15%, +1.47%] | 162k → 162k |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.22 / 4.98 (-0.04%)<br>+0.02% [-0.40%, +0.44%] | 0.15 / 0.96 (+0.00%)<br>+0.02% [-0.98%, +1.02%] | 403k → 403k |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.24 / 5.72 (+0.46%)<br>+0.20% [-1.04%, +1.43%] | 0.17 / 1.19 (+0.34%)<br>+0.57% [-0.53%, +1.67%] | 791k → 787k |
| `64M` (`amplify=64`) | `Max` | `0` | 139,548 → 138,977 | — | 0.39 / 7.53 (+1.20%)<br>+1.45% [-0.27%, +3.16%] | 0.22 / 1.61 (+1.77%)<br>+1.71% [+1.10%, +2.32%] | 0 → 0 |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.21 / 6.12 (-0.68%)<br>-0.22% [-6.28%, +5.85%] | 0.17 / 1.25 (+0.73%)<br>+0.09% [-7.10%, +7.27%] | 242k → 240k |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.25 / 7.84 (+2.42%)<br>+2.14% [-0.97%, +5.25%] | 0.18 / 1.89 (-0.26%)<br>-0.55% [-3.13%, +2.04%] | 642k → 647k |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.31 / 9.21 (+0.33%)<br>-0.02% [-3.56%, +3.52%] | 0.20 / 2.49 (-0.52%)<br>-0.95% [-11.16%, +9.26%] | 1.42M → 1.43M |
| `128M` (`amplify=128`) | `Max` | `0` | 156,900 → 154,129 | — | 0.78 / 16.17 (+2.49%)<br>+1.64% [-0.32%, +3.60%] | 0.39 / 2.88 (+0.52%)<br>-0.08% [-4.18%, +4.02%] | 0 → 0 |
| `200M` (`amplify=200`) | `Max` | `0` | 136,495 → 126,110 | — | 1.96 / 12.32 (-3.45%)<br>-4.38% [-18.17%, +9.41%] | 0.55 / 5.16 (+15.76%)<br>+21.37% [-24.86%, +67.61%] | — |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-19-230006/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=55458 / cur=57135 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Route / Hash / Table | **25.46%** | 25.75% | -0.28pp |
| Other / System | **24.38%** | 24.07% | +0.31pp |
| Locking & Synchronization | **16.36%** | 16.16% | +0.20pp |
| Memory Allocator & MemOps | **8.72%** | 8.80% | -0.08pp |
| RPC & Coroutine (coro_rpc/asio) | **6.82%** | 7.02% | -0.20pp |
| Write Path (PutStart/PutEnd) | **4.47%** | 4.41% | +0.07pp |
| Read & Exist Path (Exist/Get/Lease) | **4.35%** | 4.34% | +0.02pp |
| Eviction | **3.37%** | 3.46% | -0.08pp |
| Metrics & Observability | **2.70%** | 2.63% | +0.07pp |
| Allocator & Placement | **2.21%** | 2.17% | +0.04pp |
| Serialization (struct_pack) | **1.15%** | 1.20% | -0.05pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  12.28   12.28    -0.20  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  10.25   82.84    +0.34  [libc.so.6]
   7.47    7.47    +0.02  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   5.87    5.87    +0.25  pthread_rwlock_rdlock@@GLIBC_2.34
   4.35    4.44    -0.01  [libjemalloc.so.2]
   4.17    4.17    +0.02  pthread_rwlock_unlock@GLIBC_2.2.5
   2.76    2.76    -0.06  pthread_mutex_lock@@GLIBC_2.2.5
   2.69    3.31    -0.04  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   2.61    5.05    +0.04  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   2.38   10.78    +0.04  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.21   11.05    -0.01  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   2.10    2.10    -0.01  pthread_mutex_unlock@@GLIBC_2.2.5
   1.98    1.98    -0.07  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   1.80    1.80    +0.06  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   1.75    1.75    -0.02  sendmsg@@GLIBC_2.2.5
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  32.84    0.04    +0.22  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  31.99    0.15    +0.20  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  31.72    0.07    +0.18  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  28.24    0.12    +0.18  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  12.92    0.00    +0.10  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  12.82    0.08    -0.25  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  12.79    0.12    +0.09  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  12.61    0.31    +0.12  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  12.28   12.28    -0.20  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  12.07    0.07    -0.12  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  11.99    0.00    -0.16  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  11.72    0.10    +0.01  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  11.05    2.21    +0.23  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
  10.98    0.04    +0.18  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  10.81    0.20    -0.08  mooncake::MasterService::BatchExistKeyImpl(std::vector<std::string, std::allocator<char> >, std::...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.34    9.91   10.25  [libc.so.6]
   +0.25    5.62    5.87  pthread_rwlock_rdlock@@GLIBC_2.34
   +0.13    0.93    1.07  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   +0.06    1.73    1.80  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
   +0.06    0.26    0.32  mooncake::route::SlotHandle::reset()
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -0.20   12.48   12.28  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   -0.11    1.69    1.57  mooncake::StorageUsageTracker::GetUsage() const
   -0.10    1.48    1.37  recv@@GLIBC_2.2.5
   -0.09    0.70    0.61  mooncake::AllocatedBuffer::get_descriptor(std::optional<mooncake::SegmentLocality>*) const
   -0.09    0.17    0.08  mooncake::ReplicaAllocator<mooncake::RandomPlacementPolicy>::Allocate(mooncake::ScopedPlacementRe...
   -0.07    2.06    1.98  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   -0.06    2.82    2.76  pthread_mutex_lock@@GLIBC_2.2.5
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

