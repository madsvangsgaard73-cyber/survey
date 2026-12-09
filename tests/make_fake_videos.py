"""Makes the fake camera videos for tests/e2e_camera.py from the two test pictures.

tests/out/dot.y4m    – tests/assets/dot.png   (1280x720, green dot at x 800 / y 300, green paint to the left)
tests/out/nodot.y4m  – tests/assets/nodot.png (same picture with only the green paint)

Each is 3 s at 15 frames/s (45 equal frames, 62 208 349 bytes). With ffmpeg on the PATH the files are
byte-identical to the ones the tests were developed with:
  ffmpeg -loop 1 -i dot.png -t 3 -r 15 -pix_fmt yuv420p -f yuv4mpegpipe dot.y4m
Without ffmpeg a Pillow fallback writes a close (not byte-identical) equivalent, which the tests accept.

Usage: python tests/make_fake_videos.py   (does nothing for a video that already exists; --force remakes)
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "tests" / "assets"
OUT = ROOT / "tests" / "out"
PAIRS = [("dot.png", "dot.y4m"), ("nodot.png", "nodot.y4m")]
HEADER = b"YUV4MPEG2 W1280 H720 F15:1 Ip A0:0 C420jpeg XYSCSS=420JPEG XCOLORRANGE=LIMITED\n"
FRAMES = 45


def with_ffmpeg(src, dst):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(src), "-t", "3", "-r", "15",
                    "-pix_fmt", "yuv420p", "-f", "yuv4mpegpipe", str(dst)], check=True)


def with_pillow(src, dst):
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    y, cb, cr = im.convert("YCbCr").split()
    # limited range (16–235 / 16–240), chroma subsampled 2x2
    y = y.point(lambda v: 16 + v * 219 // 255)
    cb = cb.resize((w // 2, h // 2), Image.BILINEAR).point(lambda v: 16 + v * 224 // 255)
    cr = cr.resize((w // 2, h // 2), Image.BILINEAR).point(lambda v: 16 + v * 224 // 255)
    frame = b"FRAME\n" + y.tobytes() + cb.tobytes() + cr.tobytes()
    with open(dst, "wb") as f:
        f.write(HEADER)
        for _ in range(FRAMES):
            f.write(frame)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    force = "--force" in sys.argv
    for png, y4m in PAIRS:
        dst = OUT / y4m
        if dst.exists() and not force:
            continue
        if shutil.which("ffmpeg"):
            with_ffmpeg(ASSETS / png, dst)
            how = "ffmpeg"
        else:
            with_pillow(ASSETS / png, dst)
            how = "Pillow fallback"
        print(f"{dst} ({dst.stat().st_size} bytes, {how})")


if __name__ == "__main__":
    main()
