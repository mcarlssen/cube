"""Build step: compress page.html into src/page.h and pass on the firmware version."""
import gzip
from pathlib import Path

Import("env")
env.Append(CPPDEFINES=[("FIRMWARE_VERSION", int(Path("firmware/version.txt").read_text()))])

data = gzip.compress(Path("page.html").read_bytes(), mtime=0)
header = "#pragma once\n// Generated from page.html\nconst uint8_t PAGE[] PROGMEM = {" + ",".join(map(str, data)) + "};\n"
target = Path("src/page.h")
if not target.exists() or target.read_text() != header:
    target.write_text(header)
