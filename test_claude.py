# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_claude.py [preview.png]"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

import cube
from claude import alert_for, render, update


def replay(*events):
    sessions = {}
    for at, session, event, *more in events:
        update(sessions, {"at": at, "session": session, "cwd": f"/code/{session}", "event": event,
                          "kind": None, "busy": False, **(more[0] if more else {})})
    return sessions


def state(*events):
    return replay(*events)["app"]["state"]


PROMPT = (0, "app", "UserPromptSubmit")
ASKED = (50, "app", "Notification", {"kind": "permission_prompt"})
assert state(PROMPT) == "working"
assert state(PROMPT, (5, "app", "Stop")) == "done"
assert state(PROMPT, (5, "app", "Stop", {"busy": True})) == "working"
assert state(PROMPT, (5, "app", "Interrupt")) == "stopped"
assert state(PROMPT, (5, "app", "StopFailure")) == "error"
assert state(PROMPT, ASKED) == "needs you"
assert state(PROMPT, ASKED, (55, "app", "PostToolUse")) == "working"
assert state(PROMPT, (5, "app", "PreToolUse")) == "needs you"
assert state(PROMPT, (5, "app", "Stop"), (65, "app", "Notification", {"kind": "idle_prompt"})) == "done"
assert replay(PROMPT, (5, "app", "SessionEnd")) == {}

assert alert_for(replay(PROMPT), 5) is None
assert alert_for(replay(PROMPT, (5, "app", "Stop")), 6) is None, "a quick turn isn't news"
assert alert_for(replay(PROMPT, (90, "app", "Stop")), 95)
assert alert_for(replay(PROMPT, (90, "app", "Stop")), 101) is None
assert alert_for(replay(PROMPT, ASKED), 100)
assert alert_for(replay(PROMPT, ASKED), 111) is None

# The real hook command must produce what update() reads.
hooks = json.loads(Path("claude-hooks.json").read_text())["hooks"]
commands = {hook["command"] for groups in hooks.values() for group in groups for hook in group["hooks"]}
assert len(commands) == 1
jq = commands.pop().split(" >> ")[0]
payload = {"hook_event_name": "Stop", "session_id": "a", "cwd": "/code/app", "background_tasks": [{"type": "subagent"}],
           "last_assistant_message": "secret"}
logged = subprocess.run(jq, shell=True, input=json.dumps(payload), capture_output=True, text=True, check=True).stdout
assert "secret" not in logged and logged.count("\n") == 1
sessions = {}
update(sessions, json.loads(logged))
assert sessions["a"]["state"] == "working"


class Done(Exception):
    pass


def modes_selected(mode, alerts, turned=None, home=None, patient=False):
    """Run the station against a fake cube, one alert value per tick, and list the modes it selects."""
    cube_state, selected, ticks = {"mode": mode, "home": home}, [], iter(enumerate(alerts))

    class Reply:
        def __init__(self, value):
            self.json = lambda: value

    def post(host, path, data=None, **_):
        if path == "/mode":
            cube_state.update(mode=data["name"], home=data.get("home"))
            selected.append(data["name"])
        return Reply({"selected": cube_state["mode"] == "claude", "epoch": 1})

    def alert():
        tick = next(ticks, None)
        if tick is None:
            raise Done
        return tick[1]

    def sleep(_):
        if turned:
            cube_state.update(mode=turned, home=None)

    cube.post, cube.time.sleep = post, sleep
    cube.requests.get = lambda *_, **__: Reply(dict(cube_state))
    try:
        cube.run("cube", "claude", lambda: Image.new("RGB", (240, 240)), alert, patient=patient)
    except Done:
        return selected


assert modes_selected("spotify", [None, "a", "a", None, None]) == ["claude", "spotify"]
assert modes_selected("picture", ["a", None]) == ["claude", "clock"]
assert modes_selected("spotify", ["a", "b", None]) == ["claude", "spotify"]
assert modes_selected("claude", ["a", None]) == [], "stay put if Claude was already chosen"
assert modes_selected("spotify", ["a", "a", None], turned="campfire") == ["claude"], "don't fight the dial"
assert modes_selected("auri", ["a", None], home="spotify") == ["claude", "spotify"], "skip past Auri's alert"
assert modes_selected("auri", ["a", "a"], home="spotify", patient=True) == [], "wait for the other alert"
assert modes_selected("auri", ["a", "a", None], home="spotify", patient=True, turned="clock") == ["claude"], "then take the screen"

if len(sys.argv) > 1:
    other = [(0, "website", "UserPromptSubmit"), (0, "api", "UserPromptSubmit"), (4, "api", "Stop")]
    previews = [(replay(PROMPT, *other), 252), (replay(PROMPT, *other, ASKED), 75),
                (replay(PROMPT, *other, (312, "app", "Stop")), 315), (replay((0, "a-much-longer-project-name", "StopFailure")), 20),
                (replay(PROMPT, (20, "app", "Interrupt")), 30), ({}, 0)]
    sheet = Image.new("RGB", (250 * 3, 250 * 2), "gray")
    for i, (sessions, now) in enumerate(previews):
        sheet.paste(render(sessions, now), (i % 3 * 250 + 5, i // 3 * 250 + 5))
    sheet.save(sys.argv[1])
print("ok")
