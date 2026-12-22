# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_blackbox.py [preview.png]"""
import sys
from datetime import datetime, timedelta

from PIL import Image

from blackbox import elapsed, parse, render

LOG = """\
2026-12-18T19:30:00Z [INFO] [app] launched
2026-12-18T19:30:34Z [INFO] [monitor] call state changed: eligibleCallers=1, running=true
2026-12-18T19:30:34Z [INFO] [recorder] start() for Zoom (us.zoom.xos)
2026-12-18T19:30:40Z [INFO] [monitor] mic inactive, starting grace period
2026-12-18T19:30:43Z [INFO] [monitor] call state changed: eligibleCallers=1, running=true
2026-12-18T20:50:04Z [INFO] [recorder] drift: t=4770.0s sys_age=20.5ms
2026-12-18T20:50:06Z [INFO] [monitor] mic inactive, starting grace period
2026-12-18T20:50:11Z [INFO] [recorder] stop() for Zoom (phase=running)
2026-12-18T20:50:11Z [INFO] [transcription] dual-track file detected (2 tracks), mixing before transcription
2026-12-18T20:50:35Z [ERROR] [transcription] failed for 2026-12-18-143034-1AFC: Transcription failed
""".splitlines()


def status_after(count, seconds=1, running=True, extra=()):
    lines = LOG[:count] + list(extra)
    now = datetime.fromisoformat(lines[-1].split()[0]) + timedelta(seconds=seconds)
    return parse(lines, now, running), now


cases = [
    ("ready", status_after(2)),
    ("recording", status_after(3)),
    ("ending", status_after(4)),
    ("recording", status_after(5)),
    ("recording", status_after(6)),
    ("stalled", status_after(6, seconds=60)),
    ("ending", status_after(7)),
    ("transcribing", status_after(9)),
    ("ready", status_after(10)),
    ("off", status_after(6, running=False)),
    ("ready", status_after(6, extra=["2026-12-18T20:55:00Z [INFO] [app] launched"])),
]
for expected, (status, _) in cases:
    assert status["state"] == expected, (expected, status)
assert cases[8][1][0]["note"] == "Transcript failed"
assert elapsed(cases[4][1][0]["started"], cases[4][1][1]) == "1:19:31"

if len(sys.argv) > 1:
    chosen = [cases[i][1] for i in (4, 6, 5, 7, 8, 9)]
    sheet = Image.new("RGB", (250 * 3, 250 * 2), "gray")
    for i, (status, now) in enumerate(chosen):
        sheet.paste(render(status, now), (i % 3 * 250 + 5, i // 3 * 250 + 5))
    sheet.save(sys.argv[1])
print("ok")
