#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show what the Spotify Mac app is playing on the cube: ./player.py 192.168.43.84"""
import io
import subprocess
import sys

import numpy
import requests
from PIL import Image, ImageDraw, ImageFont

import cube
from cube import SIZE

MARGIN = 14
GREEN = (30, 215, 96)
GREY = (190, 190, 190)

SPOTIFY = """
if application "Spotify" is not running then return ""
set text item delimiters to linefeed
tell application "Spotify"
  if player state is stopped then return ""
  set t to current track
  set fields to {player state as text, round (player position * 1000), duration of t, artwork url of t, ¬
    name of t, artist of t, album of t}
end tell
return fields as text
"""


def now_playing():
    result = subprocess.run(["osascript", "-e", SPOTIFY], capture_output=True, text=True, timeout=60)
    if "-1743" in result.stderr:
        sys.exit("macOS blocked access to Spotify.\n"
                 "Allow it in System Settings > Privacy & Security > Automation.")
    result.check_returncode()
    return parse(result.stdout)


def parse(output):
    if not output.strip():
        return None
    # Ads and podcasts can leave trailing fields empty, so drop only osascript's own newline.
    state, position, duration, art, title, artist, album = output.removesuffix("\n").split("\n")
    return {"playing": state == "playing", "position": int(position), "duration": int(duration),
            "art": art, "title": title, "artist": artist, "album": album}


def font_for(text, size, bold=False):
    if any(ord(c) > 0x24F and not 0x2000 <= ord(c) < 0x2070 for c in text):
        return ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", size)
    font = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
    font.set_variation_by_name("Bold" if bold else "Regular")
    return font


def draw_line(draw, y, text, size, color, bold=False):
    font = font_for(text, size, bold)
    if draw.textlength(text, font) > SIZE - 2 * MARGIN:
        while text and draw.textlength(text + "…", font) > SIZE - 2 * MARGIN:
            text = text[:-1]
        text = text.rstrip() + "…"
    draw.text((MARGIN, y), text, color, font)


def clock(milliseconds):
    minutes, seconds = divmod(milliseconds // 1000, 60)
    return f"{minutes}:{seconds:02}"


def render_background(track, art):
    """Album art, faded to black at the bottom, with the track details on top."""
    shade = numpy.interp(numpy.arange(SIZE), [90, 170], [1, 0.12])[:, None, None]
    image = Image.fromarray((numpy.asarray(art) * shade).astype("uint8"))
    draw = ImageDraw.Draw(image)
    draw_line(draw, 144, track["title"], 24, "white", bold=True)
    draw_line(draw, 176, " · ".join(filter(None, [track["artist"], track["album"]])), 16, GREY)
    return image


def render(background, track):
    image = background.copy()
    draw = ImageDraw.Draw(image)
    right = SIZE - MARGIN
    progress = min(track["position"] / max(track["duration"], 1), 1)
    head = MARGIN + round(progress * (right - MARGIN))
    draw.rounded_rectangle((MARGIN, 208, right, 211), 2, (80, 80, 80))
    draw.rounded_rectangle((MARGIN, 208, max(head, MARGIN + 3), 211), 2, GREEN)
    draw.ellipse((head - 4, 205, head + 4, 213), "white")
    font = font_for("", 14)
    draw.text((MARGIN, 217), clock(track["position"]), GREY, font)
    draw.text((right, 217), clock(track["duration"]), GREY, font, anchor="ra")
    if not track["playing"]:
        draw.rectangle((115, 219, 118, 230), "white")
        draw.rectangle((122, 219, 125, 230), "white")
    return image


def fetch_art(url):
    if not url.startswith("http"):
        return Image.new("RGB", (SIZE, SIZE), (40, 40, 40))
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    return Image.open(io.BytesIO(response.content)).convert("RGB").resize((SIZE, SIZE))


def stopped_screen():
    """A record at rest, for when Spotify is stopped or closed."""
    scale = 4  # Pillow doesn't smooth curves, so draw large and shrink.
    image = Image.new("RGB", (SIZE * scale, SIZE * scale), (12, 12, 14))
    draw = ImageDraw.Draw(image)

    def disc(radius, fill, outline=None):
        x, y = 120 * scale, 88 * scale
        radius *= scale
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill, outline, scale)

    disc(72, (30, 30, 33), (70, 70, 74))
    for radius in range(66, 30, -6):
        disc(radius, (30, 30, 33), (50, 50, 54))
    disc(25, GREEN)
    disc(4, (12, 12, 14))
    image = image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    draw.text((SIZE / 2, 188), "Stopped", "white", font_for("", 26, bold=True), anchor="mm")
    draw.text((SIZE / 2, 215), "Press play in Spotify", GREY, font_for("", 16), anchor="mm")
    return image


def player():
    """Return a function that draws the current frame, fetching art only when the track changes."""
    shown = background = None

    def frame():
        nonlocal shown, background
        track = now_playing()
        if track is None:
            return stopped_screen()
        identity = (track["title"], track["artist"], track["album"], track["art"])
        if identity != shown:
            background = render_background(track, fetch_art(track["art"]))
            shown = identity
        return render(background, track)

    return frame


if __name__ == "__main__":
    cube.start(__doc__, "spotify", player())
