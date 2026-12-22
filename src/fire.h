#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

// ASCII campfire on a grid of 6x8 pixel characters filling the 240x240 screen.
struct Fire {
  static constexpr int COLUMNS = 40, ROWS = 30, FLAME_ROWS = 27;

  struct Cell {
    char glyph;
    uint16_t color;
  };

  uint8_t heat[FLAME_ROWS][COLUMNS] = {};

  void step() {
    for (int x = 0; x < COLUMNS; x++) {
      const int distance = abs(2 * x - (COLUMNS - 1)) / 2;
      heat[FLAME_ROWS - 1][x] = distance < 9 ? 255 - distance * 9 - rand() % 40 : 0;
    }
    for (int y = 0; y < FLAME_ROWS - 1; y++) {
      const int drift = rand() % 3 - 1;
      for (int x = 0; x < COLUMNS; x++) {
        const int source = x + drift + rand() % 3 - 1;
        const int below = source < 0 || source >= COLUMNS ? 0 : heat[y + 1][source];
        const int distance = abs(2 * x - (COLUMNS - 1)) / 2;
        const int next = below - rand() % (12 + distance * 2);
        heat[y][x] = next > 0 ? next : 0;
      }
    }
  }

  Cell cell(int x, int y) const {
    static const char *const LOGS[] = {
        "       (--)[-=][==-](~=)<--->(=)        ",
        "     [==-=](-)<~~-=>(--)(=)(--=)        ",
        "    [-]<-~==>(==-=)(-)[==-][=](=~~-)    ",
    };
    if (y >= FLAME_ROWS) return {LOGS[y - FLAME_ROWS][x], 0xA3EB};
    const uint8_t value = heat[y][x];
    if (value > 205) return {'#', 0xFF9A};
    if (value > 145) return {'%', 0xFD40};
    if (value > 95) return {'*', 0xDC60};
    if (value > 50) return {'+', 0xD945};
    if (value > 18) return {':', 0x8C71};
    return {' ', 0};
  }
};
