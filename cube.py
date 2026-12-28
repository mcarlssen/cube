"""Choose which station the cube shows, and draw it."""
import sys
import time
from typing import Callable, NamedTuple

import numpy
import requests
from PIL import ImageChops

SIZE = 240


def rgb565(image):
    r, g, b = numpy.asarray(image.convert("RGB")).astype(">u2").transpose(2, 0, 1)
    return ((r >> 3) << 11 | (g >> 2) << 5 | b >> 3).astype(">u2").tobytes()


def post(host, path, **options):
    response = requests.post(f"http://{host}{path}", timeout=10, **options)
    response.raise_for_status()
    return response


def send(host, station, image, top=0, bottom=SIZE):
    rows = rgb565(image.crop((0, top, SIZE, bottom)))
    post(host, "/image", params={"y": top, "station": station}, files={"image": rows})


def check_in(host, station):
    return post(host, "/checkin", data={"station": station}).json()


class Station(NamedTuple):
    name: str
    event: Callable  # called every second; returns a value while the station has something to show, else None
    frame: Callable  # returns the image to show, after event() has run
    interval: float = 1  # seconds between frames


class Chooser:
    """Decides what the cube shows: the first station with an event, or else what was showing before.

    Choosing a station on the cube dismisses the events of that moment. A dismissed event stays
    dismissed until it ends or changes.
    """

    def __init__(self, names):
        self.names = names  # highest priority first
        self.rest = self.expected = None
        self.dismissed = {}

    def choose(self, mode, events, reconnected=False):
        if mode != self.expected:
            if self.expected is not None and not reconnected:
                self.dismissed = dict(events)
            # After lost contact nobody chose this: the cube restarted, or never got the last request.
            if not reconnected or mode not in self.names:
                self.rest = mode
        self.dismissed = {name: event for name, event in self.dismissed.items() if event == events.get(name)}
        active = (n for n in self.names if events.get(n) is not None and n not in self.dismissed)
        self.expected = next(active, self.rest)
        if self.expected != mode and self.expected in ("text", "picture"):
            self.expected = self.rest = "clock"  # the cube doesn't keep text and pictures
        return self.expected


def poll(stations, complaints):
    """Ask every station for its event. One that fails has none, and doesn't stop the others."""
    events = {}
    for station in stations:
        try:
            events[station.name] = station.event()
            complaints.pop(station.name, None)
        except (Exception, SystemExit) as error:
            if complaints.get(station.name) != str(error):
                print(f"{station.name}: {error}", file=sys.stderr)
            complaints[station.name] = str(error)
    return events


def run(host, *stations):
    """Show the stations on the cube, highest priority first."""
    by_name = {station.name: station for station in stations}
    chooser, complaints, events, checked_in = Chooser(list(by_name)), {}, {}, {}
    epoch = shown = None
    polled_at, reconnected = float("-inf"), False
    print(f"Running {', '.join(by_name)} at http://{host}. Press Ctrl+C to stop.")
    while True:
        started, pause = time.monotonic(), 1
        try:
            if started - polled_at >= 0.9:
                events, polled_at = poll(stations, complaints), started
            for name in by_name:  # the cube forgets a station after 15 seconds
                if started - checked_in.get(name, float("-inf")) >= 5:
                    check_in(host, name)
                    checked_in[name] = started

            # Checking in with the expected station is enough to notice that another was chosen.
            mode = chooser.expected
            turn = check_in(host, mode) if mode in by_name else None
            if not (turn and turn["selected"]):
                mode = requests.get(f"http://{host}/state", timeout=10).json()["mode"]
            target = chooser.choose(mode, events, reconnected)
            reconnected = False
            if target != mode:
                post(host, "/mode", data={"name": target})
            station = by_name.get(target)
            if station:
                if target != mode or not (turn and turn["selected"]):
                    turn = check_in(host, target)
                if turn["epoch"] != epoch:
                    epoch, shown = turn["epoch"], None
                pause = station.interval
                image = station.frame()
                if shown is None:
                    send(host, target, image)
                elif changed := ImageChops.difference(image, shown).getbbox():
                    send(host, target, image, changed[1], changed[3])
                shown = image
        except requests.RequestException as error:
            print(error, file=sys.stderr)
            shown, reconnected = None, True
            time.sleep(2)
        except Exception as error:
            print(f"{chooser.expected}: {error}", file=sys.stderr)
            shown = None
            time.sleep(2)
        time.sleep(max(0, pause - (time.monotonic() - started)))


def start(usage, *stations):
    if len(sys.argv) != 2:
        sys.exit(usage)
    try:
        run(sys.argv[1], *stations)
    except KeyboardInterrupt:
        pass
