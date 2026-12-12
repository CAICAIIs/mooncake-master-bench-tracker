// Rootless 99Hz SIGPROF frame-pointer call-stack sampler for Linux x86_64.
// Loaded via LD_PRELOAD ONLY during the isolated post-gate profiling pass so
// clean A/B throughput and latency runs remain completely uncontaminated.
//
// Build:
//   g++ -O2 -shared -fPIC -fno-omit-frame-pointer -pthread \
//       profiler/stack_sampler.cpp -o profiler/libstack_sampler.so -ldl
//
// Env:
//   STACK_SAMPLER_OUT=/path/to/output_dir   (required to enable sampling)
//   STACK_SAMPLER_HZ=99                     (optional, default 99)

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <atomic>
#include <csetjmp>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <ucontext.h>
#include <unistd.h>

namespace {

constexpr uint32_t kMaxFrames = 48;
constexpr size_t kRecordWords = 2 + kMaxFrames;  // [magic_depth, reserved, pc...]
constexpr size_t kMaxSamples = 250000;
constexpr size_t kBufferBytes = kMaxSamples * kRecordWords * sizeof(uint64_t);

struct SamplerState {
    uint64_t* buffer = nullptr;
    std::atomic<size_t> write_idx{0};
    std::atomic<uint64_t> dropped{0};
    std::atomic<int> dumped{0};
    bool enabled = false;
    char out_dir[512] = {};
    struct sigaction prev_term {};
    struct sigaction prev_int {};
    struct sigaction prev_segv {};
};

SamplerState g_state;

thread_local uintptr_t tl_stack_lo = 0;
thread_local uintptr_t tl_stack_hi = 0;
thread_local bool tl_stack_init = false;
thread_local volatile sig_atomic_t tl_in_unwind = 0;
thread_local sigjmp_buf tl_segv_jmp;

void InitThreadStackBoundsFromSp(uintptr_t sp) {
    constexpr uintptr_t kUpWindow = 2 * 1024 * 1024;
    tl_stack_lo = sp;
    tl_stack_hi = sp + kUpWindow;
    tl_stack_init = true;
}

inline bool ValidFramePtr(uintptr_t fp, uintptr_t prev_fp, uintptr_t hi) {
    if (fp == 0 || (fp & 0x7) != 0) return false;
    if (fp <= prev_fp) return false;
    if (fp - prev_fp > 256 * 1024) return false;
    if (fp + 16 > hi) return false;
    return true;
}

void SafeSegvHandler(int sig, siginfo_t* info, void* uctx) {
    if (tl_in_unwind) {
        tl_in_unwind = 0;
        siglongjmp(tl_segv_jmp, 1);
    }
    if ((g_state.prev_segv.sa_flags & SA_SIGINFO) &&
        g_state.prev_segv.sa_sigaction != nullptr) {
        g_state.prev_segv.sa_sigaction(sig, info, uctx);
    } else if (g_state.prev_segv.sa_handler != SIG_DFL &&
               g_state.prev_segv.sa_handler != SIG_IGN &&
               g_state.prev_segv.sa_handler != nullptr) {
        g_state.prev_segv.sa_handler(sig);
    } else {
        ::signal(sig, SIG_DFL);
        ::raise(sig);
    }
}

void SigProfHandler(int /*sig*/, siginfo_t* /*info*/, void* uctx_void) {
    if (!g_state.enabled || g_state.buffer == nullptr || uctx_void == nullptr) {
        return;
    }
    if (tl_in_unwind) {
        return;
    }

    auto* uctx = static_cast<ucontext_t*>(uctx_void);
#if defined(__x86_64__)
    const uintptr_t rip = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RIP]);
    const uintptr_t rbp = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RBP]);
    const uintptr_t rsp = static_cast<uintptr_t>(uctx->uc_mcontext.gregs[REG_RSP]);
#else
    return;
#endif

    if (!tl_stack_init || rsp < tl_stack_lo || rsp > tl_stack_hi) {
        InitThreadStackBoundsFromSp(rsp);
    }

    const size_t idx = g_state.write_idx.fetch_add(1, std::memory_order_relaxed);
    if (idx >= kMaxSamples) {
        g_state.dropped.fetch_add(1, std::memory_order_relaxed);
        return;
    }

    uint64_t* slot = g_state.buffer + idx * kRecordWords;
    uint32_t depth = 0;
    slot[2 + depth++] = static_cast<uint64_t>(rip);

    uintptr_t fp = rbp;
    uintptr_t prev_fp = rsp > 8 ? rsp - 8 : 0;
    const uintptr_t hi = tl_stack_hi;

    // Guard frame-pointer walk against third-party libraries compiled without
    // frame pointers that repurpose RBP.
    if (sigsetjmp(tl_segv_jmp, 1) == 0) {
        tl_in_unwind = 1;
        while (depth < kMaxFrames && ValidFramePtr(fp, prev_fp, hi)) {
            const auto* frame = reinterpret_cast<const uintptr_t*>(fp);
            const uintptr_t next_fp = frame[0];
            const uintptr_t ret_addr = frame[1];
            if (ret_addr < 0x1000) {
                break;
            }
            slot[2 + depth++] = static_cast<uint64_t>(ret_addr - 1);
            prev_fp = fp;
            fp = next_fp;
        }
        tl_in_unwind = 0;
    } else {
        tl_in_unwind = 0;
    }

    slot[0] = (0x534D504Cull << 32) | static_cast<uint64_t>(depth);
    slot[1] = static_cast<uint64_t>(depth);
}

void WriteAll(int fd, const void* buf, size_t len) {
    const auto* p = static_cast<const uint8_t*>(buf);
    while (len > 0) {
        const ssize_t n = ::write(fd, p, len);
        if (n <= 0) break;
        p += n;
        len -= static_cast<size_t>(n);
    }
}

void CopyFileSimple(const char* src, const char* dst) {
    const int in_fd = ::open(src, O_RDONLY);
    if (in_fd < 0) return;
    const int out_fd = ::open(dst, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (out_fd < 0) {
        ::close(in_fd);
        return;
    }
    char buf[8192];
    for (;;) {
        const ssize_t n = ::read(in_fd, buf, sizeof(buf));
        if (n <= 0) break;
        WriteAll(out_fd, buf, static_cast<size_t>(n));
    }
    ::close(out_fd);
    ::close(in_fd);
}

void DumpSamplesOnce() {
    if (!g_state.enabled || g_state.buffer == nullptr) return;
    int expected = 0;
    if (!g_state.dumped.compare_exchange_strong(expected, 1)) return;

    // Stop profiling timer before writing.
    struct itimerval zero {};
    ::setitimer(ITIMER_PROF, &zero, nullptr);

    char maps_path[600];
    char bin_path[600];
    char done_path[600];
    std::snprintf(maps_path, sizeof(maps_path), "%s/maps.txt", g_state.out_dir);
    std::snprintf(bin_path, sizeof(bin_path), "%s/samples.bin", g_state.out_dir);
    std::snprintf(done_path, sizeof(done_path), "%s/done.marker", g_state.out_dir);

    CopyFileSimple("/proc/self/maps", maps_path);

    size_t count = g_state.write_idx.load(std::memory_order_acquire);
    if (count > kMaxSamples) count = kMaxSamples;

    const int fd = ::open(bin_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        for (size_t i = 0; i < count; ++i) {
            const uint64_t* slot = g_state.buffer + i * kRecordWords;
            const uint32_t magic = static_cast<uint32_t>(slot[0] >> 32);
            const uint32_t depth = static_cast<uint32_t>(slot[0] & 0xFFFFFFFFu);
            if (magic != 0x534D504Cu || depth == 0 || depth > kMaxFrames) {
                continue;
            }
            WriteAll(fd, &depth, sizeof(depth));
            WriteAll(fd, slot + 2, depth * sizeof(uint64_t));
        }
        ::close(fd);
    }
    const int done_fd = ::open(done_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (done_fd >= 0) {
        ::close(done_fd);
    }
}

void FlushSignalHandler(int /*sig*/) {
    DumpSamplesOnce();
}

void TerminationHandler(int sig) {
    DumpSamplesOnce();
    const struct sigaction* prev =
        (sig == SIGTERM) ? &g_state.prev_term : &g_state.prev_int;
    if (prev->sa_handler == SIG_DFL || prev->sa_handler == SIG_IGN ||
        prev->sa_handler == nullptr) {
        ::signal(sig, SIG_DFL);
        ::raise(sig);
    } else {
        prev->sa_handler(sig);
    }
}

__attribute__((constructor)) void InitSampler() {
    const char* out_dir = std::getenv("STACK_SAMPLER_OUT");
    if (out_dir == nullptr || out_dir[0] == '\0') {
        return;
    }
    std::strncpy(g_state.out_dir, out_dir, sizeof(g_state.out_dir) - 1);
    ::mkdir(g_state.out_dir, 0755);

    void* mem = ::mmap(nullptr, kBufferBytes, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mem == MAP_FAILED) {
        return;
    }
    g_state.buffer = static_cast<uint64_t*>(mem);
    g_state.enabled = true;

    struct sigaction segv_sa {};
    segv_sa.sa_sigaction = SafeSegvHandler;
    segv_sa.sa_flags = SA_SIGINFO | SA_NODEFER;
    sigemptyset(&segv_sa.sa_mask);
    ::sigaction(SIGSEGV, &segv_sa, &g_state.prev_segv);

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

    struct sigaction term_sa {};
    term_sa.sa_handler = TerminationHandler;
    term_sa.sa_flags = SA_RESTART;
    sigemptyset(&term_sa.sa_mask);
    ::sigaction(SIGTERM, &term_sa, &g_state.prev_term);
    ::sigaction(SIGINT, &term_sa, &g_state.prev_int);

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
    DumpSamplesOnce();
    if (g_state.buffer != nullptr) {
        ::munmap(g_state.buffer, kBufferBytes);
        g_state.buffer = nullptr;
    }
}

}  // namespace
