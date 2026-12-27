#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show the birds Auri hears on the cube: ./auri.py 192.168.43.84

Auri saves its history about 2 seconds after a detection; this follows that file.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

import cube
from blackbox import AMBER, GREEN, centered, local_time
from cube import SIZE
from player import GREY, font_for

HISTORY = Path.home() / "Library/Application Support/Auri/recognition-history.json"
SHOW_FOR = timedelta(seconds=20)  # after the last detection


def parse(text):
    """Birds heard live and not rejected in Auri, newest first. Analyzed files don't count."""
    birds = []
    for entry in json.loads(text):
        if entry.get("source", "live") == "live" and entry.get("verification") != "rejected":
            birds.append({
                "id": entry["birdId"], "name": entry["birdName"], "confidence": entry["confidence"],
                "at": datetime.fromisoformat(entry["timestamp"]),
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


def render(birds, now):
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    if not birds:
        centered(draw, 104, "Auri", 30, "white", True)
        centered(draw, 142, "No birds heard yet", 18, GREY)
        return image

    bird = birds[0]
    same = [other for other in birds if other["id"] == bird["id"]]
    today = sum(other["at"].astimezone().date() == now.astimezone().date() for other in same)
    draw.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), 14, outline=AMBER if bird["unusual"] else GREEN, width=4)

    lines = two_lines(draw, bird["name"], 32)
    for i, line in enumerate(lines):
        centered(draw, 66 + 38 * i - 19 * (len(lines) - 1), line, 32, "white", True)

    # The same bands as Auri: tentative, probable, confident.
    confidence = bird["confidence"]
    color = AMBER if confidence < 0.5 else "white" if confidence < 0.75 else GREEN
    for x, value, caption, fill in ((66, f"{confidence:.0%}", "confidence", color), (174, str(today), "today", "white")):
        draw.text((x, 140), value, fill, font_for(value, 40, True), anchor="mm")
        draw.text((x, 172), caption, GREY, font_for(caption, 15), anchor="mm")

    notes = [note for note, applies in (("First ever", len(same) == 1), ("Unusual here", bird["unusual"])) if applies]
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


if __name__ == "__main__":
    heard = follower()
    cube.start(__doc__, "auri", lambda: render(heard(), datetime.now(timezone.utc)),
               lambda: alert_for(heard(), datetime.now(timezone.utc)), patient=True)
