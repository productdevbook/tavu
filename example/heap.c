// Two-phase image-like workload. Keep small per-tile summaries across phases.
// Touch every allocated page so peak RSS reflects physical memory usage.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifdef EXTERNAL_PIXEL
unsigned pixel_difference(unsigned char current, unsigned char previous);
#endif

static void *allocate(size_t bytes) {
  void *p = malloc(bytes);
  if (!p) {
    perror("malloc");
    exit(2);
  }
  return p;
}

static uint32_t fill(unsigned char *p, size_t bytes, uint32_t seed) {
  for (size_t j = 0; j < bytes; ++j) {
    seed = seed * 1664525u + 1013904223u;
    p[j] = seed >> 24;
  }
  return seed;
}

int main(int argc, char **argv) {
  unsigned n = argc > 1 ? strtoul(argv[1], NULL, 10) : 192;
  if (n < 2 || n > 1024) return 1;
  const size_t size = 192u * 1024;
  unsigned char **tiles = allocate(n * sizeof(*tiles));
  unsigned char **summaries = allocate(n * sizeof(*summaries));
  unsigned char *preview = allocate(1024 * 1024);
  uint32_t seed = fill(preview, 1024 * 1024, 17);
  seed ^= preview[seed % (1024 * 1024)];
  free(preview);
  for (unsigned i = 0; i < n; ++i) {
    tiles[i] = allocate(size);
    seed = fill(tiles[i], size, seed);
    summaries[i] = allocate(4096);
    for (unsigned j = 0; j < 4096; ++j) summaries[i][j] = tiles[i][48 * j];
  }
  for (unsigned i = 0; i < n; ++i) free(tiles[i]);
  free(tiles);
  unsigned char *image = allocate(size * n);
  seed = fill(image, size * n, seed);
  for (unsigned i = 0; i < n; ++i) {
    for (size_t j = 0; j < size; ++j)
#ifdef EXTERNAL_PIXEL
      seed += pixel_difference(image[i * size + j], summaries[i][j % 4096]);
#else
      seed += (image[i * size + j] ^ summaries[i][j % 4096]);
#endif
    free(summaries[i]);
  }
  printf("%u\n", seed);
  free(image);
  free(summaries);
  return 0;
}
