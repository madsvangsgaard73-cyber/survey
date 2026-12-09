"""Builds dist/: index.html (the app template with the built-in packages embedded),
sw.js (stamped with the app version and a hash of index.html) and the static files
in src/static/ (manifest, icons).

Usage: python tools/build.py [package.json ...]
Without arguments, every file in packages/ is used (the house package first).
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    files = [Path(a) for a in sys.argv[1:]] or sorted(
        (ROOT / "packages").glob("*.package.json"), key=lambda p: (not p.name.startswith("house"), p.name)
    )
    blocks = []
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        txt = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        blocks.append(f'<script type="application/json" data-package="{data["package_id"]}">{txt}</script>')
    tpl = (ROOT / "src" / "app.html").read_text(encoding="utf-8")
    assert "<!--PACKAGES-->" in tpl
    out = tpl.replace("<!--PACKAGES-->", "\n".join(blocks))
    dist = ROOT / "dist" / "index.html"
    dist.parent.mkdir(exist_ok=True)
    # bytes, so the file has LF line ends on every OS (Path.write_text would write CRLF on Windows)
    page = out.encode("utf-8")
    dist.write_bytes(page)
    print(f"{dist} ({len(page) // 1024} kB, {len(files)} packages)")

    # service worker: a new stamp for every change of index.html, so the phone sees the update
    version = re.search(r"const APP_VERSION = '([^']+)'", tpl).group(1)
    stamp = f"{version}+{hashlib.sha256(page).hexdigest()[:10]}"
    sw = (ROOT / "src" / "sw.js").read_text(encoding="utf-8")
    assert "@@VERSION@@" in sw
    (dist.parent / "sw.js").write_bytes(sw.replace("@@VERSION@@", stamp).encode("utf-8"))
    for f in sorted((ROOT / "src" / "static").iterdir()):
        shutil.copyfile(f, dist.parent / f.name)
    print(f"sw.js {stamp}; static: {', '.join(f.name for f in sorted((ROOT / 'src' / 'static').iterdir()))}")


if __name__ == "__main__":
    main()
