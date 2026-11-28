/* Shared-memory pthread DAXPY. The calling thread is worker zero, so P
 * workers need exactly P simulated hardware contexts, not P+1.
 * ROI markers exclude allocation, thread creation, warmup, joining and checking.
 * Both ROI barriers are intentionally included in the measured region.
 */
#define _XOPEN_SOURCE 700
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdint.h>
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
static pthread_barrier_t ready, start, finish, release_workers;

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

static void wait_barrier(pthread_barrier_t *barrier)
{
    int rc = pthread_barrier_wait(barrier);
    if (rc != 0 && rc != PTHREAD_BARRIER_SERIAL_THREAD) {
        fprintf(stderr, "barrier failure: %s\n", strerror(rc));
        exit(EXIT_FAILURE);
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
    pthread_barrier_t *barriers[] = {&ready, &start, &finish, &release_workers};
    for (size_t i = 0; i < sizeof(barriers)/sizeof(barriers[0]); ++i) {
        int rc = pthread_barrier_init(barriers[i], NULL, threads);
        if (rc) { fprintf(stderr, "barrier init: %s\n", strerror(rc)); return EXIT_FAILURE; }
    }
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
        int rc = pthread_join(ids[t], NULL);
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
    for (size_t i = 0; i < sizeof(barriers)/sizeof(barriers[0]); ++i) pthread_barrier_destroy(barriers[i]);
    free(x); free(y);
    return EXIT_SUCCESS;
}
