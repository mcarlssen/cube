# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Run with: uv run test_cube.py"""
from PIL import Image

import cube
from cube import Chooser, Station

ORDER = ["claude", "auri", "blackbox", "spotify"]


def shown(first, *steps):
    """Follow the cube through steps of events. A "dial" event is someone choosing a station."""
    chooser, mode, history = Chooser(ORDER), first, []
    for step in steps:
        mode = step.pop("dial", mode)
        mode = chooser.choose(mode, step, step.pop("reconnected", False))
        history.append(mode)
    return history


MUSIC = {"spotify": "playing"}
assert shown("clock", {}, MUSIC, {}) == ["clock", "spotify", "clock"]
assert shown("clock", MUSIC, {**MUSIC, "auri": 1}, MUSIC, {}) == ["spotify", "auri", "spotify", "clock"]
assert shown("clock", MUSIC, {**MUSIC, "blackbox": 1}, {"blackbox": 1, "auri": 1}, {"blackbox": 1, "claude": 1},
             {"blackbox": 1}, MUSIC) == ["spotify", "blackbox", "auri", "claude", "blackbox", "spotify"]
assert shown("clock", {"auri": 1, "claude": 1}, {"auri": 1}) == ["claude", "auri"]
assert shown("picture", {}, MUSIC, {}) == ["picture", "spotify", "clock"]
assert shown("clock", MUSIC, {"dial": "campfire", **MUSIC}, MUSIC, {**MUSIC, "auri": 1}, MUSIC, {}, MUSIC) == [
    "spotify", "campfire", "campfire", "auri", "campfire", "campfire", "spotify"], "don't fight the dial"
assert shown("clock", {"claude": 1}, {"dial": "clock", "claude": 1}, {"claude": 2}) == ["claude", "clock", "claude"]
assert shown("clock", {"dial": "text"}, {}) == ["text", "text"]
assert shown("clock", MUSIC, {"dial": "clock", "reconnected": True, **MUSIC}) == ["spotify", "spotify"]
assert shown("clock", {"auri": 1}, {}, {"dial": "auri", "reconnected": True}) == ["auri", "clock", "clock"], "a lost request"


def fail():
    raise SystemExit("blocked")


complaints = {}
stations = [Station("spotify", fail, None), Station("auri", lambda: 1, None)]
assert cube.poll(stations, complaints) == cube.poll(stations, complaints) == {"auri": 1}


def play(ticks, dial=None):
    """Run two stations against a fake cube, one second per tick, and list the requests that matter."""
    state, log, clock = {"mode": "clock", "epoch": 0}, [], [0.0]

    class Reply:
        def __init__(self, value):
            self.json = lambda: value

    def enter(mode):
        state.update(mode=mode, epoch=state["epoch"] + 1)

    def post(host, path, data=None, params=None, **_):
        if path == "/mode":
            enter(data["name"])
            log.append(data["name"])
        elif path == "/image":
            assert params["station"] == state["mode"]
            log.append("draw")
        return Reply({"selected": data and data.get("station") == state["mode"], "epoch": state["epoch"]})

    def sleep(seconds):
        clock[0] += seconds
        if clock[0] >= len(ticks):
            raise KeyboardInterrupt
        if clock[0] == dial:
            enter("campfire")

    cube.post, cube.time.sleep, cube.time.monotonic = post, sleep, lambda: clock[0]
    cube.requests.get = lambda *_, **__: Reply(dict(state))
    blank = lambda: Image.new("RGB", (240, 240))
    try:
        cube.run("cube", *(Station(name, lambda name=name: 1 if name in ticks[int(clock[0])] else None, blank)
                           for name in ("auri", "spotify")))
    except KeyboardInterrupt:
        return log


# A frame that hasn't changed isn't sent again, but a station that returns is drawn in full.
assert play([[], ["spotify"], ["spotify"], ["spotify", "auri"], ["spotify"], []]) == [
    "spotify", "draw", "auri", "draw", "spotify", "draw", "clock"]
assert play([["spotify"]] * 5, dial=2) == ["spotify", "draw"]
print("ok")
