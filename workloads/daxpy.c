/* Shared-memory pthread DAXPY. The calling thread is worker zero, so P
 * workers need exactly P simulated hardware contexts, not P+1.
 * ROI markers exclude allocation, thread creation, warmup, joining and checking.
 * Both ROI spin barriers are intentionally included in the measured region.
 * Active polling avoids the blocking-futex suspension path that panicked in
 * the target MinorCPU build. This changes synchronization overhead, not FU
 * semantics. It is not an energy-saving replacement for sleeping barriers.
 */
#define _GNU_SOURCE
#define _XOPEN_SOURCE 700
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef WITH_GEM5
#include <gem5/m5ops.h>
#endif

typedef struct {
    size_t begin, end;
    unsigned id;
    double warm_checksum;
} Worker;

static double *x, *y;
static const double alpha = 1.25;
static unsigned repeats;
static int empty_control;
/* Each barrier is used exactly once. No reset/generation reuse is permitted.
 * The acq_rel RMW chain publishes prior arrivals' writes; the acquire load
 * observing the final count makes every participant's prior writes visible.
 * Polling is bounded by the simulator/host timeout, not unsynchronized flags.
 */
typedef struct {
    _Alignas(64) atomic_uint arrived;
    unsigned participants;
} OneShotBarrier;
_Static_assert(ATOMIC_INT_LOCK_FREE == 2,
               "This workload requires always-lock-free integer atomics");
static OneShotBarrier ready, start, finish, release_workers;

static double initial_x(size_t i) { return (double)(i % 29) / 16.0; }
static double initial_y(size_t i) { return (double)(i % 17) / 16.0; }

static void kernel(const Worker *w, unsigned iterations)
{
    for (unsigned r = 0; r < iterations; ++r) {
        for (size_t i = w->begin; i < w->end; ++i) {
            y[i] = alpha * x[i] + y[i];
        }
    }
}

static void wait_barrier(OneShotBarrier *barrier)
{
    unsigned previous = atomic_fetch_add_explicit(&barrier->arrived, 1,
                                                   memory_order_acq_rel);
    if (previous >= barrier->participants) {
        fprintf(stderr, "One-shot barrier reused or over-subscribed\n");
        exit(EXIT_FAILURE);
    }
    while (atomic_load_explicit(&barrier->arrived, memory_order_acquire)
           != barrier->participants) {
        /* Compiler fence only: no sleep, futex, WFE, or scheduler yield. */
        atomic_signal_fence(memory_order_seq_cst);
    }
}

static void *worker(void *opaque)
{
    Worker *w = opaque;
    /* First touch and warmup occur on the thread's own partition. */
    for (size_t i = w->begin; i < w->end; ++i) {
        x[i] = initial_x(i);
        y[i] = initial_y(i);
    }
    kernel(w, 1);
    /* Consume warmup results so optimization cannot discard the warmup. */
    for (size_t i = w->begin; i < w->end; ++i) w->warm_checksum += y[i];
    for (size_t i = w->begin; i < w->end; ++i) y[i] = initial_y(i);
    wait_barrier(&ready);
#ifdef WITH_GEM5
    if (w->id == 0) m5_exit(0); /* Python resets statistics here. */
#endif
    wait_barrier(&start);
    if (!empty_control) kernel(w, repeats);
    wait_barrier(&finish);
#ifdef WITH_GEM5
    if (w->id == 0) m5_exit(0); /* Python dumps the ROI before resuming. */
#endif
    wait_barrier(&release_workers);
    return NULL;
}

static unsigned long parse_number(const char *s, unsigned long low,
                                  unsigned long high)
{
    char *end = NULL;
    errno = 0;
    unsigned long value = strtoul(s, &end, 10);
    if (errno || end == s || *end != '\0' || value < low || value > high) {
        fprintf(stderr, "Invalid numeric argument: %s\n", s);
        exit(EXIT_FAILURE);
    }
    return value;
}

int main(int argc, char **argv)
{
    if (argc != 5) {
        fprintf(stderr, "Usage: %s THREADS N REPEATS EMPTY_CONTROL\n", argv[0]);
        return EXIT_FAILURE;
    }
    const unsigned threads = (unsigned)parse_number(argv[1], 1, 8);
    const size_t n = (size_t)parse_number(argv[2], 1, 1UL << 24);
    repeats = (unsigned)parse_number(argv[3], 1, 100000);
    empty_control = (int)parse_number(argv[4], 0, 1);
    if (posix_memalign((void **)&x, 64, n * sizeof(*x)) ||
        posix_memalign((void **)&y, 64, n * sizeof(*y))) {
        fprintf(stderr, "Allocation failed\n");
        free(x); free(y);
        return EXIT_FAILURE;
    }
    OneShotBarrier *barriers[] = {&ready, &start, &finish, &release_workers};
    for (size_t i = 0; i < sizeof(barriers)/sizeof(barriers[0]); ++i) {
        atomic_init(&barriers[i]->arrived, 0);
        barriers[i]->participants = threads;
    }
    printf("SYNC mode=atomic_spin barriers=one_shot join=tryjoin_poll\n");
    pthread_t ids[8];
    Worker workers[8];
    for (unsigned t = 0; t < threads; ++t) {
        workers[t] = (Worker){n * t / threads, n * (t + 1) / threads, t, 0.0};
    }
    for (unsigned t = 1; t < threads; ++t) {
        int rc = pthread_create(&ids[t], NULL, worker, &workers[t]);
        if (rc) {
            fprintf(stderr, "pthread_create failed: %s; need %u contexts\n", strerror(rc), threads);
            exit(EXIT_FAILURE);
        }
    }
    worker(&workers[0]);
    for (unsigned t = 1; t < threads; ++t) {
        /* GNU/Linux nonblocking join. A normal pthread_join may sleep on a
         * futex even after the final barrier, outside the timed region. */
        int rc;
        do {
            rc = pthread_tryjoin_np(ids[t], NULL);
            if (rc == EBUSY) atomic_signal_fence(memory_order_seq_cst);
        } while (rc == EBUSY);
        if (rc) { fprintf(stderr, "join failed: %s\n", strerror(rc)); return EXIT_FAILURE; }
    }
    double max_error = 0.0;
    long double checksum = 0.0L;
    for (size_t i = 0; i < n; ++i) {
        double expected = initial_y(i) + (empty_control ? 0 : repeats) * alpha * initial_x(i);
        double error = fabs(y[i] - expected);
        if (!isfinite(y[i]) || error > 1e-10) {
            fprintf(stderr, "FAIL index=%zu got=%.17g expected=%.17g\n", i, y[i], expected);
            return EXIT_FAILURE;
        }
        if (error > max_error) max_error = error;
        checksum += y[i];
    }
    printf("DAXPY_RESULT threads=%u n=%zu repeats=%u control=%d checksum=%.12Lf max_error=%.3g PASS\n",
           threads, n, repeats, empty_control, checksum, max_error);
    for (unsigned t = 0; t < threads; ++t) {
        printf("WORKER id=%u begin=%zu end=%zu warm_checksum=%.6f\n",
               t, workers[t].begin, workers[t].end, workers[t].warm_checksum);
    }
    free(x); free(y);
    return EXIT_SUCCESS;
}
