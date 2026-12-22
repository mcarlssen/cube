#pragma once
#include "assets.h"

// The stock "Simple Weather Clock" theme. Display needs only pushImage and fillRect.
struct Weather {
  bool known;
  int temperature;
  int code;  // WMO weather code
  bool day;
};

template <class Display>
void drawMask(Display &display, int left, int top, const Mask &mask, uint8_t r, uint8_t g, uint8_t b) {
  static uint16_t line[240];
  for (int y = 0; y < mask.height; y++) {
    for (int x = 0; x < mask.width; x++) {
      const int alpha = pgm_read_byte(&mask.alpha[y * mask.width + x]);
      const uint16_t color = (r * alpha / 255 >> 3) << 11 | (g * alpha / 255 >> 2) << 5 | b * alpha / 255 >> 3;
      line[x] = color << 8 | color >> 8;
    }
    display.pushImage(left, top + y, mask.width, 1, line);
  }
}

template <class Display>
void drawPicture(Display &display, int left, int top, const Picture &picture) {
  static uint16_t line[240];
  for (int y = 0; y < picture.height; y++) {
    memcpy_P(line, picture.pixels + y * picture.width, picture.width * sizeof(uint16_t));
    display.pushImage(left, top + y, picture.width, 1, line);
  }
}

inline const Picture &iconFor(const Weather &weather) {
  const int code = weather.code;
  if (code >= 95) return ICON_STORM;
  if ((code >= 71 && code <= 77) || code == 85 || code == 86) return ICON_SNOW;
  if (code >= 51) return ICON_RAIN;
  if (code >= 45) return ICON_MIST;
  if (code == 3) return ICON_CLOUDS;
  if (code == 2) return weather.day ? ICON_PARTLY : ICON_PARTLY_NIGHT;
  return weather.day ? ICON_CLEAR : ICON_CLEAR_NIGHT;
}

inline const Mask &wordFor(int code) {
  if (code >= 95) return WORD_THUNDERSTORM;
  if ((code >= 71 && code <= 77) || code == 85 || code == 86) return WORD_SNOW;
  if (code >= 61) return WORD_RAIN;
  if (code >= 51) return WORD_DRIZZLE;
  if (code >= 45) return WORD_MIST;
  if (code >= 2) return WORD_CLOUDS;
  return WORD_CLEAR;
}

template <class Display>
void drawWeather(Display &display, const Weather &weather) {
  if (!weather.known) return;
  drawPicture(display, 26, 20, iconFor(weather));

  const Mask *glyphs[5];
  int count = 0, width = 0;
  const int size = weather.temperature < 0 ? -weather.temperature : weather.temperature;
  if (weather.temperature < 0) glyphs[count++] = &THIN_MINUS;
  if (size >= 100) glyphs[count++] = THIN_DIGITS[size / 100 % 10];
  if (size >= 10) glyphs[count++] = THIN_DIGITS[size / 10 % 10];
  glyphs[count++] = THIN_DIGITS[size % 10];
  glyphs[count++] = &DEGREE;
  for (int i = 0; i < count; i++) width += glyphs[i]->width;

  int x = 170 - width / 2;
  if (x + width > 238) x = 238 - width;
  display.fillRect(118, 32, 122, 46, 0);
  for (int i = 0; i < count; i++) {
    drawMask(display, x, 32, *glyphs[i], 255, 255, 255);
    x += glyphs[i]->width;
  }
  drawMask(display, 102, 100, wordFor(weather.code), 255, 240, 90);
}

template <class Display>
void drawTime(Display &display, int hour24, int minute) {
  const int hour = (hour24 + 11) % 12 + 1;
  if (hour >= 10) drawMask(display, 45, 150, *DIGITS[hour / 10], 245, 70, 95);
  else display.fillRect(45, 150, 29, 57, 0);
  drawMask(display, 82, 150, *DIGITS[hour % 10], 245, 70, 95);
  drawMask(display, 115, 174, COLON, 215, 235, 250);
  drawMask(display, 129, 150, *DIGITS[minute / 10], 245, 190, 40);
  drawMask(display, 166, 150, *DIGITS[minute % 10], 245, 190, 40);
}
