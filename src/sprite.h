#pragma once
#include <pgmspace.h>
#include <stdint.h>

struct Mask {
  int width, height;
  const uint8_t *alpha;
};

struct Picture {
  int width, height;
  const uint16_t *pixels;  // big-endian RGB565
};
