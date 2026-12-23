#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show Blackbox's recording status on the cube: ./blackbox.py 192.168.43.84

Blackbox has no status API, so this follows its log file (format as of 0.9.7).
"""
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

import cube
from cube import SIZE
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


def render(status, now):
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    label, color = LOOK[status["state"]]
    live = status["state"] in ("recording", "ending", "stalled")

    heading(draw, label, color, dot=status["state"] != "recording" or now.second % 2 == 0)

    if live:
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


def frame():
    return render(read_status(), datetime.now(timezone.utc))


if __name__ == "__main__":
    cube.start(__doc__, "blackbox", frame)
