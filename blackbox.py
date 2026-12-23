#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests", "pyobjc-framework-ScreenCaptureKit"]
# ///
"""Show Blackbox's recording status on the cube: ./blackbox.py 192.168.43.84

Blackbox has no status API, so this follows its log file (format as of 0.9.7). While it records,
the cube also shows how loud you (green, up) and the Mac's audio (blue, down) are.
"""
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

import cube
from cube import SIZE
from levels import BARS, Listener
from player import GREY, font_for

LOG = Path.home() / "Library/Logs/Blackbox/blackbox.log"
LINE = re.compile(r"(\S+) \[(\w+)\] \[(\w+)\] (.*)")
STALLED_AFTER = 30  # seconds; Blackbox logs a heartbeat every 5 while recording

RED, AMBER, GREEN, BLUE = (255, 59, 48), (255, 179, 0), (48, 209, 88), (90, 170, 255)
LOOK = {
    "recording": ("REC", RED),
    "ending": ("ENDING", AMBER),
    "stalled": ("NO AUDIO", AMBER),
    "transcribing": ("TRANSCRIBING", BLUE),
    "ready": ("READY", GREEN),
    "off": ("OFF", GREY),
}


def parse(lines, now, running):
    """Replay the log into the current state."""
    status = {"state": "ready", "app": None, "started": None, "stopped": None, "note": ""}
    heartbeat = None
    for line in lines:
        match = LINE.match(line)
        if not match:
            continue
        stamp, level, category, message = match.groups()
        at = datetime.fromisoformat(stamp)
        state = status["state"]
        if category == "app" and message == "launched" and state != "ready":
            status.update(state="ready", stopped=status["stopped"] or heartbeat)
        elif started := re.match(r"start\(\) for (.+) \(.*\)$", message):
            status.update(state="recording", app=started[1], started=at, stopped=None, note="")
            heartbeat = at
        elif message.startswith("stop() for "):
            status.update(state="ready", stopped=at)
        elif message.startswith("drift:"):
            heartbeat = at
        elif message == "mic inactive, starting grace period" and state == "recording":
            status["state"] = "ending"
        elif message.endswith("running=true") and state == "ending":
            status["state"] = "recording"
        elif category == "transcription" and state in ("ready", "transcribing"):
            if message.startswith("transcribed "):
                status.update(state="ready", note="Transcript ready")
            elif message.startswith("failed for "):
                status.update(state="ready", note="Transcript failed")
            elif message.startswith(("dual-track file detected", "mixed ", "uploaded ", "created transcription")):
                status["state"] = "transcribing"
        elif category == "recorder" and level in ("ERROR", "WARNING") and state in ("recording", "ending"):
            status["note"] = "Check Blackbox"
    if not running:
        status["state"] = "off"
    elif status["state"] in ("recording", "ending") and (now - heartbeat).total_seconds() > STALLED_AFTER:
        status["state"] = "stalled"
    return status


def read_status():
    running = subprocess.run(["pgrep", "-x", "Blackbox"], capture_output=True).returncode == 0
    lines = LOG.read_text(errors="replace").splitlines() if LOG.exists() else []
    return parse(lines, datetime.now(timezone.utc), running)


def elapsed(start, end):
    seconds = max(0, int((end - start).total_seconds()))
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes:02}:{seconds % 60:02}"


def local_time(moment, now):
    moment, now = moment.astimezone(), now.astimezone()
    day = "" if moment.date() == now.date() else moment.strftime("%b %-d, ")
    return day + moment.strftime("%-I:%M %p")


def centered(draw, y, text, size, fill, bold=False):
    while size > 12 and draw.textlength(text, font_for(text, size, bold)) > SIZE - 16:
        size -= 1
    draw.text((SIZE / 2, y), text, fill, font_for(text, size, bold), anchor="mm")


def heading(draw, label, color, dot=True):
    font = font_for(label, 26, True)
    left = (SIZE - draw.textlength(label, font) - 30) / 2
    if dot:
        draw.ellipse((left, 31, left + 20, 51), color)
    draw.text((left + 30, 41), label, color, font, anchor="lm")


def draw_levels(draw, bars):
    """Bars that grow up for you and down for the Mac, with the newest on the right."""
    middle, tallest, left = 150, 32, 226 - BARS * 4
    draw.text((14, middle - 10), "You", GREEN, font_for("", 13), anchor="lm")
    draw.text((14, middle + 10), "Mac", BLUE, font_for("", 13), anchor="lm")
    for i, (you, mac) in enumerate(bars):
        x = left + i * 4
        draw.rectangle((x, middle - 1 - round(you * tallest), x + 2, middle - 1), GREEN)
        draw.rectangle((x, middle + 1, x + 2, middle + 1 + round(mac * tallest)), BLUE)


def render(status, now, bars=None):
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    label, color = LOOK[status["state"]]
    live = status["state"] in ("recording", "ending", "stalled")

    heading(draw, label, color, dot=status["state"] != "recording" or now.second % 2 == 0)

    if live and bars:
        draw.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), 14, outline=color, width=4)
        centered(draw, 86, elapsed(status["started"], now), 52, "white", True)
        draw_levels(draw, bars)
        centered(draw, 208, status["note"] or status["app"], 22, AMBER if status["note"] else "white")
    elif live:
        draw.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), 14, outline=color, width=4)
        centered(draw, 108, elapsed(status["started"], now), 60, "white", True)
        centered(draw, 166, status["app"], 24, "white")
        centered(draw, 200, status["note"] or f"Since {local_time(status['started'], now)}", 17,
                 AMBER if status["note"] else GREY)
    elif status["stopped"] and status["started"]:
        centered(draw, 92, "Last recording", 16, GREY)
        centered(draw, 122, elapsed(status["started"], status["stopped"]), 38, "white", True)
        centered(draw, 158, status["app"], 22, "white")
        centered(draw, 184, local_time(status["stopped"], now), 16, GREY)
        centered(draw, 212, status["note"], 16, AMBER if "failed" in status["note"] else GREY)
    return image


def station():
    """Return a function that draws the current frame, reading the log at most once a second."""
    listener, status, read_at = Listener(), None, 0

    def frame():
        nonlocal status, read_at
        if status is None or time.monotonic() - read_at >= 1:
            status, read_at = read_status(), time.monotonic()
        live = status["state"] in ("recording", "ending", "stalled")
        return render(status, datetime.now(timezone.utc), listener.bars() if live else None)

    return frame


if __name__ == "__main__":
    cube.start(__doc__, "blackbox", station(), interval=0.2)
