# Mooncake Master Daily Benchmark Report — 2026-12-19 (⚠️ INCONCLUSIVE)

- **Verdict**: ⚠️ **INCONCLUSIVE**
- **Range**: [`ce794880 → 5370adc8`](https://github.com/kvcache-ai/Mooncake/compare/ce794880339e66e971052ee6daec30ccc3d4bd5a...5370adc8975ad6971fc1fa35938d3ae5beef39e8)
- **Run ID**: `daily-20261219-002648-ce794880_vs_5370adc8` | **Timestamp**: `2026-12-19T00:26:48+08:00` | **Duration**: `21624.1s`
- **Build & Runtime**: `RelWithDebInfo (-O3 -g -fno-omit-frame-pointer -DNDEBUG), jemalloc=ON (base=True, cur=True), rpc_threads=64, speed=0, NUMA pinned (master=node0, bench=node1)` | `Linux x86_64 (180 vCPU Intel(R) Xeon(R) Platinum 8457C, 1929 GiB RAM)`

## 1. Triage & Engineering Analysis

### Executive Summary
- **Verdict**: **INCONCLUSIVE** comparing `ce794880` → `5370adc8` (38 commit(s) total; **12** touching `mooncake-store/` or `mooncake-common/`).
- **Noise Gate Note**: `fast25-toolagent, qwen-bailian-tob` returned `INCONCLUSIVE` (host spread or confirmation mismatch; no regression confirmed).
- **Top CPU Bottlenecks** (`fast25-toolagent`, 53343 samples @ 99Hz): Top 3 named subsystems account for **49.8%** of on-CPU time — **Route / Hash / Table** (24.4%, -2.13pp), **Locking & Synchronization** (17.2%, +0.84pp), **Memory Allocator & MemOps** (8.2%, -0.62pp).

### Memory & Eviction Observations
- `fast25-toolagent`: `897.3 B/key` (-0.65%), peak RSS `118.332 GiB`, alloc_fail `0`, max evict pass `12622.6 ms`, scan ratio `4.35x`/`27.47x`
- `qwen-bailian-tob`: `907.6 B/key` (-0.48%), peak RSS `118.519 GiB`, alloc_fail `0`, max evict pass `4167.9 ms`, scan ratio `1.41x`/`2.01x`
- `freeinference-agent`: `894.2 B/key` (-0.10%), peak RSS `121.654 GiB`, alloc_fail `0`, max evict pass `12512.7 ms`, scan ratio `6.63x`/`37.83x`
- `qwen3.5-9b-coldfill`: `896.5 B/key` (-0.03%), peak RSS `167.550 GiB`, alloc_fail `0`

### Store / Common Commits in Range
- `43473609` feat(store): add gather read service for owner-push GET (#6428) (*void*)
- `ccf27fb5` [Store] Add adaptive polling for SSD offload (#5809) (*Yufeng He*)
- `37d42586` [Store-RS] Replace parallelism APIs with weight snapshots (#6504) (*Vincent Gao*)
- `d12b24a7` [Bugfix][CI] Fix TENT librt wheel linkage, Nightly ASan/LSan failures, and flaky CI tests (#6537) (*Wenjie Xu*)
- `b07f695d` [CI/Build] Probe -fexperimental-library for std::jthread and std::stop_token on Clang (#6444) (*Wenjie Xu*)
- `341d4efa` [Store] Keep trace comparisons inconclusive when eviction shares diverge (#6520) (*Sylan1024*)
- `f192b849` [TransferEngine] Load CUDA driver APIs at runtime (#4961) (*Teng Ma*)
- `2c635662` [TransferEngine] Add experimental RDMA DC (mlx5dv DCI/DCT) prototype (#6518) (*Stary*)
- `af641adc` [Bugfix] Fix hot-key fraction underestimation in Master trace profiles (#6517) (*Zhong*)
- `e86048f4` [Store] Demote hot-path UringFile LOG(INFO) calls to VLOG(1) (#6568) (*Chizheng Fang*)
- `a2e5712c` [Bugfix][Store] Protect leased local SSD replicas during bucket eviction (#6438) (*fangrongcan*)
- `d654d5ad` [Bugfix][Store] Fall back to SSD after failed memory reads (#6450) (*Vincent Gao*)

## 2. Historical Trend Charts

![Throughput Trend](charts/trend_throughput.png)

![Latency Trend](charts/trend_latency.png)

![Memory & Eviction Health](charts/trend_memory_eviction.png)

## 3. Per-Profile A/B Metrics

### A/B Throughput & Latency (`base → current`)

| Profile | Amplify | Verdict | Ops/s (base → cur, Δ%, spread) | Keys/s (base → cur, Δ%) | Put p50 / p99 ms (cur, Δp50 / Δp99) | Get p50 / p99 ms (cur, Δp50 / Δp99) | Exist p50 / p99 ms (cur, Δp50 / Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |
| `fast25-toolagent` | 200 | ⚠️ INCONCLUSIVE | 126639.0 → 122276.0 (-3.45%, ±19.5%) | 1980050 → 1911830 (-3.45%) | 2.34 / 11.45 (+11.91% / -3.30%) | 1.10 / 4.16 (+54.35% / -20.17%) | 0.98 / 4.07 (+62.38% / -21.60%) |
| `qwen-bailian-tob` | 200 | ⚠️ INCONCLUSIVE | 149865.0 → 142865.0 (-4.67%, ±29.6%) | 255270 → 243348 (-4.67%) | 1.97 / 6.86 (+2.97% / -1.30%) | 0.95 / 4.25 (+9.79% / -2.86%) | 0.95 / 4.27 (+10.88% / -2.74%) |
| `freeinference-agent` | 200 | ✅ PASS | 68242.6 → 64261.4 (-5.83%, ±11.4%) | 1488090 → 1401280 (-5.83%) | 3.04 / 17.25 (+0.40% / +5.78%) | 2.31 / 11.75 (-2.78% / +4.46%) | 1.16 / 9.64 (-13.58% / +7.11%) |
| `qwen3.5-9b-coldfill` | 187 | ✅ PASS | 23410.7 → 24024.4 (+2.62%, ±3.3%) | 2583000 → 2650710 (+2.62%) | 9.54 / 87.22 (-3.17% / +0.50%) | 3.05 / 43.13 (-5.43% / +0.02%) | 2.83 / 44.32 (-5.69% / -0.04%) |

### Memory & Eviction Health (`jemalloc`, clean observed pass, synchronized `B/key`)

| Profile | Peak RSS (base → cur GiB) | Sync Bytes / Key (base → cur, Δ%) | Peak Util% (base → cur) | Evict Max Pass (base → cur ms) | Scan Ratio avg/max (cur) | AllocFail (cur) | `read_evicted` Δ |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `fast25-toolagent` | 118.458 → 118.332 | 903.2 → 897.3 (-0.65%) | 236.1% → 80.7% | 13633.7 → 12622.6 (-7.42%) | 4.35x / 27.47x | 0 | +0.03pp |
| `qwen-bailian-tob` | 119.097 → 118.519 | 912.0 → 907.6 (-0.48%) | 80.1% → 98.8% | 4350.9 → 4167.9 (-4.21%) | 1.41x / 2.01x | 0 | +0.01pp |
| `freeinference-agent` | 125.998 → 121.654 | 895.1 → 894.2 (-0.10%) | 86.5% → 83.6% | 10675.0 → 12512.7 (+17.21%) | 6.63x / 37.83x | 0 | -0.20pp |
| `qwen3.5-9b-coldfill` | 167.592 → 167.550 | 896.8 → 896.5 (-0.03%) | 40.6% → 38.4% | N/A (no-evict) | N/A | 0 | +0.00pp |

## 4. 2D Latency Matrix (Scale × Offered Load)

![2D Latency vs Offered Load](charts/latency_2d_curves.png)

![2D Scale x Load Heatmap](charts/latency_2d_heatmap.png)

`fast25-toolagent` runs at 64M, 128M, 200M keys and 30k, 60k, 90k, Max target loads. Both builds use the same replay speed. Max runs unpaced. **Off target** means attempted ops/s differed from the target by more than 5% in any run. Gray cells keep the measured latency. Each cell uses 3 A/B pairs. Latencies are medians across runs. The second line shows the mean paired P99 change and its approximate 95% t interval. An interval spanning zero leaves the direction uncertain.

| Key Scale | Target | `--speed` | Measured Ops/s (base → cur) | Error vs target (base → cur) | Put p50 / p99 ms (cur, Δp99) | Get p50 / p99 ms (cur, Δp99) |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `64M` (`amplify=64`) | `30k` | `742` | 30,479 → 30,479 | +1.60% → +1.60% | 0.20 / 4.20 (-0.17%)<br>-0.20% [-0.87%, +0.47%] | 0.15 / 0.85 (+0.00%)<br>-0.01% [-1.57%, +1.54%] |
| `64M` (`amplify=64`) | `60k` | `1483` | 60,889 → 60,889 | +1.48% → +1.48% | 0.22 / 4.96 (-0.60%)<br>-0.39% [-2.48%, +1.71%] | 0.15 / 0.96 (+0.52%)<br>+0.49% [-0.57%, +1.55%] |
| `64M` (`amplify=64`) | `90k` | `2225` | 91,312 → 91,312 | +1.46% → +1.46% | 0.24 / 5.67 (-1.68%)<br>-1.25% [-3.73%, +1.24%] | 0.17 / 1.17 (-0.51%)<br>-0.31% [-1.50%, +0.89%] |
| `64M` (`amplify=64`) | `Max` | `0` | 139,741 → 140,665 | — | 0.37 / 7.51 (-3.23%)<br>-2.73% [-5.65%, +0.18%] | 0.22 / 1.58 (-0.50%)<br>-0.81% [-3.07%, +1.46%] |
| `128M` (`amplify=128`) | `30k` | `371` | 30,001 → 30,001 | +0.00% → +0.00% | 0.21 / 6.15 (-1.11%)<br>-1.42% [-3.06%, +0.21%] | 0.17 / 1.27 (+0.56%)<br>+0.79% [-1.69%, +3.26%] |
| `128M` (`amplify=128`) | `60k` | `742` | 59,978 → 59,978 | -0.04% → -0.04% | 0.25 / 7.84 (+1.53%)<br>+0.24% [-4.18%, +4.65%] | 0.18 / 1.88 (+2.01%)<br>-2.89% [-25.75%, +19.98%] |
| `128M` (`amplify=128`) | `90k` | `1113` | 89,930 → 89,930 | -0.08% → -0.08% | 0.31 / 9.17 (-0.75%)<br>-0.32% [-3.49%, +2.85%] | 0.20 / 2.42 (-1.34%)<br>-1.19% [-2.69%, +0.31%] |
| `128M` (`amplify=128`) | `Max` | `0` | 155,986 → 157,392 | — | 0.79 / 15.81 (-2.43%)<br>-2.38% [-9.02%, +4.25%] | 0.40 / 2.78 (+2.43%)<br>+1.69% [-4.09%, +7.48%] |
| `200M` (`amplify=200`) | `30k` | `237` | 29,952 → 29,952 | -0.16% → -0.16% | 0.22 / 7.79 (+17.28%)<br>+18.59% [-10.06%, +47.24%] | 0.17 / 2.75 (+31.25%)<br>+44.44% [-71.57%, +160.45%] |
| `200M` (`amplify=200`) | `60k` | `475` | 60,015 → 60,015 | +0.02% → +0.02% **Off target** (worst -9.15%) | 0.26 / 10.19 (+6.57%)<br>+15.01% [-41.82%, +71.84%] | 0.19 / 5.10 (+10.19%)<br>+37.24% [-106.31%, +180.80%] |
| `200M` (`amplify=200`) | `90k` | `712` | 89,935 → 89,936 | -0.07% → -0.07% **Off target** (worst -14.39%) | 1.79 / 11.12 (-10.92%)<br>-11.68% [-52.31%, +28.95%] | 0.58 / 4.87 (-13.57%)<br>-19.65% [-55.47%, +16.17%] |
| `200M` (`amplify=200`) | `Max` | `0` | 126,639 → 122,276 | — | 2.34 / 11.45 (-3.30%)<br>-0.32% [-46.10%, +45.46%] | 1.10 / 4.16 (-20.17%)<br>-8.22% [-62.11%, +45.67%] |

## 5. CPU Profiling & Diff FlameGraph

### CPU Hotspot Profiling (`fast25-toolagent`)

**Interactive Diff FlameGraph (SVG)**: [Open Diff FlameGraph for `fast25-toolagent`](https://caicaiis.github.io/mooncake-master-bench-tracker/2026-12-19/diff-flamegraph-fast25-toolagent.svg) (red = CPU% increased vs base, blue = decreased; hover to inspect, click to zoom)

#### CPU Subsystem Breakdown (`fast25-toolagent`, 99Hz SIGPROF, base=57890 / cur=53343 samples)

| Subsystem | Current CPU% | Base CPU% | Δpp |
| :--- | :---: | :---: | :---: |
| Other / System | **24.84%** | 23.97% | +0.87pp |
| Route / Hash / Table | **24.35%** | 26.48% | -2.13pp |
| Locking & Synchronization | **17.24%** | 16.40% | +0.84pp |
| Memory Allocator & MemOps | **8.23%** | 8.85% | -0.62pp |
| RPC & Coroutine (coro_rpc/asio) | **6.68%** | 7.06% | -0.38pp |
| Write Path (PutStart/PutEnd) | **5.05%** | 4.29% | +0.76pp |
| Read & Exist Path (Exist/Get/Lease) | **4.33%** | 4.34% | +0.00pp |
| Eviction | **3.54%** | 3.17% | +0.37pp |
| Metrics & Observability | **2.47%** | 2.40% | +0.06pp |
| Allocator & Placement | **2.13%** | 1.86% | +0.26pp |
| Serialization (struct_pack) | **1.15%** | 1.17% | -0.02pp |

#### Top 15 Leaf (Self) CPU Hotspots

```text
  Self%    Inc%      Δpp  Function
  11.27   11.27    -1.88  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   9.92   82.73    -0.12  [libc.so.6]
   7.27    7.27    -0.22  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   6.14    6.14    +0.45  pthread_rwlock_rdlock@@GLIBC_2.34
   4.93    4.93    +0.69  pthread_rwlock_unlock@GLIBC_2.2.5
   4.02    4.10    -0.46  [libjemalloc.so.2]
   3.25    3.84    +0.79  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   3.25    5.37    +0.71  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   2.74    2.74    -0.04  pthread_mutex_lock@@GLIBC_2.2.5
   2.40   10.89    +0.16  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
   2.32   11.07    +0.32  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   2.07    2.07    -0.07  pthread_mutex_unlock@@GLIBC_2.2.5
   2.07    2.07    +0.17  std::_Hashtable<std::string, std::allocator<char> >, std::pair<std::string, std::allocator<char> ...
   1.91    1.91    +0.42  sendmsg@@GLIBC_2.2.5
   1.72    1.72    -0.05  ylt::metric::basic_static_counter<long>::inc(long) [clone .part.0]
```

#### Top 15 Mooncake / Core Inclusive Hotspots

```text
   Inc%   Self%      Δpp  Function
  34.06    0.04    +1.92  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  33.34    0.17    +2.05  mooncake::WrappedMasterService::BatchPutStart(std::pair<unsigned long, unsigned long> const&, std...
  33.06    0.07    +2.06  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  29.30    0.12    +2.81  mooncake::MasterService::PutStart(std::pair<unsigned long, unsigned long> const&, std::string, st...
  13.13    0.00    +1.66  std::_Function_handler<std::unique_ptr<std::__future_base::_Result_base, std::__future_base::_Res...
  12.99    0.14    +1.65  mooncake::metadata::LeaseEvictionIndex::ShardedCursor::VisitRange(unsigned long, unsigned long, s...
  12.79    0.38    +1.63  std::_Function_handler<bool (mooncake::metadata::EvictionIndex::Entry const&), mooncake::eviction...
  12.27    0.13    +0.94  mooncake::MasterService::AllocateAndInsertMetadata(mooncake::MasterService::MetadataAccessorRW&, ...
  11.94    0.06    -2.48  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  11.29    0.03    -2.33  mooncake::WrappedMasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, st...
  11.27   11.27    -1.88  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
  11.24    0.00    -2.30  mooncake::MasterService::BatchExistKey(std::vector<std::string, std::allocator<char> >, std::allo...
  11.07    2.32    +1.33  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
  10.93    0.03    -0.07  asio::detail::executor_op<asio::detail::binder0<coro_io::post_helper<async_simple::Try<std::vecto...
  10.89    2.40    +0.25  mooncake::MasterService::MetadataAccessorRW::MetadataAccessorRW(mooncake::MasterService*, mooncak...
```

#### A/B Top Self CPU Increases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   +0.79    2.47    3.25  mooncake::route::Guard<(mooncake::LockMode)1>::~Guard()
   +0.71    2.53    3.25  mooncake::MasterService::InsertMetadata(mooncake::MasterService::MetadataAccessorRW&, std::pair<u...
   +0.69    4.24    4.93  pthread_rwlock_unlock@GLIBC_2.2.5
   +0.45    5.69    6.14  pthread_rwlock_rdlock@@GLIBC_2.34
   +0.44    0.96    1.40  mooncake::route::Guard<(mooncake::LockMode)1>::TearDown() const
   +0.42    1.49    1.91  sendmsg@@GLIBC_2.2.5
   +0.36    1.00    1.36  mooncake::route::Guard<(mooncake::LockMode)0>::~Guard()
   +0.32    1.99    2.32  mooncake::eviction::Evictor::Pass::RunEntry(mooncake::metadata::EvictionIndex::Entry const&, bool)
   +0.23    0.89    1.12  pthread_cond_signal@@GLIBC_2.3.2
   +0.19    0.62    0.81  mooncake::OffsetBufferAllocator::allocate(unsigned long)
```

#### A/B Top Self CPU Decreases (`current - base`, in pp)

```text
     Δpp   Base%    Cur%  Function
   -1.88   13.15   11.27  std::__detail::_Node_iterator<std::pair<std::string, std::allocator<char> > const, mooncake::rout...
   -0.46    4.48    4.02  [libjemalloc.so.2]
   -0.33    1.38    1.04  epoll_wait@@GLIBC_2.3.2
   -0.26    1.76    1.50  void mooncake::route::ObjectRoute::BatchReadGrouped<mooncake::MasterService::BatchExistKeyImpl(st...
   -0.22    7.49    7.27  std::_Hash_bytes(void const*, unsigned long, unsigned long)@@CXXABI_1.3.5
   -0.19    0.54    0.36  std::_Function_handler<void (mooncake::Replica&), mooncake::MasterService::PutEnd(std::pair<unsig...
   -0.15    0.93    0.77  [vdso]
   -0.15    1.54    1.40  recv@@GLIBC_2.2.5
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

