#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests", "pyobjc-framework-ScreenCaptureKit"]
# ///
"""Run the Spotify, Blackbox, Claude and Auri stations together: ./all.py 192.168.43.84"""
import auri
import blackbox
import claude
import cube
import player

if __name__ == "__main__":
    # Claude only adds a badge to the others.
    # Highest priority first. Brief events come before long ones, or they would never be seen.
    cube.start(__doc__, claude.station(), auri.station(), blackbox.station(), player.station())
