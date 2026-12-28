#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show what Claude Code is doing on the cube: ./claude.py 192.168.43.84

The hooks in claude-hooks.json log each session's events; this follows that log.
Cloud sessions report through ntfy.sh if CUBE_CLOUD_TOPIC is set and cloud-setup.sh is installed.
"""
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw

import cube
from blackbox import AMBER, BLUE, GREEN, RED, centered, heading
from cube import BADGE_HEIGHT, SIZE
from player import GREY, clock, font_for

LOG = Path.home() / ".claude/cube-events.jsonl"
LOG_LIMIT = 1_000_000  # bytes
TOPIC = os.environ.get("CUBE_CLOUD_TOPIC")
# How long badges stay. No hook reports that a prompt was approved, so a long approved command keeps its badge.
NEEDS_YOU_ALERT = float(os.environ.get("CUBE_NEEDS_YOU_MINUTES", 120)) * 60
FINISHED_ALERT = float(os.environ.get("CUBE_DONE_SECONDS", 10))
# Seconds without an event; a killed session never logs its end.
FORGET_AFTER = max(2 * 60 * 60, NEEDS_YOU_ALERT, FINISHED_ALERT)
NEWS = 10  # seconds that a new alert comes before older, more urgent ones
LONG_TURN = 30

WAITING = {"permission_prompt", "elicitation_dialog", "elicitation_url_dialog"}
LOOK = {  # most urgent first
    "needs you": AMBER,
    "error": RED,
    "working": BLUE,
    "done": GREEN,
    "stopped": GREY,
}


def update(sessions, event):
    """Apply one logged event to the sessions, keyed by session id."""
    name, at = event["event"], event["at"]
    if name == "SessionEnd":
        sessions.pop(event["session"], None)
        return
    session = sessions.setdefault(event["session"], {"state": "stopped", "since": at, "turn": at})
    session.update(seen=at, project=Path(event["cwd"]).name)

    def become(state):
        session.update(state=state, since=at)

    if name == "UserPromptSubmit":
        session["turn"] = at
        become("working")
    elif name == "PreToolUse" or event["kind"] in WAITING:
        become("needs you")
    elif name in ("PostToolUse", "PostToolUseFailure") and session["state"] == "needs you":
        become("working")
    elif name == "Stop":
        become("working" if event["busy"] else "done")
    elif name == "StopFailure":
        become("error")
    elif name == "Interrupt":
        become("stopped")


def current(sessions, now):
    """Sessions worth showing, most urgent first, then most recent."""
    fresh = [s for s in sessions.values() if now - s["seen"] < FORGET_AFTER]
    return sorted(fresh, key=lambda s: (list(LOOK).index(s["state"]), -s["since"]))


def alert_for(sessions, now):
    alerts = []
    for session in current(sessions, now):
        age = now - session["since"]
        finished = session["state"] in ("done", "error") and session["since"] - session["turn"] >= LONG_TURN
        if session["state"] == "needs you" and age < NEEDS_YOU_ALERT or finished and age < FINISHED_ALERT:
            alerts.append((session["project"], session["state"], session["since"]))
    return min(alerts, key=lambda alert: now - alert[2] >= NEWS, default=None)


def render(sessions, now):
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    shown = current(sessions, now)
    # A task that just finished is the news, even while others are still working.
    alert = alert_for(sessions, now)
    shown.sort(key=lambda s: (s["project"], s["state"], s["since"]) != alert)
    if not shown:
        centered(draw, 104, "Claude Code", 30, "white", True)
        centered(draw, 142, "No active sessions", 18, GREY)
        return image

    first, others = shown[0], shown[1:]
    state, color = first["state"], LOOK[first["state"]]
    heading(draw, state.upper(), color)
    if state in ("needs you", "error"):
        draw.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), 14, outline=color, width=4)
    centered(draw, 98, first["project"], 34, "white", True)
    if state == "working":
        seconds, caption = now - first["turn"], "so far"
    elif state == "needs you":
        seconds, caption = now - first["since"], "waiting"
    else:
        seconds, caption = first["since"] - first["turn"], "taken"
    centered(draw, 144, clock(int(seconds * 1000)), 38, color)
    centered(draw, 172, caption, 16, GREY)
    counts = [(state, sum(s["state"] == state for s in others)) for state in LOOK]
    centered(draw, 212, " · ".join(f"{count} {state}" for state, count in counts if count), 16, GREY)
    return image


def badge(project, state, waiting):
    """A pill such as "website needs you" or "2 sessions need you", with see-through corners."""
    font, room = font_for(project, 16, True), SIZE - 40
    label = {"error": "failed"}.get(state, state)
    if font.getlength(f"{project} {label}") > room:
        while project and font.getlength(f"{project}… {label}") > room:
            project = project[:-1]
        project += "…"
    text = f"{waiting} sessions need you" if state == "needs you" and waiting > 1 else f"{project} {label}"
    size = round(font.getlength(text)) + 24, BADGE_HEIGHT
    corners = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, size[0] * 4 - 1, size[1] * 4 - 1), size[1] * 2, 255)
    pill = Image.new("RGBA", size, LOOK[state])
    ImageDraw.Draw(pill).text((size[0] / 2, size[1] / 2), text, "black", font, anchor="mm")
    pill.putalpha(corners.resize(size))
    return pill


def cloud_event(message):
    """The event in one ntfy message, or None. Anyone who knows the topic can post, so accept only what we expect."""
    found = re.fullmatch(r"([0-9a-f]{12}) (waiting|over)", message.get("message", ""))
    return found and {"at": message["time"], "session": found[1], "cwd": "cloud session", "kind": None, "busy": False,
                      "event": {"waiting": "PreToolUse", "over": "SessionEnd"}[found[2]]}


def follow_cloud(events):
    since = "12h"  # as long as ntfy.sh keeps messages
    while True:
        try:
            reply = requests.get(f"https://ntfy.sh/{TOPIC}/json", params={"poll": 1, "since": since}, timeout=10)
            reply.raise_for_status()
            for message in map(json.loads, reply.text.splitlines()):
                since = message["id"]
                if event := cloud_event(message):
                    events.put(event)
        except Exception as error:
            print(f"cloud sessions: {error}", file=sys.stderr)
        time.sleep(15)


class Follower:
    def __init__(self):
        self.sessions, self.offset, self.cloud = {}, 0, queue.SimpleQueue()
        if TOPIC:
            threading.Thread(target=follow_cloud, args=(self.cloud,), daemon=True).start()
        if LOG.exists() and LOG.stat().st_size > LOG_LIMIT:
            LOG.write_text("\n".join(LOG.read_text().splitlines()[-1000:]) + "\n")

    def read(self):
        while not self.cloud.empty():
            update(self.sessions, self.cloud.get())
        if LOG.exists():
            with LOG.open("rb") as log:
                log.seek(self.offset)
                for line in log:
                    if not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    update(self.sessions, json.loads(line))
        return self.sessions


def station():
    """Shows a badge when a session needs you or has just finished a long task."""
    follower, alert = Follower(), None

    def event():
        nonlocal alert
        now = time.time()
        alert = alert_for(follower.read(), now)
        if alert:  # the count is part of the event, so the badge is redrawn when it changes
            project, state, since = alert
            waiting = sum(s["state"] == "needs you" and now - s["since"] < NEEDS_YOU_ALERT
                          for s in current(follower.sessions, now))
            alert = project, state, waiting, since
        return alert

    return cube.Station("claude", event, lambda: render(follower.sessions, time.time()),
                        badge=lambda: badge(*alert[:3]))


if __name__ == "__main__":
    cube.start(__doc__, station())
