// Minimal device scheduler wakeup-latency probe (no reboot, no global knob writes)
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sched.h>

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}
static long read_slices(void) {
    FILE *f = fopen("/proc/self/schedstat", "r");
    long a = 0, b = 0, c = -1;
    if (f) { if (fscanf(f, "%ld %ld %ld", &a, &b, &c) != 3) c = -1; fclose(f); }
    return c;
}
static int cmpd(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    double period = 16e-3, dur = 4.0, burst = 2e-3;
    int cpu = -1;
    const char *cg = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--period-ms")) period = atof(argv[++i]) / 1000.0;
        else if (!strcmp(argv[i], "--dur")) dur = atof(argv[++i]);
        else if (!strcmp(argv[i], "--burst-us")) burst = atof(argv[++i]) / 1e6;
        else if (!strcmp(argv[i], "--cpu")) cpu = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--cgroup")) cg = argv[++i];
    }
    if (cg) {
        char p[256];
        snprintf(p, sizeof(p), "%s/cgroup.procs", cg);
        FILE *f = fopen(p, "w");
        if (!f) { perror("cgroup join"); }
        else { fprintf(f, "%d\n", getpid()); fclose(f); }
    }
    if (cpu >= 0) {
        cpu_set_t set;
        CPU_ZERO(&set);
        CPU_SET(cpu, &set);
        if (sched_setaffinity(0, sizeof(set), &set))
            perror("sched_setaffinity");
    }
    int cap = (int)(dur / period) + 16;
    double *err = malloc(sizeof(double) * cap);
    int n = 0, missed = 0;
    long s0 = read_slices();
    double nxt = now() + period, stop = now() + dur;
    while (now() < stop && n < cap) {
        double d = nxt - now();
        if (d > 0) usleep((useconds_t)(d * 1e6));
        double w = now();
        err[n++] = w - nxt;
        double e = now() + burst;
        while (now() < e) {}
        nxt += period;
        while (nxt <= now()) { nxt += period; missed++; }
    }
    long s1 = read_slices();
    qsort(err, n, sizeof(double), cmpd);
    printf("n=%d missed=%d p50=%.3fms p90=%.3fms p99=%.3fms p999=%.3fms slices=%ld\n",
           n, missed, err[n / 2] * 1000, err[(int)(n * 0.90)] * 1000,
           err[(int)(n * 0.99)] * 1000, err[(int)(n * 0.999)] * 1000, s1 - s0);
    return 0;
}