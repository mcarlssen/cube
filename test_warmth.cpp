// c++ -std=c++17 test_warmth.cpp -o /tmp/test_warmth && /tmp/test_warmth
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include "src/warmth.h"

int main() {
  // Sunrise and sunset are when the sun's centre is 0.83 degrees below the horizon.
  assert(fabsf(sunElevation(1798013077, 51.5, -0.13) + 0.83f) < 0.6f);  // London, December 2026
  assert(fabsf(sunElevation(1798041281, 51.5, -0.13) + 0.83f) < 0.6f);
  assert(fabsf(sunElevation(1782043200, 23.44, 0) - 90) < 1);           // June solstice noon
  assert(warmthAt(30) == 0 && warmthAt(0) == WARMTH_STEPS / 2 && warmthAt(-30) == WARMTH_STEPS);
  for (float e = -10; e < 10; e += 0.1f) assert(warmthAt(e) >= warmthAt(e + 0.1f));
  assert(warmColor(0xFFFF, 0) == 0xFFFF && warmColor(0x1234, 0) == 0x1234 && warmColor(0, WARMTH_STEPS) == 0);
  assert(warmColor(0xFFFF, WARMTH_STEPS) == (31 << 11 | 47 << 5 | 17));
  puts("ok");
}
