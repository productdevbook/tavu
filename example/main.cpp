#include <cstdio>
#include <cstdlib>
#include <vector>
bool matches(unsigned, unsigned);
int main(int argc, char** argv) {
  unsigned seed = argc > 1 ? std::strtoul(argv[1], nullptr, 10) : 42;
  std::vector<unsigned> values(1 << 20);
  for (auto& v : values) {
    seed = seed * 1664525u + 1013904223u;
    v = seed >> 24;
  }
  unsigned total = 0;
  for (unsigned i = 0; i < 96; ++i)
    for (unsigned value : values)
      total += matches(value, i);
  std::printf("%u\n", total);
}
