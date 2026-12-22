#!/bin/sh
# Build the next firmware version into firmware/, where the control page looks for updates.
# Install and check it on a cube before pushing: everyone's page offers it once it is on main.
set -e
cd "$(dirname "$0")"
version=$(($(cat firmware/version.txt) + 1))
echo "$version" > firmware/version.txt
pio run
rm -f firmware/cube-*.bin.gz
gzip -9 -n -c .pio/build/cube/firmware.bin > "firmware/cube-$version.bin.gz"
echo "Built firmware/cube-$version.bin.gz"
