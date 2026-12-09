"""Builds dist/index.html: the app template with the built-in packages embedded.

Usage: python tools/build.py [package.json ...]
Without arguments, every file in packages/ is used (the house package first).
"""
import json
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
    dist.write_bytes(out.encode("utf-8"))
    print(f"{dist} ({len(out.encode('utf-8')) // 1024} kB, {len(files)} packages)")


if __name__ == "__main__":
    main()
