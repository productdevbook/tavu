// Synthetic 18-bit color histograms. Each OpenMP worker gets a private
// histogram. The reduction merges the bins without concurrent increments.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

enum { bins = 1 << 18 };

int main(int argc, char **argv) {
    long pixels = argc > 1 ? strtol(argv[1], NULL, 10) : 262144;
    if (pixels < 1 || pixels > 16777216) return 1;
    unsigned *hist = calloc(bins, sizeof(*hist));
    if (!hist) return 2;
    uint64_t digest = 0;
    for (unsigned frame = 0; frame < 20; frame++) {
        #pragma omp parallel for reduction(+:hist[:bins])
        for (long i = 0; i < pixels; i++) {
            uint32_t color = (uint32_t)i * 2654435761u + frame * 1234567u;
            hist[color >> 14]++;
        }
        for (unsigned i = 0; i < bins; i++) {
            digest = digest * 33u + hist[i];
            hist[i] = 0;
        }
    }
    printf("%llu\n", (unsigned long long)digest);
    free(hist);
    return 0;
}
