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


def run(host, station, frame):
    """Select the station, then keep the cube showing whatever frame() returns."""
    claimed, epoch, shown = False, None, None
    while True:
        started = time.monotonic()
        try:
            if not claimed:
                post(host, "/checkin", data={"station": station})
                post(host, "/mode", data={"name": station})
                claimed = True
                print(f"Running. Choose another station at http://{host}, or press Ctrl+C to stop.")
            turn = post(host, "/checkin", data={"station": station}).json()
            if turn["epoch"] != epoch:
                epoch, shown = turn["epoch"], None
            if turn["selected"]:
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
        time.sleep(max(0, 1 - (time.monotonic() - started)))


def start(usage, station, frame):
    if len(sys.argv) != 2:
        sys.exit(usage)
    try:
        run(sys.argv[1], station, frame)
    except KeyboardInterrupt:
        pass
