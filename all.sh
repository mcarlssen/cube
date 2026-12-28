#!/bin/sh
# Run the Spotify, Blackbox, Claude and Auri stations together: ./all.sh 192.168.43.84
# Press Ctrl+C to stop them all.
[ $# -eq 1 ] || { echo "Usage: ./all.sh <cube-ip>" >&2; exit 1; }
cd "$(dirname "$0")" || exit 1
export PYTHONUNBUFFERED=1  # so messages appear at once
trap 'exit 0' INT TERM HUP
trap 'trap "" TERM; kill 0' EXIT
for station in player blackbox claude auri; do
  { "./$station.py" "$1" --wait 2>&1; echo "stopped; restart all.sh to bring it back"; } |
    while IFS= read -r line; do echo "$station: $line"; done &
done
wait
