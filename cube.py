"""Draw on the cube whenever this script's station is selected."""
import subprocess
import sys
import time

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


def select(host, station, home=None):
    """home is the station an alert interrupted, so that another alert can find its way back too."""
    check_in(host, station)
    post(host, "/mode", data={"name": station, "home": home} if home else {"name": station})
    return check_in(host, station)


def run(host, station, frame, alert=None, interval=1, patient=False, wait=False):
    """Keep the cube showing whatever frame() returns while the station is selected.

    Without alert, the station is selected at launch, unless wait is set. With it, the station takes the screen when
    alert() returns a new value, and gives it back when alert() returns None.
    A patient station waits for another station's alert to finish before it shows its own.
    """
    claimed, epoch, shown = wait or alert is not None, None, None
    alerted = previous = None
    if alert:
        print("Running. The cube switches to this station when there is an alert. Press Ctrl+C to stop.")
    elif wait:
        print(f"Running. Choose this station at http://{host}, or press Ctrl+C to stop.")
    while True:
        started, pause = time.monotonic(), 1
        try:
            if not claimed:
                select(host, station)
                claimed = True
                print(f"Running. Choose another station at http://{host}, or press Ctrl+C to stop.")
            turn = check_in(host, station)
            if alert:
                current = alert()
                if not turn["selected"]:
                    previous = None
                if current and current != alerted and not turn["selected"]:
                    state = requests.get(f"http://{host}/state", timeout=10).json()
                    interrupted = state.get("home")  # set while another station's alert has the screen
                    if patient and interrupted:
                        current = alerted
                    else:
                        previous = interrupted or state["mode"]
                        turn = select(host, station, previous)
                elif previous and not current:
                    # The cube doesn't keep text and pictures, so it can't return to them.
                    post(host, "/mode", data={"name": "clock" if previous in ("text", "picture") else previous})
                    previous, turn["selected"] = None, False
                alerted = current
            if turn["epoch"] != epoch:
                epoch, shown = turn["epoch"], None
            if turn["selected"]:
                pause = interval
                image = frame()
                if shown is None:
                    send(host, station, image)
                elif changed := ImageChops.difference(image, shown).getbbox():
                    send(host, station, image, changed[1], changed[3])
                shown = image
        except (requests.RequestException, subprocess.SubprocessError) as error:
            print(error, file=sys.stderr)
            shown = None
            time.sleep(2)
        time.sleep(max(0, pause - (time.monotonic() - started)))


def start(usage, station, frame, alert=None, interval=1, patient=False):
    """Run from the command line. all.sh adds --wait so its stations don't compete for the screen."""
    if len(sys.argv) != 2 and sys.argv[2:] != ["--wait"]:
        sys.exit(usage)
    try:
        run(sys.argv[1], station, frame, alert, interval, patient, wait=len(sys.argv) == 3)
    except KeyboardInterrupt:
        pass
