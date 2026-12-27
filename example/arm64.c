#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
__attribute__((noinline)) uint32_t evaluate(uint32_t x) {
  switch (x & 3) {
    case 0: return x + 7;
    case 1: return 5 * x;
    case 2: return (x << 1) ^ (x >> 1);
    default: return x / 7;
  }
}
int main(int argc, char **argv) {
  uint32_t x = argc > 1 ? strtoul(argv[1], 0, 10) : 0;
  for (int i = 0; i < 40000; ++i) x += evaluate(x + i);
  printf("%u\n", x);
  return 0;
}
