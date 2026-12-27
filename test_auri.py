# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_auri.py [preview.png]"""
import io
import json
import sys
from datetime import datetime, timedelta, timezone

import requests
from PIL import Image

import auri
from auri import alert_for, parse, photos, render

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

# Photos, from a fake Wikipedia
wide = Image.new("RGB", (320, 200), "white")  # the hardest photo to read text on
jpeg = io.BytesIO()
wide.save(jpeg, "JPEG")
requested, online = [], False


class Reply:
    content = jpeg.getvalue()

    def __init__(self, url):
        self.url = url

    def raise_for_status(self):
        pass

    def json(self):
        return {} if "Nothing" in self.url else {"thumbnail": {"source": "https://photos/robin.jpg"}}


def get(url, **_):
    requested.append(url)
    if not online:
        raise requests.ConnectionError("offline")
    return Reply(url)


auri.requests.get = get
photo = photos()
assert photo("Turdus migratorius") is None and photo("Turdus migratorius") is None
assert len(requested) == 1, "wait before trying again"
online, auri.RETRY_PHOTO_AFTER = True, 0
photo = photos()
robin = photo("Turdus migratorius")
assert robin.size == (240, 240) and photo("Turdus migratorius") is robin
assert requested[1:] == ["https://en.wikipedia.org/api/rest_v1/page/summary/Turdus_migratorius", "https://photos/robin.jpg"]
assert photo("Nothing here") is None and photo("Nothing here") is None and len(requested) == 4, "remember there is none"

if len(sys.argv) > 1:
    unusual = {"rarity": {"level": "unusual", "regionLabel": "Here"}}
    previews = [birds(*[entry(-i * 60) for i in range(12)]), birds(entry(0, "Painted Bunting", 2, 0.92, **unusual)),
                birds(entry(0, "Black-crowned Night Heron", 3, 0.63), entry(-90, "", 3)),
                birds(entry(0, "Northern Rough-winged Swallow", 4, 0.44), entry(-90, "", 4)),
                birds(entry(0, "Killdeer", 5, 1.0), *[entry(-90, "", 5)] * 147), []]
    sheet = Image.new("RGB", (250 * 3, 250 * 2), "gray")
    for i, heard in enumerate(previews):
        sheet.paste(render(heard, after(3), robin if i < 4 else None), (i % 3 * 250 + 5, i // 3 * 250 + 5))
    sheet.save(sys.argv[1])
print("ok")
