#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show the birds Auri hears on the cube: ./auri.py 192.168.43.84

Auri saves its history about 2 seconds after a detection; this follows that file.
Photos come from Wikipedia, as in Auri itself.
"""
import io
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import numpy
import requests
from PIL import Image, ImageDraw, ImageOps

import cube
from blackbox import AMBER, GREEN, centered, local_time
from cube import SIZE
from player import GREY, font_for

HISTORY = Path.home() / "Library/Application Support/Auri/recognition-history.json"
SHOW_FOR = timedelta(seconds=20)  # after the last detection
RETRY_PHOTO_AFTER = 600  # seconds


def parse(text):
    """Birds heard live and not rejected in Auri, newest first. Analyzed files don't count."""
    birds = []
    for entry in json.loads(text):
        if entry.get("source", "live") == "live" and entry.get("verification") != "rejected":
            birds.append({
                "id": entry["birdId"], "name": entry["birdName"], "scientific": entry["scientificName"],
                "confidence": entry["confidence"], "at": datetime.fromisoformat(entry["timestamp"]),
                "unusual": (entry.get("rarity") or {}).get("level") == "unusual",
            })
    return sorted(birds, key=lambda bird: bird["at"], reverse=True)


def alert_for(birds, now):
    """When the current spell of birdsong began, or None when it is over.

    One spell is one alert, so choosing another station during a dawn chorus isn't overruled.
    """
    began = None
    end = now
    for bird in birds:
        if end - bird["at"] >= SHOW_FOR:
            break
        began = end = bird["at"]
    return began


def two_lines(draw, name, size):
    """Split a name that is too wide for one line where the halves are most even."""
    words, font = name.split(), font_for(name, size, True)
    if len(words) < 2 or draw.textlength(name, font) <= SIZE - 24:
        return [name]
    splits = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return min(splits, key=lambda pair: max(draw.textlength(line, font) for line in pair))


def fetch_photo(scientific):
    """The bird's Wikipedia photo, or None if its article has none."""
    def get(url):
        response = requests.get(url, headers={"User-Agent": "cube-display/1.0"}, timeout=5)
        response.raise_for_status()
        return response

    title = quote(scientific.replace(" ", "_"), safe="")
    thumbnail = get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}").json().get("thumbnail")
    if not thumbnail:
        return None
    photo = Image.open(io.BytesIO(get(thumbnail["source"]).content)).convert("RGB")
    return ImageOps.fit(photo, (SIZE, SIZE), centering=(0.5, 0.35))  # heads are usually above the middle


def photos():
    """Return a function that finds a bird's photo, asking Wikipedia only once per species."""
    found, retry_at = {}, {}

    def photo(scientific):
        if scientific not in found and time.monotonic() >= retry_at.get(scientific, 0):
            try:
                found[scientific] = fetch_photo(scientific)
            except (requests.RequestException, OSError) as error:
                print(f"No photo of {scientific}: {error}", file=sys.stderr)
                retry_at[scientific] = time.monotonic() + RETRY_PHOTO_AFTER
        return found.get(scientific)

    return photo


def render_photo(bird, today, notes, color, photo):
    """The photo, faded to black at the bottom, with the details on top."""
    lines = two_lines(ImageDraw.Draw(photo), bird["name"], 26)
    top = 196 - 28 * len(lines) - (20 if notes else 0)
    shade = numpy.interp(numpy.arange(SIZE), [top - 60, top], [1, 0.15])[:, None, None]
    image = Image.fromarray((numpy.asarray(photo) * shade).astype("uint8"))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        centered(draw, 182 - 28 * (len(lines) - 1 - i), line, 26, "white", True)
    if notes:
        centered(draw, 184 - 28 * len(lines), " · ".join(notes), 16, AMBER, True)
    draw.text((14, 217), f"{bird['confidence']:.0%}", color, font_for("", 26, True), anchor="lm")
    draw.text((SIZE - 14, 217), f"{today} today", "white", font_for("", 20), anchor="rm")
    return image


def render(birds, now, photo=None):
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    if not birds:
        centered(draw, 104, "Auri", 30, "white", True)
        centered(draw, 142, "No birds heard yet", 18, GREY)
        return image

    bird = birds[0]
    same = [other for other in birds if other["id"] == bird["id"]]
    today = sum(other["at"].astimezone().date() == now.astimezone().date() for other in same)
    # The same bands as Auri: tentative, probable, confident.
    confidence = bird["confidence"]
    color = AMBER if confidence < 0.5 else "white" if confidence < 0.75 else GREEN
    notes = [note for note, applies in (("First ever", len(same) == 1), ("Unusual here", bird["unusual"])) if applies]
    if photo:
        return render_photo(bird, today, notes, color, photo)

    draw.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), 14, outline=AMBER if bird["unusual"] else GREEN, width=4)

    lines = two_lines(draw, bird["name"], 32)
    for i, line in enumerate(lines):
        centered(draw, 66 + 38 * i - 19 * (len(lines) - 1), line, 32, "white", True)

    for x, value, caption, fill in ((66, f"{confidence:.0%}", "confidence", color), (174, str(today), "today", "white")):
        draw.text((x, 140), value, fill, font_for(value, 40, True), anchor="mm")
        draw.text((x, 172), caption, GREY, font_for(caption, 15), anchor="mm")

    centered(draw, 208, " · ".join(notes) or local_time(bird["at"], now), 18, AMBER if notes else GREY, bool(notes))
    return image


def follower():
    """Return a function that lists the birds, reading the file only when Auri has saved it."""
    birds, saved = [], None

    def read():
        nonlocal birds, saved
        if HISTORY.exists() and (changed := HISTORY.stat().st_mtime_ns) != saved:
            birds, saved = parse(HISTORY.read_text()), changed
        return birds

    return read


def station():
    """Has the screen while birds sing."""
    heard, photo, birds = follower(), photos(), []

    def event():
        nonlocal birds
        birds = heard()
        return alert_for(birds, datetime.now(timezone.utc))

    def frame():
        return render(birds, datetime.now(timezone.utc), photo(birds[0]["scientific"]) if birds else None)

    return cube.Station("auri", event, frame)


if __name__ == "__main__":
    cube.start(__doc__, station())
