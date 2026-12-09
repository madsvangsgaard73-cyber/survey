"""Builds the public index.html and checks it before it goes into the repo root.

1. Builds dist/index.html with the house package only (never the no-argument build).
2. Checks: the only embedded package is HOUSE-BSMT; none of the "forbidden" strings from
   the private sync.json ($SURVEY_PRIVATE) occur in it (case ignored); APP_VERSION is read.
3. With --write: copies dist/index.html to the repo root as index.html.

It does not commit or push.

Usage: python tools/release.py [--write]
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_PACKAGES = ["HOUSE-BSMT"]


def main():
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), str(ROOT / "packages" / "house_ship0.package.json")], check=True)
    data = (ROOT / "dist" / "index.html").read_bytes()
    text = data.decode("utf-8")
    problems = []

    ids = re.findall(r'data-package="([^"]*)"', text)
    if ids != PUBLIC_PACKAGES:
        problems.append(f"embedded packages {ids}, expected {PUBLIC_PACKAGES}")

    priv = os.environ.get("SURVEY_PRIVATE")
    if priv and (Path(priv) / "sync.json").is_file():
        forbidden = json.loads((Path(priv) / "sync.json").read_text(encoding="utf-8")).get("forbidden", [])
        low = text.lower()
        for word in forbidden:
            if word.lower() in low:
                problems.append(f"forbidden text found: {word!r}")
        print(f"checked {len(forbidden)} forbidden strings")
    else:
        problems.append("SURVEY_PRIVATE not set or no sync.json – forbidden strings not checked")

    m = re.search(r"const APP_VERSION = '([^']+)'", text)
    version = m.group(1) if m else "?"
    if b"\r\n" in data:
        problems.append("CRLF line ends in the build")

    print(f"version {version}, {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}")
    if problems:
        for p in problems:
            print("PROBLEM  " + p)
        sys.exit(1)
    if "--write" in sys.argv:
        (ROOT / "index.html").write_bytes(data)
        print("written to index.html")
    else:
        print("OK (dry run – add --write to update index.html)")


if __name__ == "__main__":
    main()
