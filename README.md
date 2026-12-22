# Cube

Custom firmware for the GeekMagic HelloCubic-Lite, a small desk clock with an ESP8266 and a 240×240 screen behind a glass prism. It replaces the stock clock with a display you control from a web page or a script.

![Previews of the clock, campfire, Spotify and Blackbox screens](docs/screens.png)

| Station | What it shows | Needs a Mac script |
| --- | --- | --- |
| Clock | Time and local weather from [Open-Meteo](https://open-meteo.com), which needs no API key | No |
| Campfire | An animated ASCII fire | No |
| Text | Your message, in any size and color | No |
| Picture | Any image your browser can open | No |
| Spotify | Album art, track, artist and playhead | `player.py` |
| Blackbox | Recording state and timer for [Blackbox](https://github.com/tenequm/blackbox) | `blackbox.py` |

The cube serves its own control page:

![The control page, styled as a tabletop radio](docs/control-page.png)

## Before you flash

- **Check the model.** This is only for the HelloCubic-Lite. Other GeekMagic models use different hardware.
- **There is no easy undo.** The USB port only supplies power. If the firmware fails to start, you need to open the case and connect a 3.3 V USB-serial adapter.
- **You can't back up the stock firmware over Wi-Fi.** GeekMagic publishes [some versions](https://github.com/GeekMagicClock/HelloCubic-Lite). Compress one with `gzip -9` before uploading it to go back. Restoring this way is untested.
- **There is no password.** Anyone on your network can control the cube or replace its firmware, as with the stock firmware.

## Install

You need [PlatformIO](https://platformio.org/install/cli).

1. Get the code and set your location and time zone:

   ```bash
   git clone https://github.com/mcarlssen/cube.git ~/github/oled-display
   cd ~/github/oled-display
   cp src/location.example.h src/location.h
   ```

   Edit `src/location.h`. The control page's launch commands assume this folder; if you use another one, change the path in `page.html`.

   Temperatures are in Fahrenheit, the clock is 12-hour, and it dims from 5 PM to 7 AM. To change these, edit `src/main.cpp` and `src/clock.h`.

2. Build and compress the firmware. The stock updater may reject an uncompressed file as too large.

   ```bash
   pio run
   gzip -9 -k -f .pio/build/cube/firmware.bin
   ```

3. Open `http://<cube-ip>/update`, choose `.pio/build/cube/firmware.bin.gz`, and keep the cube powered until it restarts.

4. If the cube shows Wi-Fi setup, join `CubeSetup` with the password `cubesetup`, open `http://192.168.4.1`, and enter your network details. Only 2.4 GHz networks work.

Later updates use the same steps 2 and 3.

## Spotify and Blackbox

These scripts need macOS and [uv](https://docs.astral.sh/uv/), which installs their dependencies on first run. Leave them open in Terminal:

```bash
./player.py <cube-ip>
./blackbox.py <cube-ip>
```

A script takes the screen when it starts. After that the dial decides, so you can run both and switch between them.

- `player.py` reads the Spotify desktop app, so it needs no API key. macOS asks for permission the first time. When Spotify is stopped or closed, the cube shows a "Stopped" screen.
- `blackbox.py` follows Blackbox's log file, because the app has no status API. It was written for version 0.9.7, and a later version could change the log format.

## Control it from scripts

```bash
curl http://<cube-ip>/mode -d name=clock        # or campfire, spotify, blackbox
curl http://<cube-ip>/text --data-urlencode 'text=Hello' -d size=2 -d color=ffffff -d bg=000000
curl http://<cube-ip>/brightness -d level=128   # 0 to 255
curl http://<cube-ip>/flip -d horizontal=0 -d vertical=1
curl http://<cube-ip>/state
```

Images are raw rows of 240 big-endian RGB565 pixels. Add `?y=` to replace only the rows from there down.

```bash
ffmpeg -i in.png -vf scale=240:240 -frames:v 1 -pix_fmt rgb565be -f rawvideo out.raw
curl http://<cube-ip>/image -F image=@out.raw
```

A full image takes about a second to send, so video isn't practical.

To add a station of your own, write a function that returns a 240×240 Pillow image and pass it to `cube.start`, as `blackbox.py` does. Then add its name to `src/main.cpp` and `page.html`.

## Development

| File | Purpose |
| --- | --- |
| `src/main.cpp` | Firmware: Wi-Fi, web server and stations |
| `src/clock.h`, `src/fire.h` | Clock and campfire drawing |
| `page.html` | Control page; the build compresses it into the firmware |
| `make_assets.py` | Redraws the clock's digits and icons into `src/assets.h` (macOS only) |
| `make_stopped.py` | Redraws `stopped.png`, the turntable shown when Spotify is stopped (macOS only) |
| `cube.py` | Shared by the Mac scripts to send frames |

Run the script tests with:

```bash
uv run test_player.py
uv run test_blackbox.py
```

The display settings were worked out with help from [magicube](https://github.com/Yakuzet/magicube), [GeekMagic-Open-Firmware](https://github.com/Times-Z/GeekMagic-Open-Firmware) and [GeekMagic-CubicOS](https://github.com/turbovanya/GeekMagic-CubicOS).
