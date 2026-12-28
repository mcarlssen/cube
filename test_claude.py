# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_claude.py [preview.png]"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

os.environ.update(CUBE_NEEDS_YOU_MINUTES="5", CUBE_DONE_SECONDS="20")
import claude
from claude import alert_for, badge, cloud_event, render, update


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
assert alert_for(replay(PROMPT, (90, "app", "Stop")), 111) is None
assert alert_for(replay(PROMPT, ASKED), 349)
assert alert_for(replay(PROMPT, ASKED), 351) is None
both = replay(PROMPT, ASKED, (60, "api", "UserPromptSubmit"), (100, "api", "Stop"))
assert [alert_for(both, now)[0] for now in (105, 115)] == ["api", "app"], "news first, then what is urgent"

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

# The cloud hook must send what cloud_event() reads, once per wait, and nothing else.
with tempfile.TemporaryDirectory() as home:
    fake = Path(home) / "curl"
    fake.write_text('#!/bin/sh\n[ ! -e "$HOME/offline" ] && echo "$5" >> "$HOME/sent"\n')
    fake.chmod(0o755)
    env = {**os.environ, "HOME": home, "PATH": f"{home}:{os.environ['PATH']}"}
    (Path(home) / ".claude").mkdir()
    settings = Path(home) / ".claude/settings.json"
    settings.write_text('{"model": "kept", "hooks": {"Stop": [{"hooks": []}]}}')
    for _ in range(2):
        subprocess.run(["bash", "cloud-setup.sh"], env=env, check=True)
    installed = json.loads(settings.read_text())
    assert installed["model"] == "kept" and len(installed["hooks"]["Stop"]) == 2

    def fire(event, **fields):
        payload = json.dumps({"session_id": "private", "hook_event_name": event, **fields})
        for group in installed["hooks"][event]:
            for hook in group["hooks"]:
                subprocess.run(hook["command"], shell=True, input=payload, env=env, text=True, check=True)
        sent = Path(home) / "sent"
        words = [line.split()[1] for line in sent.read_text().splitlines()] if sent.exists() else []
        return words

    assert fire("UserPromptSubmit") == fire("PostToolUse") == fire("Stop", last_assistant_message="Why? Because.\n\nDone.") == []
    (Path(home) / "offline").touch()
    assert fire("Stop", last_assistant_message="It's ready.\n\nShould I merge it?\n") == []
    (Path(home) / "offline").unlink()
    assert fire("Stop", last_assistant_message="It's ready.\n\nShould I merge it?\n") == ["waiting"]
    assert fire("PostToolUse", agent_id="helper") == fire("PreToolUse") == ["waiting"]
    assert fire("UserPromptSubmit") == ["waiting", "over"]
    assert fire("PermissionRequest") == ["waiting", "over", "waiting"]
    assert fire("PostToolUse") == ["waiting", "over"] * 2
    lines = (Path(home) / "sent").read_text().splitlines()
    assert "private" not in str(lines)
sessions = {}
update(sessions, cloud_event({"time": 100, "message": lines[0]}))
assert alert_for(sessions, 101)[:2] == ("cloud session", "needs you")
update(sessions, cloud_event({"time": 110, "message": lines[1]}))
assert sessions == {}
assert cloud_event({"time": 1, "message": "anything else"}) is None and cloud_event({"time": 1}) is None

assert badge("website", "needs you", 1).width < badge("w" * 80, "needs you", 1).width <= 224

with tempfile.TemporaryDirectory() as folder:
    claude.LOG = Path(folder) / "events.jsonl"
    station, counts = claude.station(), []
    for session in "ab":
        with claude.LOG.open("a") as log:
            log.write(json.dumps({"at": time.time(), "session": session, "cwd": "/code/app", "busy": False,
                                  "event": "PreToolUse", "kind": None}) + "\n")
        counts.append(station.event()[2])
    assert counts == [1, 2] and station.badge().height == 24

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
