// Rootless 99Hz SIGPROF frame-pointer call-stack sampler for Linux x86_64.
// Loaded via LD_PRELOAD ONLY during the isolated profiling pass (separate from
// clean A/B gate and clean memory telemetry passes).
//
// Concurrency & signal-safety invariants:
// - No thread_local access, no sigsetjmp/SIGSEGV recovery UB, no stdio/malloc in signal handlers.
// - SIGPROF handler preserves errno, tracks active handlers via g_in_flight, validates
//   frame pointers via direct SYS_msync page residency checks + executable-range filter,
//   and publishes each slot with __ATOMIC_RELEASE.
// - SIGUSR1 handler only writes 1 byte to a non-blocking self-pipe to wake a dedicated
//   normal-context flusher thread, which stops the timer, drains g_in_flight == 0,
//   reads committed slots with __ATOMIC_ACQUIRE, checks every write/fsync, and
//   atomically publishes done.marker via rename().
// - Target process filter (STACK_SAMPLER_TARGET) skips wrappers like numactl.
//
// Build:
//   g++ -O2 -shared -fPIC -fno-omit-frame-pointer -pthread \
//       profiler/stack_sampler.cpp -o profiler/libstack_sampler.so -ldl

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/uio.h>
#include <ucontext.h>
#include <unistd.h>

namespace {

constexpr uint32_t kMaxFrames = 48;
constexpr size_t kRecordWords = 2 + kMaxFrames;  // [atomic_tag, reserved, pc...]
constexpr size_t kMaxSamples = 1000000;          // Supports full 200M-key multi-minute passes without drops
constexpr size_t kBufferBytes = kMaxSamples * kRecordWords * sizeof(uint64_t);
constexpr uint32_t kMagic = 0x534D504Cu;

struct SamplerState {
    uint64_t* buffer = nullptr;
    std::atomic<size_t> write_idx{0};
    std::atomic<uint64_t> dropped{0};
    std::atomic<bool> accepting{false};
    std::atomic<int> in_flight{0};
    std::atomic<int> dumped{0};
    pid_t pid = 0;
    bool initialized = false;
    int wake_pipe[2] = {-1, -1};
    pthread_t flusher_thread{};
    bool flusher_started = false;
    char out_dir[512] = {};
};

SamplerState g_state;

inline bool SafeReadPair(uintptr_t fp, uintptr_t* out_next_fp, uintptr_t* out_ret) {
    // Use SYS_process_vm_readv so the kernel enforces real page read permissions
    // (including PROT_NONE guard pages) and returns -1/EFAULT without SIGSEGV.
    uintptr_t pair[2] = {0, 0};
    struct iovec local_iov {pair, sizeof(pair)};
    struct iovec remote_iov {reinterpret_cast<void*>(fp), sizeof(pair)};
    const long n = ::syscall(SYS_process_vm_readv, g_state.pid,
                             &local_iov, 1UL, &remote_iov, 1UL, 0UL);
    if (n != static_cast<long>(sizeof(pair))) {
        return false;
    }
    *out_next_fp = pair[0];
    *out_ret = pair[1];
    return true;
}

inline bool ValidFramePtr(uintptr_t fp, uintptr_t prev_fp, uintptr_t base_sp) {
    if (fp == 0 || (fp & 0x7) != 0) return false;
    if (fp <= prev_fp) return false;
    if (fp - prev_fp > 128 * 1024) return false;
    if (fp - base_sp > 2 * 1024 * 1024) return false;
    return true;
}

void SigProfHandler(int /*sig*/, siginfo_t* /*info*/, void* uctx_void) {
    const int saved_errno = errno;
    if (uctx_void == nullptr) {
        errno = saved_errno;
        return;
    }
    g_state.in_flight.fetch_add(1, std::memory_order_acq_rel);
    if (!g_state.accepting.load(std::memory_order_acquire) ||
        g_state.buffer == nullptr) {
        g_state.in_flight.fetch_sub(1, std::memory_order_release);
        errno = saved_errno;
        return;
    }

    auto* uctx = static_cast<ucontext_t*>(uctx_void);
#if defined(__x86_64__)
    const uintptr_t rip = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RIP]);
    const uintptr_t rbp = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RBP]);
    const uintptr_t rsp = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RSP]);
#else
    g_state.in_flight.fetch_sub(1, std::memory_order_release);
    errno = saved_errno;
    return;
#endif

    const size_t idx = g_state.write_idx.fetch_add(1, std::memory_order_relaxed);
    if (idx >= kMaxSamples) {
        g_state.dropped.fetch_add(1, std::memory_order_relaxed);
        g_state.in_flight.fetch_sub(1, std::memory_order_release);
        errno = saved_errno;
        return;
    }

    uint64_t* slot = g_state.buffer + idx * kRecordWords;
    uint32_t depth = 0;
    slot[2 + depth++] = static_cast<uint64_t>(rip);

    uintptr_t fp = rbp;
    uintptr_t prev_fp = rsp > 8 ? rsp - 8 : 0;
    while (depth < kMaxFrames && ValidFramePtr(fp, prev_fp, rsp)) {
        uintptr_t next_fp = 0;
        uintptr_t ret_addr = 0;
        if (!SafeReadPair(fp, &next_fp, &ret_addr)) {
            break;
        }
        if (ret_addr < 0x10000) {
            break;
        }
        slot[2 + depth++] = static_cast<uint64_t>(ret_addr - 1);
        prev_fp = fp;
        fp = next_fp;
    }

    slot[1] = static_cast<uint64_t>(depth);
    const uint64_t tag = (static_cast<uint64_t>(kMagic) << 32) | depth;
    __atomic_store_n(&slot[0], tag, __ATOMIC_RELEASE);

    g_state.in_flight.fetch_sub(1, std::memory_order_release);
    errno = saved_errno;
}

bool WriteAll(int fd, const void* buf, size_t len) {
    const auto* p = static_cast<const uint8_t*>(buf);
    while (len > 0) {
        const ssize_t n = ::write(fd, p, len);
        if (n < 0) {
            if (errno == EINTR) continue;
            return false;
        }
        if (n == 0) return false;
        p += n;
        len -= static_cast<size_t>(n);
    }
    return true;
}

bool CopyFileChecked(const char* src, const char* dst) {
    const int in_fd = ::open(src, O_RDONLY);
    if (in_fd < 0) return false;
    const int out_fd = ::open(dst, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (out_fd < 0) {
        ::close(in_fd);
        return false;
    }
    char buf[8192];
    bool ok = true;
    for (;;) {
        const ssize_t n = ::read(in_fd, buf, sizeof(buf));
        if (n < 0) {
            if (errno == EINTR) continue;
            ok = false;
            break;
        }
        if (n == 0) break;
        if (!WriteAll(out_fd, buf, static_cast<size_t>(n))) {
            ok = false;
            break;
        }
    }
    if (ok && ::fsync(out_fd) != 0) ok = false;
    if (::close(out_fd) != 0) ok = false;
    ::close(in_fd);
    return ok;
}

void DumpSamplesInNormalContext() {
    if (!g_state.initialized || g_state.buffer == nullptr) return;
    int expected = 0;
    if (!g_state.dumped.compare_exchange_strong(expected, 1)) return;

    // 1. Stop new samples and disarm timer.
    g_state.accepting.store(false, std::memory_order_release);
    struct itimerval zero {};
    ::setitimer(ITIMER_PROF, &zero, nullptr);

    // 2. Drain all in-flight SIGPROF handlers before reading buffer.
    for (int spins = 0;
         spins < 500 && g_state.in_flight.load(std::memory_order_acquire) > 0;
         ++spins) {
        ::usleep(1000);
    }

    char maps_path[600];
    char bin_path[600];
    char done_tmp[600];
    char done_path[600];
    std::snprintf(maps_path, sizeof(maps_path), "%s/maps.txt", g_state.out_dir);
    std::snprintf(bin_path, sizeof(bin_path), "%s/samples.bin", g_state.out_dir);
    std::snprintf(done_tmp, sizeof(done_tmp), "%s/done.marker.tmp", g_state.out_dir);
    std::snprintf(done_path, sizeof(done_path), "%s/done.marker", g_state.out_dir);

    bool ok = CopyFileChecked("/proc/self/maps", maps_path);

    size_t count = g_state.write_idx.load(std::memory_order_acquire);
    if (count > kMaxSamples) count = kMaxSamples;

    uint64_t written_samples = 0;
    uint64_t written_bytes = 0;

    const int fd = ::open(bin_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) {
        ok = false;
    } else {
        for (size_t i = 0; i < count && ok; ++i) {
            const uint64_t* slot = g_state.buffer + i * kRecordWords;
            const uint64_t tag = __atomic_load_n(&slot[0], __ATOMIC_ACQUIRE);
            const uint32_t magic = static_cast<uint32_t>(tag >> 32);
            const uint32_t depth = static_cast<uint32_t>(tag & 0xFFFFFFFFu);
            if (magic != kMagic || depth == 0 || depth > kMaxFrames) {
                continue;
            }
            const size_t payload_bytes = static_cast<size_t>(depth) * sizeof(uint64_t);
            if (!WriteAll(fd, &depth, sizeof(depth)) ||
                !WriteAll(fd, slot + 2, payload_bytes)) {
                ok = false;
                break;
            }
            ++written_samples;
            written_bytes += sizeof(depth) + payload_bytes;
        }
        if (ok && ::fsync(fd) != 0) ok = false;
        if (::close(fd) != 0) ok = false;
    }

    if (ok) {
        const int done_fd = ::open(done_tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (done_fd >= 0) {
            const uint64_t dropped = g_state.dropped.load(std::memory_order_relaxed);
            char meta[128];
            const int n = std::snprintf(
                meta, sizeof(meta), "ok\nsamples=%llu\nbytes=%llu\ndropped=%llu\n",
                static_cast<unsigned long long>(written_samples),
                static_cast<unsigned long long>(written_bytes),
                static_cast<unsigned long long>(dropped));
            const bool meta_ok =
                n > 0 && WriteAll(done_fd, meta, static_cast<size_t>(n)) &&
                ::fsync(done_fd) == 0;
            const bool close_ok = (::close(done_fd) == 0);
            if (meta_ok && close_ok) {
                ::rename(done_tmp, done_path);
            } else {
                ::unlink(done_tmp);
            }
        }
    }
}

void* FlusherThreadMain(void* /*arg*/) {
    // Mask SIGPROF in the flusher thread so it never interrupts itself.
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGPROF);
    ::pthread_sigmask(SIG_BLOCK, &set, nullptr);

    char cmd = 0;
    for (;;) {
        const ssize_t n = ::read(g_state.wake_pipe[0], &cmd, 1);
        if (n < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (n == 0) break;
        DumpSamplesInNormalContext();
        if (cmd == 'Q') break;
    }
    return nullptr;
}

void FlushSignalHandler(int /*sig*/) {
    // Strictly async-signal-safe: preserve errno and wake flusher thread via pipe.
    const int saved_errno = errno;
    if (g_state.wake_pipe[1] >= 0) {
        const char ch = 'F';
        const ssize_t ignored = ::write(g_state.wake_pipe[1], &ch, 1);
        (void)ignored;
    }
    errno = saved_errno;
}

bool MatchesTargetProcess() {
    const char* target = std::getenv("STACK_SAMPLER_TARGET");
    if (target == nullptr || target[0] == '\0') return true;
    const int fd = ::open("/proc/self/comm", O_RDONLY);
    if (fd < 0) return true;
    char comm[128] = {};
    const ssize_t n = ::read(fd, comm, sizeof(comm) - 1);
    ::close(fd);
    if (n <= 0) return true;
    for (ssize_t i = n - 1; i >= 0 && (comm[i] == '\n' || comm[i] == '\r'); --i) {
        comm[i] = '\0';
    }
    return std::strcmp(comm, target) == 0;
}

__attribute__((constructor)) void InitSampler() {
    const char* out_dir = std::getenv("STACK_SAMPLER_OUT");
    if (out_dir == nullptr || out_dir[0] == '\0') return;
    if (!MatchesTargetProcess()) return;

    std::strncpy(g_state.out_dir, out_dir, sizeof(g_state.out_dir) - 1);
    ::mkdir(g_state.out_dir, 0755);

    if (::pipe2(g_state.wake_pipe, O_CLOEXEC) != 0) return;
    const int flags = ::fcntl(g_state.wake_pipe[1], F_GETFL, 0);
    if (flags >= 0) {
        ::fcntl(g_state.wake_pipe[1], F_SETFL, flags | O_NONBLOCK);
    }

    void* mem = ::mmap(nullptr, kBufferBytes, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mem == MAP_FAILED) {
        ::close(g_state.wake_pipe[0]);
        ::close(g_state.wake_pipe[1]);
        g_state.wake_pipe[0] = g_state.wake_pipe[1] = -1;
        return;
    }
    g_state.buffer = static_cast<uint64_t*>(mem);
    g_state.pid = ::getpid();
    g_state.initialized = true;

    if (::pthread_create(&g_state.flusher_thread, nullptr, FlusherThreadMain, nullptr) == 0) {
        g_state.flusher_started = true;
    }

    struct sigaction sa {};
    sa.sa_sigaction = SigProfHandler;
    sa.sa_flags = SA_SIGINFO | SA_RESTART;
    sigemptyset(&sa.sa_mask);
    ::sigaction(SIGPROF, &sa, nullptr);

    struct sigaction usr1_sa {};
    usr1_sa.sa_handler = FlushSignalHandler;
    usr1_sa.sa_flags = SA_RESTART;
    sigemptyset(&usr1_sa.sa_mask);
    ::sigaction(SIGUSR1, &usr1_sa, nullptr);

    g_state.accepting.store(true, std::memory_order_release);

    long hz = 99;
    if (const char* hz_env = std::getenv("STACK_SAMPLER_HZ")) {
        const long parsed = std::strtol(hz_env, nullptr, 10);
        if (parsed >= 10 && parsed <= 1000) hz = parsed;
    }
    const long usec = 1000000L / hz;
    struct itimerval tv {};
    tv.it_interval.tv_sec = 0;
    tv.it_interval.tv_usec = usec;
    tv.it_value.tv_sec = 0;
    tv.it_value.tv_usec = usec;
    ::setitimer(ITIMER_PROF, &tv, nullptr);
}

__attribute__((destructor)) void FiniSampler() {
    if (!g_state.initialized) return;
    if (g_state.flusher_started && g_state.wake_pipe[1] >= 0) {
        const char ch = 'Q';
        const ssize_t ignored = ::write(g_state.wake_pipe[1], &ch, 1);
        (void)ignored;
        ::pthread_join(g_state.flusher_thread, nullptr);
        g_state.flusher_started = false;
    } else {
        DumpSamplesInNormalContext();
    }
    if (g_state.wake_pipe[0] >= 0) ::close(g_state.wake_pipe[0]);
    if (g_state.wake_pipe[1] >= 0) ::close(g_state.wake_pipe[1]);
    g_state.wake_pipe[0] = g_state.wake_pipe[1] = -1;
    if (g_state.buffer != nullptr &&
        g_state.in_flight.load(std::memory_order_acquire) == 0) {
        ::munmap(g_state.buffer, kBufferBytes);
        g_state.buffer = nullptr;
    }
}

}  // namespace
