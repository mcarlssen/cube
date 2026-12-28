# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_player.py [preview.png]"""
import sys

import numpy
from PIL import Image, ImageChops

import player
from cube import rgb565

assert rgb565(Image.new("RGB", (1, 1), (255, 0, 0))) == b"\xf8\x00"
assert rgb565(Image.new("RGB", (1, 1), (0, 0, 255))) == b"\x00\x1f"
assert player.clock(3_725_000) == "62:05"

assert player.parse("\n") is None
player.now_playing = lambda: None
stopped = player.stopped_screen().tobytes()
spotify = player.station()
assert spotify.event() is None and spotify.frame().tobytes() == stopped

now = 0
player.time.monotonic = lambda: now
spotify = player.station()
for now, playing, expect_stopped in [(-1, False, True), (0, True, False), (60, False, False), (69, False, False), (70, False, True),
                                     (75, True, False), (80, False, False), (90, False, True)]:
    player.now_playing = lambda: {"playing": playing, "position": 0, "duration": 1, "art": "", "title": "a",
                                  "artist": "b", "album": "c"}
    assert (spotify.event() is None) == expect_stopped, now
    assert (spotify.frame().tobytes() == stopped) == expect_stopped, now

advert = player.parse("playing\n1000\n30000\n\nAdvertisement\n\n\n")
assert (advert["title"], advert["artist"], advert["album"]) == ("Advertisement", "", "")

ramp = numpy.linspace(60, 255, 240)
art = Image.fromarray(numpy.stack([numpy.tile(ramp, (240, 1)), numpy.tile(ramp[:, None], (1, 240)),
                                   numpy.full((240, 240), 160)], 2).astype("uint8"))
frames = []
for title in ("Short", "A very long title that won’t fit on one line", "夜に駆ける"):
    track = {"playing": False, "position": 0, "duration": 200_000, "title": title, "artist": "Artist", "album": "Album"}
    background = player.render_background(track, art)
    start = player.render(background, track)
    end = player.render(background, {**track, "position": 200_000, "playing": True})
    changed = ImageChops.difference(start, end).getbbox()
    assert changed[1] >= 204, "the playhead changed rows above its strip"
    assert len(rgb565(start)) == 115_200
    frames += [player.render(background, {**track, "position": 80_000})]
if len(sys.argv) > 1:
    sheet = Image.new("RGB", (240 * len(frames), 240))
    for i, frame in enumerate(frames):
        sheet.paste(frame, (240 * i, 0))
    sheet.save(sys.argv[1])
print("ok")
