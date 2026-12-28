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
| Blackbox | Recording state, timer and live sound levels for [Blackbox](https://github.com/tenequm/blackbox) | `blackbox.py` |
| Claude | What your Claude Code sessions are doing, with alerts | `claude.py` |
| Auri | A photo of the bird [Auri](https://github.com/mcarlssen/auri) just heard, its confidence and how often it was heard today | `auri.py` |

The cube serves its own control page:

![The control page, styled as a tabletop radio](docs/control-page.png)

## Before you flash

- **Check the model.** This is only for the HelloCubic-Lite. Other GeekMagic models use different hardware.
- **There is no easy undo.** The USB port only supplies power. If the firmware fails to start, you need to open the case and connect a 3.3 V USB-serial adapter.
- **You can't back up the stock firmware over Wi-Fi.** GeekMagic publishes [some versions](https://github.com/GeekMagicClock/HelloCubic-Lite). Compress one with `gzip -9` before uploading it to go back. Restoring this way is untested.
- **There is no password.** Anyone on your network can control the cube or replace its firmware, as with the stock firmware.

## Install

1. Download the `.bin.gz` file from [`firmware`](firmware). Don't unzip it; the stock updater may reject the larger file.
2. Open `http://<cube-ip>/update`, choose the file, and keep the cube powered until it restarts.
3. If the cube shows Wi-Fi setup, join `CubeSetup` with the password `cubesetup`, open `http://192.168.4.1`, and enter your network details. Only 2.4 GHz networks work.
4. Open `http://<cube-ip>` and choose your town under **Setup**. The time zone and daylight saving follow it.

For the Spotify, Blackbox, Claude and Auri stations, also get the scripts. The control page's launch commands assume this folder:

```bash
git clone https://github.com/mcarlssen/cube.git ~/github/oled-display
```

## Update

The control page checks this repository each time it opens. When there is a newer version, **Setup** shows an Install button: your browser downloads the firmware from GitHub, checks that it isn't damaged, and sends it to the cube. Your town, Wi-Fi and flip settings are kept.

The cube trusts whatever is in `firmware` on `main`, so anyone who can push there can change what it offers to install.

## Spotify, Blackbox, Claude and Auri

These scripts need macOS and [uv](https://docs.astral.sh/uv/), which installs their dependencies on first run. Start them all and leave Terminal open:

```bash
./all.py <cube-ip>
```

Each station takes the screen when it has something to show. When several do, the first in this list wins:

1. Auri, when it hears a bird
2. Blackbox, while it records
3. Spotify, while music plays

Claude doesn't take the screen. When a session needs you or a long task ends, it adds a badge to whatever is showing.

When nothing is happening, the cube goes back to the station you last chose, or to the clock if that was text or a picture. If you choose another station while something is showing, it stays away until its next event. To change the order, edit `all.py`.

You can also run one station on its own, but don't run several that way, because they would compete for the screen:

```bash
./player.py <cube-ip>
./blackbox.py <cube-ip>
./claude.py <cube-ip>
./auri.py <cube-ip>
```

- `player.py` reads the Spotify desktop app, so it needs no API key. macOS asks for permission the first time. When Spotify is closed, or paused for 10 seconds, it gives the screen back. If you chose Spotify yourself, the cube shows a "Stopped" screen.
- `blackbox.py` follows Blackbox's log file, because the app has no status API. It was written for version 0.9.7, and a later version could change the log format. While Blackbox records, green bars show your microphone and blue bars show the Mac's audio. The script measures these itself, so they don't prove that Blackbox is saving sound, and your bars still move when you mute yourself in the call app. The first recording asks for the Screen & System Audio Recording and Microphone permissions for Terminal; restart the script after you allow them. This needs macOS 15 or later. Only loudness is measured, and no audio is kept.
- When a Claude Code session needs your permission or an answer, the badge stays until you respond, for up to 2 hours. When a task longer than 30 seconds finishes or fails, it stays for 10 seconds. Choose Claude on the dial to see all sessions. Text and pictures lose their bottom 24 rows after a badge, because the cube can't redraw them.
- `auri.py` needs firmware version 6. When Auri hears a bird, it takes the screen until 20 seconds after the last detection. If you choose another station, it stays away until the birds have been quiet for 20 seconds. Birds on Auri's ignore list, ones you rejected and ones from audio files don't count. Photos come from Wikipedia, which receives the bird's scientific name; without one, the cube shows text only.

To change how long badges stay, set either of these before you start the script, or add them to `~/.zshrc` to keep them:

```bash
export CUBE_NEEDS_YOU_MINUTES=30   # 120 if not set
export CUBE_DONE_SECONDS=60        # 10 if not set; also for failed tasks
```

### Set up the Claude station

Merge the `hooks` from [`claude-hooks.json`](claude-hooks.json) into `~/.claude/settings.json`. They need `jq`, which recent versions of macOS include. Each hook adds a line to `~/.claude/cube-events.jsonl` with the time, event, session ID and folder. Prompts, replies and commands are not logged.

- Claude Code doesn't report when you approve a request, so "needs you" stays until the approved command finishes.
- These hooks cover sessions on this Mac. Cloud sessions need the setup below.

#### Cloud sessions

A cloud session can't reach your Mac, so it posts to a private topic on [ntfy.sh](https://ntfy.sh), a public relay. It sends a scrambled session ID and "waiting" or "over", and nothing else. The cube shows "cloud session needs you".

1. Make a topic name that nobody can guess. Anyone who has it can read and send these messages, so don't commit it:
   ```bash
   echo "cube-$(openssl rand -hex 12)"
   ```
2. Copy [`cloud-setup.sh`](cloud-setup.sh), replace `TOPIC-GOES-HERE` with your topic, and paste it into the setup script of each cloud environment. An environment with limited network access must also allow `ntfy.sh`. It covers sessions that start after that.
3. On your Mac, run this before `all.py`, or add it to `~/.zshrc`:
   ```bash
   export CUBE_CLOUD_TOPIC=<your topic>
   ```

A session counts as waiting when it asks for permission, shows you a question or a plan, or ends its turn with a question in the last paragraph. It misses requests that aren't questions, such as "Press Save". ntfy.sh limits free use to 250 messages a day per network address, and cloud sessions share addresses with other people, so ntfy.sh refuses some messages. In a small test here, it refused 3 of 14. A refused "waiting" means no badge for that wait.

## Control it from scripts

```bash
curl http://<cube-ip>/mode -d name=clock        # or campfire, spotify, blackbox, claude, auri
curl http://<cube-ip>/text --data-urlencode 'text=Hello' -d size=2 -d color=ffffff -d bg=000000
curl http://<cube-ip>/brightness -d level=128   # 0 to 255
curl http://<cube-ip>/flip -d horizontal=0 -d vertical=1
curl http://<cube-ip>/warm -d on=0             # stop warming the colors at night
curl http://<cube-ip>/location -d latitude=51.51 -d longitude=-0.13
curl http://<cube-ip>/state
```

Images are raw rows of 240 big-endian RGB565 pixels. Add `?y=` to replace only the rows from there down.

```bash
ffmpeg -i in.png -vf scale=240:240 -frames:v 1 -pix_fmt rgb565be -f rawvideo out.raw
curl http://<cube-ip>/image -F image=@out.raw
```

A full image takes about a second to send, so video isn't practical.

To add a station of your own, make a `cube.Station` from two functions, as `claude.py` does. One returns a value while there is something to show, and the other returns a 240×240 Pillow image. To show a badge instead of taking the screen, add a `badge` function. Add the station to `all.py`, and its name to `src/main.cpp` and `page.html`.

## Development

| File | Purpose |
| --- | --- |
| `src/main.cpp` | Firmware: Wi-Fi, web server and stations |
| `src/clock.h`, `src/fire.h` | Clock and campfire drawing |
| `src/warmth.h` | Shifts the colors from 6500K to 3500K around sunset, from the sun's height in your town; `test_warmth.cpp` checks it |
| `page.html` | Control page; the build compresses it into the firmware |
| `make_assets.py` | Redraws the clock's digits and icons into `src/assets.h` (macOS only) |
| `make_stopped.py` | Redraws `stopped.png`, the turntable shown when Spotify is stopped (macOS only) |
| `release.sh` | Builds the next version into `firmware/` |
| `levels.py` | Measures the microphone and Mac audio for the Blackbox station |
| `all.py` | Runs all four stations together, in order of priority |
| `cube.py` | Decides which station has the screen, and sends its frames |

Temperatures are in Fahrenheit, the clock is 12-hour, and it dims from 5 PM to 7 AM. To change these, edit `src/main.cpp` and `src/clock.h`.

You need [PlatformIO](https://platformio.org/install/cli). To release a version, run `./release.sh`, install the new file on a cube at `/update`, and check it works. Then commit and push `firmware`. Every control page offers the version once it is on `main`.

Run the script tests with:

```bash
uv run test_cube.py
uv run test_player.py
uv run test_blackbox.py
uv run test_claude.py
uv run test_auri.py
```

The display settings were worked out with help from [magicube](https://github.com/Yakuzet/magicube), [GeekMagic-Open-Firmware](https://github.com/Times-Z/GeekMagic-Open-Firmware) and [GeekMagic-CubicOS](https://github.com/turbovanya/GeekMagic-CubicOS).
