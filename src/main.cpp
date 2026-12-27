// Network-controlled display for the GeekMagic HelloCubic-Lite (ESP8266 + 240x240 ST7789).
//
//   curl http://<ip>/text --data-urlencode 'text=Hello' -d size=2 -d color=ffffff -d bg=000000
//   curl http://<ip>/brightness -d level=0..255
//   ffmpeg -i in.png -vf scale=240:240 -frames:v 1 -pix_fmt rgb565be -f rawvideo out.raw
//   curl http://<ip>/image -F image=@out.raw
//   curl 'http://<ip>/image?y=200' -F image=@rows.raw   (only the rows sent are redrawn)
//   curl http://<ip>/mode -d name=clock   (or campfire, spotify, blackbox, claude, auri)
//   curl http://<ip>/state
//   curl http://<ip>/flip -d horizontal=0 -d vertical=1   (remembered across restarts)
//   curl http://<ip>/warm -d on=0   (stop warming the colors at night; remembered across restarts)
//   curl http://<ip>/location -d latitude=51.51 -d longitude=-0.13   (remembered across restarts)
//
// Update: gzip -9 the build's firmware.bin and upload the .gz at /update.
#include <Arduino.h>
#include <EEPROM.h>
#include <ESP8266HTTPClient.h>
#include <ESP8266HTTPUpdateServer.h>
#include <ESP8266WebServer.h>
#include <ESP8266WiFi.h>
#include <TFT_eSPI.h>
#include <WiFiManager.h>

#include "clock.h"
#include "fire.h"
#include "page.h"
#include "warmth.h"

constexpr int SIZE = 240;
constexpr uint8_t BACKLIGHT_PIN = 5;
constexpr uint8_t FLIP_HORIZONTAL = 1, FLIP_VERTICAL = 2, NEVER_WARM = 4, SETTINGS_SAVED = 0xA0;
constexpr uint32_t PLACE_SAVED = 0x43554245;
constexpr int PLACE_ADDRESS = 4;
constexpr uint32_t WEATHER_INTERVAL_MS = 15 * 60 * 1000;
constexpr uint32_t WEATHER_RETRY_MS = 60 * 1000;
constexpr int NIGHT_START_HOUR = 17, NIGHT_END_HOUR = 7;
constexpr int NIGHT_BRIGHTNESS = 25;
constexpr char SETUP_SSID[] = "CubeSetup";
constexpr char SETUP_PASSWORD[] = "cubesetup";

int warmth = 0;

// Images arrive with their bytes swapped, and are warmed in place.
struct Screen : TFT_eSPI {
  void pushImage(int x, int y, int width, int height, uint16_t *pixels) {
    if (warmth) {
      for (int i = 0; i < width * height; i++) {
        pixels[i] = __builtin_bswap16(warmColor(__builtin_bswap16(pixels[i]), warmth));
      }
    }
    TFT_eSPI::pushImage(x, y, width, height, pixels);
  }
};

Screen tft;
ESP8266WebServer server(80);
ESP8266HTTPUpdateServer updater;

alignas(4) uint8_t row[SIZE * 2];
size_t imageBytes;
int imageTop;

Fire fire;
Fire::Cell drawn[Fire::ROWS][Fire::COLUMNS];

enum Mode { CLOCK, CAMPFIRE, TEXT, PICTURE, SPOTIFY, BLACKBOX, CLAUDE, AURI, MODE_COUNT };
const char *const MODE_NAMES[] = {"clock", "campfire", "text", "picture", "spotify", "blackbox", "claude", "auri"};
constexpr uint32_t STATION_TIMEOUT_MS = 15000;

Mode mode = CLOCK;
Mode home = MODE_COUNT;  // what an alert interrupted, or MODE_COUNT when no alert has the screen
uint32_t epoch;  // changes whenever a station script must redraw the whole screen
uint32_t checkedInAt[MODE_COUNT];
bool noticeShown = false;
bool updating = false;
bool imageAccepted;

struct Place {
  uint32_t saved;
  float latitude, longitude;
  int32_t utcOffset;  // seconds, refreshed with the weather so daylight saving follows along
};

Place place;
bool weatherDue = true;
Weather weather;
int brightness = 255;
int shownMinute;
uint8_t settings = 0;

void setBacklight(int level) { analogWrite(BACKLIGHT_PIN, 255 - level); }

void enterMode(Mode next) {
  mode = next;
  home = MODE_COUNT;
  epoch++;
  noticeShown = false;
  setBacklight(brightness);
}

Mode modeNamed(const String &name) {
  int index = 0;
  while (index < MODE_COUNT && name != MODE_NAMES[index]) index++;
  return static_cast<Mode>(index);
}

bool isStation(Mode value) { return value == SPOTIFY || value == BLACKBOX || value == CLAUDE || value == AURI; }

bool isRunning(Mode station) {
  return checkedInAt[station] && millis() - checkedInAt[station] < STATION_TIMEOUT_MS;
}

uint16_t parseColor(const String &value, uint16_t fallback) {
  const char *hex = value.c_str();
  if (*hex == '#') hex++;
  char *end;
  const uint32_t rgb = strtoul(hex, &end, 16);
  if (end - hex != 6 || *end) return fallback;
  return tft.color565(rgb >> 16, rgb >> 8, rgb);
}

// Returns how many characters from start fit on one line, preferring to break at a space.
size_t lineLength(const String &text, size_t start) {
  size_t lastSpace = 0;
  for (size_t length = 0; start + length < text.length(); length++) {
    const char c = text[start + length];
    if (c == '\n') return length;
    if (c == ' ') lastSpace = length;
    if (tft.textWidth(text.substring(start, start + length + 1)) > SIZE) {
      return lastSpace ? lastSpace : max<size_t>(length, 1);
    }
  }
  return text.length() - start;
}

void showText(String text, int size, uint16_t color, uint16_t background) {
  text.replace("\r", "");
  color = warmColor(color, warmth);
  background = warmColor(background, warmth);
  tft.setTextSize(constrain(size, 1, 6));
  tft.setTextColor(color, background);
  const int lineHeight = tft.fontHeight();

  for (int pass = 0, lines = 0; pass < 2; pass++) {
    int y = max(0, (SIZE - lines * lineHeight) / 2);
    if (pass) tft.fillScreen(background);
    for (size_t start = 0; start < text.length() && lines * lineHeight < 10000;) {
      const size_t length = lineLength(text, start);
      if (pass) {
        if (y >= SIZE) break;
        tft.drawString(text.substring(start, start + length), SIZE / 2, y);
        y += lineHeight;
      } else {
        lines++;
      }
      start += length;
      if (start < text.length() && (text[start] == ' ' || text[start] == '\n')) start++;
    }
  }
}

void handleText() {
  const String text = server.arg("text");
  if (text.length() > 500) return server.send(413, "text/plain", "text is limited to 500 bytes\n");
  enterMode(TEXT);
  showText(text, server.hasArg("size") ? server.arg("size").toInt() : 2,
           parseColor(server.arg("color"), TFT_WHITE), parseColor(server.arg("bg"), TFT_BLACK));
  server.send(200, "text/plain", "ok\n");
}

void receiveImage() {
  HTTPUpload &upload = server.upload();
  if (upload.status == UPLOAD_FILE_START) {
    const String station = server.arg("station");
    imageAccepted = station.isEmpty() || station == MODE_NAMES[mode];
    if (station.isEmpty()) enterMode(PICTURE);
    imageBytes = 0;
    imageTop = constrain(server.arg("y").toInt(), 0, SIZE - 1);
  }
  if (upload.status != UPLOAD_FILE_WRITE || !imageAccepted) return;
  for (size_t i = 0; i < upload.currentSize; i++, imageBytes++) {
    const int y = imageTop + imageBytes / sizeof(row);
    if (y >= SIZE) continue;
    row[imageBytes % sizeof(row)] = upload.buf[i];
    if (imageBytes % sizeof(row) == sizeof(row) - 1) {
      tft.pushImage(0, y, SIZE, 1, reinterpret_cast<uint16_t *>(row));
    }
  }
}

void handleImage() {
  if (!imageAccepted) return server.send(200, "text/plain", "another station is selected\n");
  const bool complete = imageBytes > 0 && imageBytes % sizeof(row) == 0 && imageTop * sizeof(row) + imageBytes <= SIZE * sizeof(row);
  imageBytes = 0;
  if (complete) return server.send(200, "text/plain", "ok\n");
  server.send(400, "text/plain", "expected whole 240-pixel rows of big-endian RGB565 that fit on screen\n");
}

void handleBrightness() {
  if (!server.hasArg("level")) return server.send(400, "text/plain", "level is required\n");
  brightness = constrain(server.arg("level").toInt(), 0, 255);
  setBacklight(brightness);
  server.send(200, "text/plain", "ok\n");
}

void applyFlip() {
  // Rotation 2 selects the panel memory offset that a vertical flip needs.
  tft.setRotation(settings & FLIP_VERTICAL ? 2 : 0);
  tft.writecommand(TFT_MADCTL);
  tft.writedata(TFT_MAD_COLOR_ORDER | (settings & FLIP_HORIZONTAL ? TFT_MAD_MX : 0) |
                (settings & FLIP_VERTICAL ? TFT_MAD_MY : 0));
}

void startFire() {
  enterMode(CAMPFIRE);
  tft.fillScreen(TFT_BLACK);
  memset(drawn, 0, sizeof(drawn));
}

void drawFire() {
  fire.step();
  for (int y = 0; y < Fire::ROWS; y++) {
    for (int x = 0; x < Fire::COLUMNS; x++) {
      const Fire::Cell cell = fire.cell(x, y);
      if (cell.glyph == drawn[y][x].glyph && cell.color == drawn[y][x].color) continue;
      if (cell.glyph == ' ') tft.fillRect(x * 6, y * 8, 6, 8, TFT_BLACK);
      else tft.drawChar(x * 6, y * 8, cell.glyph, warmColor(cell.color, warmth), TFT_BLACK, 1);
      drawn[y][x] = cell;
    }
  }
}

void startClock() {
  enterMode(CLOCK);
  tft.fillScreen(TFT_BLACK);
  shownMinute = -1;
}

void savePlace() {
  EEPROM.put(PLACE_ADDRESS, place);
  EEPROM.commit();
}

bool parseDegrees(const String &value, float limit, float &degrees) {
  char *end;
  degrees = strtof(value.c_str(), &end);
  return value.length() && !*end && fabsf(degrees) <= limit;
}

void handleLocation() {
  Place next = {PLACE_SAVED, 0, 0, 0};
  if (!parseDegrees(server.arg("latitude"), 90, next.latitude) ||
      !parseDegrees(server.arg("longitude"), 180, next.longitude)) {
    return server.send(400, "text/plain", "latitude and longitude must be decimal degrees\n");
  }
  place = next;
  savePlace();
  weather.known = false;
  weatherDue = true;
  if (mode == CLOCK) startClock();
  server.send(200, "text/plain", "ok\n");
}

void startStation(Mode station) {
  enterMode(station);
  tft.fillScreen(TFT_BLACK);
}

void showStationNotice() {
  noticeShown = true;
  showText(mode == SPOTIFY    ? "Spotify\nnot running\n\nRun player.py\non your Mac"
           : mode == BLACKBOX ? "Blackbox\nnot running\n\nRun blackbox.py\non your Mac"
           : mode == CLAUDE   ? "Claude\nnot running\n\nRun claude.py\non your Mac"
                              : "Auri\nnot running\n\nRun auri.py\non your Mac",
           1, TFT_WHITE, TFT_BLACK);
}

void restartMode() {
  if (mode == CAMPFIRE) startFire();
  else if (isStation(mode)) startStation(mode);
  else startClock();
}

void handleMode() {
  const Mode next = modeNamed(server.arg("name"));
  if (next != CLOCK && next != CAMPFIRE && !isStation(next)) {
    return server.send(400, "text/plain", "name must be clock, campfire, spotify, blackbox, claude or auri\n");
  }
  mode = next;
  restartMode();
  home = modeNamed(server.arg("home"));
  server.send(200, "text/plain", "ok\n");
}

void handleCheckin() {
  const Mode station = modeNamed(server.arg("station"));
  if (!isStation(station)) return server.send(400, "text/plain", "unknown station\n");
  checkedInAt[station] = max<uint32_t>(millis(), 1);
  if (mode == station && noticeShown) startStation(station);
  server.send(200, "application/json",
              String("{\"selected\":") + (mode == station ? "true" : "false") + ",\"epoch\":" + epoch + "}\n");
}

void handleState() {
  String json = String("{\"mode\":\"") + MODE_NAMES[mode] + "\",\"version\":" + FIRMWARE_VERSION + ",\"level\":" + brightness;
  json += String(",\"located\":") + (place.saved == PLACE_SAVED ? "true" : "false");
  json += String(",\"horizontal\":") + (settings & FLIP_HORIZONTAL ? "true" : "false");
  json += String(",\"vertical\":") + (settings & FLIP_VERTICAL ? "true" : "false");
  json += String(",\"warm\":") + (settings & NEVER_WARM ? "false" : "true") + ",\"warmth\":" + warmth * 100 / WARMTH_STEPS;
  json += String(",\"spotify\":") + (isRunning(SPOTIFY) ? "true" : "false");
  json += String(",\"blackbox\":") + (isRunning(BLACKBOX) ? "true" : "false");
  json += String(",\"claude\":") + (isRunning(CLAUDE) ? "true" : "false");
  json += String(",\"auri\":") + (isRunning(AURI) ? "true" : "false");
  if (home != MODE_COUNT) json += String(",\"home\":\"") + MODE_NAMES[home] + "\"";
  if (weather.known) json += String(",\"temperature\":") + weather.temperature + ",\"code\":" + weather.code;
  server.send(200, "application/json", json + "}\n");
}

void saveSettings() {
  EEPROM.write(0, SETTINGS_SAVED | settings);
  EEPROM.commit();
}

// Text and pictures aren't kept, so they change the next time they are sent.
void updateWarmth() {
  const time_t now = time(nullptr);
  const bool tracking = !(settings & NEVER_WARM) && place.saved == PLACE_SAVED && now >= 1600000000;
  const int next = tracking ? warmthAt(sunElevation(now, place.latitude, place.longitude)) : 0;
  if (next == warmth) return;
  warmth = next;
  shownMinute = -1;
  memset(drawn, 0, sizeof(drawn));
  epoch++;
  noticeShown = false;
}

void handleWarm() {
  if (!server.hasArg("on")) return server.send(400, "text/plain", "on is required\n");
  settings = (settings & ~NEVER_WARM) | (server.arg("on") == "1" ? 0 : NEVER_WARM);
  saveSettings();
  updateWarmth();
  server.send(200, "text/plain", "ok\n");
}

void handleFlip() {
  settings = (settings & NEVER_WARM) | (server.arg("horizontal") == "1" ? FLIP_HORIZONTAL : 0) |
             (server.arg("vertical") == "1" ? FLIP_VERTICAL : 0);
  saveSettings();
  applyFlip();
  restartMode();
  server.send(200, "text/plain", "ok\n");
}

bool readNumber(const String &json, const char *key, float &value, const char *section = "\"current\":{") {
  const int from = json.indexOf(section);
  const int start = from < 0 ? -1 : json.indexOf(key, from);
  if (start < 0) return false;
  value = json.substring(start + strlen(key)).toFloat();
  return true;
}

bool fetchWeather() {
  WiFiClient client;
  HTTPClient http;
  http.setTimeout(5000);
  if (!http.begin(client, String("http://api.open-meteo.com/v1/forecast?latitude=") + String(place.latitude, 4) +
                              "&longitude=" + String(place.longitude, 4) +
                              "&current=temperature_2m,weather_code,is_day&temperature_unit=fahrenheit&timezone=auto")) return false;
  const bool succeeded = http.GET() == HTTP_CODE_OK;
  const String json = succeeded ? http.getString() : String();
  http.end();
  float temperature, code, day, utcOffset;
  if (!readNumber(json, "\"temperature_2m\":", temperature) || !readNumber(json, "\"weather_code\":", code) ||
      !readNumber(json, "\"is_day\":", day) ||
      !readNumber(json, "\"utc_offset_seconds\":", utcOffset, "{")) {
    return false;
  }
  weather = {true, static_cast<int>(lround(temperature)), static_cast<int>(code), day != 0};
  if (place.utcOffset != static_cast<int32_t>(utcOffset)) {
    place.utcOffset = utcOffset;
    savePlace();
    shownMinute = -1;
  }
  return true;
}

void updateClock() {
  static uint32_t checkedAt, wait;
  if (place.saved != PLACE_SAVED) {
    if (!noticeShown) {
      showText("Set your town at\n" + WiFi.localIP().toString(), 1, TFT_WHITE, TFT_BLACK);
      noticeShown = true;
    }
    return;
  }
  if (weatherDue || millis() - checkedAt >= wait) {
    weatherDue = false;
    wait = fetchWeather() ? WEATHER_INTERVAL_MS : WEATHER_RETRY_MS;
    checkedAt = millis();
    drawWeather(tft, weather);
  }

  const time_t now = time(nullptr);
  if (now < 1600000000) return;
  const time_t shifted = now + place.utcOffset;
  const tm *local = gmtime(&shifted);
  if (local->tm_min == shownMinute) return;
  if (shownMinute < 0) drawWeather(tft, weather);
  shownMinute = local->tm_min;
  drawTime(tft, local->tm_hour, local->tm_min);
  const bool night = local->tm_hour >= NIGHT_START_HOUR || local->tm_hour < NIGHT_END_HOUR;
  setBacklight(night ? min(brightness, NIGHT_BRIGHTNESS) : brightness);
}

// Drawn before the upload because the bootloader, which installs it, can't use the screen.
void showUpdating() {
  updating = true;
  setBacklight(255);
  showText("Updating firmware\n\nDO NOT UNPLUG\n\nScreen goes dark\nbefore it restarts", 1, TFT_WHITE, TFT_BLACK);
}

void setup() {
  srand(ESP.random());
  epoch = ESP.random() & 0xFFFFFF;
  analogWriteRange(255);
  pinMode(BACKLIGHT_PIN, OUTPUT);
  tft.init();
  EEPROM.begin(PLACE_ADDRESS + sizeof(place));
  EEPROM.get(PLACE_ADDRESS, place);
  if ((EEPROM.read(0) & 0xF8) == SETTINGS_SAVED) settings = EEPROM.read(0) & 7;
  applyFlip();
  tft.setTextFont(4);
  tft.setTextDatum(TC_DATUM);
  showText("Connecting...", 1, TFT_WHITE, TFT_BLACK);

  WiFi.mode(WIFI_STA);
  WiFiManager wifi;
  wifi.setConnectTimeout(30);
  wifi.setConfigPortalTimeout(180);
  wifi.setAPCallback([](WiFiManager *) {
    showText(String("Join Wi-Fi\n") + SETUP_SSID + "\npassword\n" + SETUP_PASSWORD + "\nthen open\n192.168.4.1",
             1, TFT_WHITE, TFT_BLACK);
  });
  if (!wifi.autoConnect(SETUP_SSID, SETUP_PASSWORD)) ESP.restart();
  WiFi.setAutoReconnect(true);
  configTime(0, 0, "pool.ntp.org");

  server.on("/", HTTP_GET, [] {
    server.sendHeader("Content-Encoding", "gzip");
    server.sendHeader("Cache-Control", "no-cache");
    server.send_P(200, "text/html", reinterpret_cast<const char *>(PAGE), sizeof(PAGE));
  });
  server.on("/text", handleText);
  server.on("/flip", HTTP_POST, handleFlip);
  server.on("/warm", HTTP_POST, handleWarm);
  server.on("/location", HTTP_POST, handleLocation);
  server.on("/mode", HTTP_POST, handleMode);
  server.on("/checkin", HTTP_POST, handleCheckin);
  server.on("/state", HTTP_GET, handleState);
  server.on("/brightness", handleBrightness);
  server.on("/image", HTTP_POST, handleImage, receiveImage);
  updater.setup(&server);
  Update.onStart(showUpdating);
  server.begin();
  showText("Ready\n" + WiFi.localIP().toString(), 1, TFT_WHITE, TFT_BLACK);
  delay(5000);
  startClock();
}

void loop() {
  static uint32_t lastFrame, warmthCheckedAt;
  server.handleClient();
  if (updating && !Update.isRunning()) {  // a successful update restarts instead
    updating = false;
    restartMode();
  }
  if (millis() - warmthCheckedAt >= 5000) {
    warmthCheckedAt = millis();
    updateWarmth();
  }
  if (mode == CLOCK) updateClock();
  if (isStation(mode) && !noticeShown && !isRunning(mode)) showStationNotice();
  if (mode == CAMPFIRE && millis() - lastFrame >= 70) {
    lastFrame = millis();
    drawFire();
  }
}
