"""Copies the private files the tests need into this working copy.

The private files (real test photos, non-public packages) are kept outside the repo.
A JSON file in the private folder maps each repo path to its source:

    {"files": {"tests/assets/real_lamps_on.jpg": "tests/assets/real_lamps_on.jpg",
               "packages/<name>.package.json": "<absolute path to the package>"},
     "forbidden": ["<text that must never be in the public build>"]}

Relative sources are read from the private folder. Every target must be ignored by git,
so a private file can never be committed by mistake.

Usage: python tools/private_sync.py [private_folder]
The private folder defaults to $SURVEY_PRIVATE.
"""
import filecmp
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def private_dir():
    p = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SURVEY_PRIVATE")
    if not p:
        sys.exit("Give the private folder as an argument or set SURVEY_PRIVATE.")
    p = Path(p)
    if not (p / "sync.json").is_file():
        sys.exit(f"No sync.json in {p}")
    return p


def ignored(rel):
    r = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT)
    return r.returncode == 0


def main():
    priv = private_dir()
    cfg = json.loads((priv / "sync.json").read_text(encoding="utf-8"))
    bad = 0
    for rel, src in cfg["files"].items():
        src = Path(src) if Path(src).is_absolute() else priv / src
        dst = ROOT / rel
        if not ignored(rel):
            print(f"REFUSED  {rel}: not ignored by git")
            bad += 1
            continue
        if not src.is_file():
            print(f"MISSING  {rel} <- {src}")
            bad += 1
            continue
        if dst.is_file() and filecmp.cmp(src, dst, shallow=False):
            print(f"same     {rel}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"copied   {rel}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
