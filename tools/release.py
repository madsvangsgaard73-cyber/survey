"""Builds the public files and checks them before they go into the repo root.

1. Builds dist/ with the house package only (never the no-argument build).
2. Checks: the only embedded package is HOUSE-BSMT; none of the "forbidden" strings from
   the private sync.json ($SURVEY_PRIVATE) occur in any text file (case ignored); no CRLF;
   sw.js is stamped with the same APP_VERSION as index.html.
3. With --write: copies every file in dist/ to the repo root (index.html, sw.js, manifest, icons).

It does not commit or push.

Usage: python tools/release.py [--write]
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
PUBLIC_PACKAGES = ["HOUSE-BSMT"]
TEXT = {".html", ".js", ".webmanifest", ".json", ".md", ".txt"}


def main():
    if DIST.exists():
        shutil.rmtree(DIST)  # only files from this build may be published
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), str(ROOT / "packages" / "house_ship0.package.json")], check=True)
    files = sorted(p for p in DIST.iterdir() if p.is_file())
    problems = []

    page = (DIST / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'data-package="([^"]*)"', page)
    if ids != PUBLIC_PACKAGES:
        problems.append(f"embedded packages {ids}, expected {PUBLIC_PACKAGES}")
    m = re.search(r"const APP_VERSION = '([^']+)'", page)
    version = m.group(1) if m else "?"
    sw = (DIST / "sw.js").read_text(encoding="utf-8")
    sm = re.search(r"const VERSION = '([^']+)'", sw)
    if not sm or not sm.group(1).startswith(version + "+"):
        problems.append(f"sw.js stamp {sm.group(1) if sm else None!r} does not match APP_VERSION {version}")

    forbidden = []
    priv = os.environ.get("SURVEY_PRIVATE")
    if priv and (Path(priv) / "sync.json").is_file():
        forbidden = json.loads((Path(priv) / "sync.json").read_text(encoding="utf-8")).get("forbidden", [])
    else:
        problems.append("SURVEY_PRIVATE not set or no sync.json – forbidden strings not checked")
    for f in files:
        data = f.read_bytes()
        if f.suffix in TEXT:
            if b"\r\n" in data:
                problems.append(f"CRLF line ends in {f.name}")
            low = data.decode("utf-8").lower()
            for word in forbidden:
                if word.lower() in low:
                    problems.append(f"forbidden text {word!r} in {f.name}")
        print(f"  {f.name:24s} {len(data):8d} bytes  sha256 {hashlib.sha256(data).hexdigest()[:16]}")
    print(f"version {version}, sw {sm.group(1) if sm else '?'}, {len(forbidden)} forbidden strings checked in {len(files)} files")

    if problems:
        for p in problems:
            print("PROBLEM  " + p)
        sys.exit(1)
    if "--write" in sys.argv:
        for f in files:
            shutil.copyfile(f, ROOT / f.name)
        print("written to the repo root: " + ", ".join(f.name for f in files))
    else:
        print("OK (dry run – add --write to update the repo root)")


if __name__ == "__main__":
    main()
