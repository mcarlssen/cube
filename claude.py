#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Show what Claude Code is doing on the cube: ./claude.py 192.168.43.84

The hooks in claude-hooks.json log each session's events; this follows that log.
"""
import json
import time
from pathlib import Path

from PIL import Image, ImageDraw

import cube
from blackbox import AMBER, BLUE, GREEN, RED, centered, heading
from cube import BADGE_HEIGHT, SIZE
from player import GREY, clock, font_for

LOG = Path.home() / ".claude/cube-events.jsonl"
LOG_LIMIT = 1_000_000  # bytes
FORGET_AFTER = 2 * 60 * 60  # seconds without an event; a killed session never logs its end
# No hook reports that a prompt was approved, so a long approved command still looks like it needs you.
NEEDS_YOU_ALERT = 60
FINISHED_ALERT = 10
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
    for session in current(sessions, now):
        age = now - session["since"]
        finished = session["state"] in ("done", "error") and session["since"] - session["turn"] >= LONG_TURN
        if session["state"] == "needs you" and age < NEEDS_YOU_ALERT or finished and age < FINISHED_ALERT:
            return session["project"], session["state"], session["since"]
    return None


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


def badge(project, state):
    """A pill such as "website needs you", with see-through corners."""
    font, room = font_for(project, 16, True), SIZE - 40
    label = {"error": "failed"}.get(state, state)
    if font.getlength(f"{project} {label}") > room:
        while project and font.getlength(f"{project}… {label}") > room:
            project = project[:-1]
        project += "…"
    text = f"{project} {label}"
    size = round(font.getlength(text)) + 24, BADGE_HEIGHT
    corners = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, size[0] * 4 - 1, size[1] * 4 - 1), size[1] * 2, 255)
    pill = Image.new("RGBA", size, LOOK[state])
    ImageDraw.Draw(pill).text((size[0] / 2, size[1] / 2), text, "black", font, anchor="mm")
    pill.putalpha(corners.resize(size))
    return pill


class Follower:
    def __init__(self):
        self.sessions, self.offset = {}, 0
        if LOG.exists() and LOG.stat().st_size > LOG_LIMIT:
            LOG.write_text("\n".join(LOG.read_text().splitlines()[-1000:]) + "\n")

    def read(self):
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
        alert = alert_for(follower.read(), time.time())
        return alert

    return cube.Station("claude", event, lambda: render(follower.sessions, time.time()),
                        badge=lambda: badge(*alert[:2]))


if __name__ == "__main__":
    cube.start(__doc__, station())
