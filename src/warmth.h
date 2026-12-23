#pragma once
#include <math.h>
#include <stdint.h>

// Warms the screen as the sun goes down, like f.lux.
constexpr float DAY_ELEVATION = 6, NIGHT_ELEVATION = -6;  // degrees above the horizon
constexpr int NIGHT_GREEN = 193, NIGHT_BLUE = 141;        // out of 256, about 3500 K; daylight is an unchanged 6500 K
constexpr int WARMTH_STEPS = 20;

// Degrees above the horizon, within about half a degree.
inline float sunElevation(int64_t utc, float latitude, float longitude) {
  constexpr float RADIANS = M_PI / 180;
  const float yearDay = fmod(utc / 86400.0, 365.2422);
  const float b = 2 * M_PI * (yearDay - 80) / 365.2422;
  const float declination = asinf(sinf(23.44f * RADIANS) * sinf(b));
  const float solarMinutes = utc % 86400 / 60.0f + 4 * longitude + 9.87f * sinf(2 * b) - 7.53f * cosf(b) - 1.5f * sinf(b);
  const float hourAngle = (solarMinutes / 4 - 180) * RADIANS;
  return asinf(sinf(latitude * RADIANS) * sinf(declination) +
               cosf(latitude * RADIANS) * cosf(declination) * cosf(hourAngle)) / RADIANS;
}

// 0 in daylight to WARMTH_STEPS at night, easing in and out around sunrise and sunset.
inline int warmthAt(float elevation) {
  const float t = fminf(fmaxf((DAY_ELEVATION - elevation) / (DAY_ELEVATION - NIGHT_ELEVATION), 0), 1);
  return lroundf(t * t * (3 - 2 * t) * WARMTH_STEPS);
}

inline uint16_t warmColor(uint16_t color, int warmth) {
  const int green = 256 - (256 - NIGHT_GREEN) * warmth / WARMTH_STEPS;
  const int blue = 256 - (256 - NIGHT_BLUE) * warmth / WARMTH_STEPS;
  return (color & 0xF800) | ((color >> 5 & 63) * green >> 8) << 5 | ((color & 31) * blue >> 8);
}
