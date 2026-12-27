# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_auri.py [preview.png]"""
import json
import sys
from datetime import datetime, timedelta, timezone

from PIL import Image

from auri import alert_for, parse, render

NOON = datetime(2026, 7, 1, 12).astimezone()


def entry(seconds, name="American Robin", bird=101, confidence=0.87, **more):
    """One detection as Auri saves it."""
    at = (NOON + timedelta(seconds=seconds)).astimezone(timezone.utc)
    return {"id": "1", "birdName": name, "scientificName": "Turdus migratorius", "confidence": confidence,
            "timestamp": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "birdId": bird, "inferenceMs": 42, "source": "live",
            "verification": "unverified", **more}


def birds(*entries):
    return parse(json.dumps(entries))


def after(seconds):
    return NOON + timedelta(seconds=seconds)


old_format = entry(0)
del old_format["source"], old_format["verification"]
assert len(birds(old_format)) == 1
assert birds(entry(0, source="file"), entry(0, verification="rejected")) == []

assert alert_for([], NOON) is None
assert alert_for(birds(entry(0)), after(3)) == NOON
assert alert_for(birds(entry(0)), after(20)) is None
song = birds(entry(30, "Blue Jay", 7), entry(15), entry(0), entry(-60))
assert alert_for(song, after(33)) == NOON, "one spell of birdsong is one alert"
assert alert_for(birds(entry(40), entry(0)), after(41)) == after(40), "a bird after a quiet spell is a new alert"

if len(sys.argv) > 1:
    unusual = {"rarity": {"level": "unusual", "regionLabel": "Here"}}
    previews = [birds(*[entry(-i * 60) for i in range(12)]), birds(entry(0, "Painted Bunting", 2, 0.92, **unusual)),
                birds(entry(0, "Black-crowned Night Heron", 3, 0.63), entry(-90, "", 3)),
                birds(entry(0, "Northern Rough-winged Swallow", 4, 0.44), entry(-90, "", 4)),
                birds(entry(0, "Killdeer", 5, 1.0), *[entry(-90, "", 5)] * 147), []]
    sheet = Image.new("RGB", (250 * 3, 250 * 2), "gray")
    for i, heard in enumerate(previews):
        sheet.paste(render(heard, after(3)), (i % 3 * 250 + 5, i // 3 * 250 + 5))
    sheet.save(sys.argv[1])
print("ok")
