"""Browser test of photo on reading: fake camera (video with a green laser dot) + simulated meter."""
import io
import os
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import jsonschema
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "out"
OUT.mkdir(exist_ok=True)
# browser: $CHROME_PATH if set, else /usr/bin/google-chrome if it exists, else Playwright's own Chromium
CHROME = os.environ.get("CHROME_PATH") or ("/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)
ASSETS = ROOT / "tests" / "assets"
VIDEO = OUT / "dot.y4m"          # 1280x720, dot at (800, 300), green painted area to the left
DOT = (800 / 1280, 300 / 720)

if not (OUT / "dot.y4m").exists() or not (OUT / "nodot.y4m").exists():
    subprocess.run([sys.executable, str(ROOT / "tests" / "make_fake_videos.py")], check=True)
srv = subprocess.Popen([sys.executable, "-m", "http.server", "8766", "-d", str(ROOT / "dist")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.8)
errors = []


def check(cond, msg):
    print(("OK    " if cond else "FAIL  ") + msg)
    if not cond:
        errors.append(msg)


SPOT_JS = """async src => {
  const img = new Image(); img.src = src; await img.decode();
  const w = Math.min(640, img.width), h = Math.round(w * img.height / img.width);
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0, w, h);
  return window.__survey.findLaserSpot(g.getImageData(0, 0, w, h).data, w, h, 'green');
}"""

CHANGE_JS = """async ([a, b]) => {
  const load = async src => { const img = new Image(); img.src = src; await img.decode();
    const w = Math.min(640, img.width), h = Math.round(w * img.height / img.width);
    const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); g.drawImage(img, 0, 0, w, h);
    return { d: g.getImageData(0, 0, w, h).data, w, h }; };
  const A = await load(a), B = await load(b);
  return window.__survey.findDotByChange(A.d, B.d, A.w, A.h, 'green');
}"""

try:
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=CHROME, args=[
            "--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-video-capture={VIDEO}"])
        ctx = br.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2, accept_downloads=True)
        ctx.grant_permissions(["camera"], origin="http://localhost:8766")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append("console: " + m.text))
        page.goto("http://localhost:8766/index.html")
        page.wait_for_selector(".card")

        # the dot finder on its own
        import base64
        b64 = lambda p: ("data:image/png;base64," if str(p).endswith(".png") else "data:image/jpeg;base64,") + base64.b64encode(Path(p).read_bytes()).decode()
        s = page.evaluate(SPOT_JS, b64(ASSETS / "dot.png"))
        check(s and abs(s["x"] - DOT[0]) < 0.006 and abs(s["y"] - DOT[1]) < 0.01, f"dot found in the right place ({s})")
        s0 = page.evaluate(SPOT_JS, b64(ASSETS / "nodot.png"))
        check(s0 is None, f"no dot in an image with only green paint ({s0})")

        # the real case (basement, lamps on, 2026-11-29): dot almost white, room light warm, dot ~3 px
        REAL = (645 / 1080, 839 / 1920)
        rs = page.evaluate(SPOT_JS, b64(ASSETS / "real_lamps_on.jpg"))
        check(rs and abs(rs["x"] - REAL[0]) < 0.01 and abs(rs["y"] - REAL[1]) < 0.01, f"real photo with lamps on: dot found by colour ({rs})")
        r0 = page.evaluate(SPOT_JS, b64(ASSETS / "real_lamps_off_moved.jpg"))
        check(r0 is None, f"same room without the dot: lamps are not taken for a dot ({r0})")
        rc = page.evaluate(CHANGE_JS, [b64(ASSETS / "real_lamps_on.jpg"), b64(ASSETS / "real_lamps_off_moved.jpg")])
        check(rc and abs(rc["x"] - REAL[0]) < 0.01 and abs(rc["y"] - REAL[1]) < 0.01 and (rc["dx"], rc["dy"]) != (0, 0),
              f"real photo: dot found by the laser going off, with hand movement corrected ({rc})")
        rn = page.evaluate(CHANGE_JS, [b64(ASSETS / "real_lamps_off_moved.jpg"), b64(ASSETS / "real_lamps_off_moved.jpg")])
        check(rn is None, "no change between two equal frames gives no dot")
        # dark, grainy pictures: grain is not taken for a dot; a dot in grain is still found; brightness change between frames
        NOISE_JS = """([seed, dot, gain]) => { let s = seed; const rnd = () => (s = (s * 1103515245 + 12345) % 2147483648) / 2147483648;
            const w = 640, h = 360, A = new Uint8ClampedArray(w * h * 4);
            for (let i = 0; i < w * h; i++) { const n = (rnd() - 0.5) * 36, v = 28 + n; A[i * 4] = (v + 4) * gain; A[i * 4 + 1] = v * gain; A[i * 4 + 2] = (v - 3) * gain; A[i * 4 + 3] = 255; }
            if (dot) for (let y = -3; y <= 3; y++) for (let x = -3; x <= 3; x++) if (x * x + y * y <= 9) { const p = ((200 + y) * w + 400 + x) * 4; A[p] = 160; A[p + 1] = 255; A[p + 2] = 150; }
            return A; }"""
        gr = page.evaluate("([J]) => { const f = eval(J); const S = window.__survey; return [1, 2, 3, 4, 5].map(k => S.findLaserSpot(f([k, false, 1]), 640, 360, 'green')); }", [NOISE_JS])
        check(all(g is None for g in gr), f"dark grainy pictures: no false dot ({gr})")
        gd = page.evaluate("([J]) => { const f = eval(J); return window.__survey.findLaserSpot(f([7, true, 1]), 640, 360, 'green'); }", [NOISE_JS])
        check(gd and abs(gd["x"] - 400 / 640) < 0.01 and abs(gd["y"] - 200 / 360) < 0.015, f"dark grainy picture: dot found ({gd})")
        gc = page.evaluate("([J]) => { const f = eval(J); return window.__survey.findDotByChange(f([7, true, 1]), f([8, false, 1.6]), 640, 360, 'green'); }", [NOISE_JS])
        check(gc and abs(gc["x"] - 400 / 640) < 0.01 and abs(gc["y"] - 200 / 360) < 0.015, f"dot found by change although the camera brightened the next frame ({gc})")
        gn = page.evaluate("([J]) => { const f = eval(J); return window.__survey.findDotByChange(f([9, false, 1]), f([10, false, 0.7]), 640, 360, 'green'); }", [NOISE_JS])
        check(gn is None, f"grain and a brightness change alone give no dot ({gn})")
        caps = page.evaluate("() => window.__survey.capText({ exposureCompensation: { min: -2, max: 2, step: 0.10000000149011612 }, focusMode: ['continuous', 'manual'] })")
        check("exposureCompensation: -2…2 (step 0.1)" in caps and "focusMode: continuous/manual" in caps, f"camera controls listed ({caps})")

        # simulator + camera in the item
        page.click("nav.tabs button[data-tab=meter]")
        page.check("#sim")
        check(page.locator("#camOn").count() == 1 and page.locator("#lcol").input_value() == "green", "camera settings exist, green by default")
        page.click("nav.tabs button[data-tab=list]")
        page.click("[data-item='H-002']")
        page.check("#camTg")
        page.wait_for_function("() => window.__survey.CAM.stream && document.querySelector('.cam video')?.videoWidth > 0", timeout=8000)
        page.wait_for_function("() => document.querySelector('.camst')?.textContent.includes('found')", timeout=5000)
        check(True, "camera running and showing 'Laser dot found'")
        page.screenshot(path=str(OUT / "k1_camera_live.png"))

        armed = page.locator(".mrow.armed").get_attribute("data-row")
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 1", timeout=5000)
        en = page.evaluate("() => window.__survey.S.res.entries['H-002']")
        ph = en["photos"][0]
        m = next(x for x in en["measurements"] if x["key"] == armed)
        check(ph["source"] == "reading" and ph["meas_key"] == armed, f"photo linked to measurement {armed}")
        check(m.get("photo_id") == ph["id"], "measurement points to the photo")
        sp = ph.get("spot") or {}
        check(sp.get("from") == "image" and abs(sp["x"] - DOT[0]) < 0.006 and abs(sp["y"] - DOT[1]) < 0.01, f"dot position saved ({sp})")
        check(ph["width"] == 1280 and ph["height"] == 720, f"photo at camera resolution ({ph['width']}×{ph['height']})")
        check(page.locator("#ph .tag").count() == 1 and "◎" in page.inner_text("#ph .tag"), "thumbnail shows measurement and dot")
        page.screenshot(path=str(OUT / "k2_after_reading.png"), full_page=True)

        # second reading gives a new photo for the next measurement
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 2", timeout=5000)
        check(True, "second reading gives a second photo")

        # photo sheet with ring
        page.click("#ph [data-ph]")
        page.wait_for_selector("#sheet.open .ring")
        check("found in the image" in page.inner_text("#sheet"), "photo sheet explains the ring")
        page.screenshot(path=str(OUT / "k3_photo_sheet.png"))
        page.click("#ok")
        page.wait_for_function("() => !document.querySelector('#sheet').classList.contains('open')")
        page.wait_for_timeout(300)

        # if the value is edited by hand, the measurement drops the photo
        page.fill(f"[data-val={armed}]", "1.234")
        page.dispatch_event(f"[data-val={armed}]", "change")
        try:
            page.wait_for_function("k => { const m = window.__survey.S.res.entries['H-002'].measurements.find(x => x.key === k); return m && m.value === 1.234; }", arg=armed, timeout=3000)
        except Exception:
            pass
        m2 = next(x for x in page.evaluate("() => window.__survey.S.res.entries['H-002'].measurements") if x["key"] == armed)
        check("photo_id" not in m2, "hand-edited value no longer points to the photo")

        # leave the item → camera switches off
        page.click("#back")
        page.wait_for_timeout(200)
        check(page.evaluate("() => window.__survey.CAM.stream === null"), "camera switches off when the item is left")

        # export
        page.click("nav.tabs button[data-tab=export]")
        with page.expect_download() as dl:
            page.click("[data-x=zip-save]")
        zpath = OUT / ("camera_" + dl.value.suggested_filename)
        dl.value.save_as(str(zpath))
        z = zipfile.ZipFile(zpath)
        res = json.loads(z.read("result.json"))
        schema = json.loads((ROOT / "schema" / "survey-result.schema.json").read_text(encoding="utf-8"))
        try:
            jsonschema.validate(res, schema)
            check(True, "result.json follows the schema")
        except jsonschema.ValidationError as e:
            check(False, "schema error: " + e.message)
        e2 = next(e for e in res["entries"] if e["item_id"] == "H-002")
        with_photo = [x for x in e2["measurements"] if "photo" in x]
        check(len(with_photo) == 1 and with_photo[0]["photo"] in z.namelist(), f"exported measurement points to a file in the ZIP ({[x.get('photo') for x in with_photo]})")
        p2 = next(p for p in e2["photos"] if p["file"] == with_photo[0]["photo"])
        check(p2["measurement_key"] == with_photo[0]["key"] and p2["laser_spot"]["from"] == "image", "photo key and dot in result.json")
        csv = z.read("measurements.csv").decode("utf-8-sig")
        check(csv.splitlines()[0].endswith(',photo') and with_photo[0]["photo"] in csv, "CSV has a photo column")
        from PIL import Image
        im = Image.open(io.BytesIO(z.read(with_photo[0]["photo"])))
        px = im.getpixel((int(DOT[0] * im.width), int(DOT[1] * im.height)))
        check(px[1] > 200, f"the dot is visible in the saved photo (pixel {px})")
        br.close()

        # fallback: the laser switches off at the reading, dot only seen just before
        br = pw.chromium.launch(executable_path=CHROME, args=[
            "--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-video-capture={OUT / 'nodot.y4m'}"])
        ctx = br.new_context(viewport={"width": 412, "height": 915})
        ctx.grant_permissions(["camera"], origin="http://localhost:8766")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.goto("http://localhost:8766/index.html")
        page.wait_for_selector(".card")
        page.click("nav.tabs button[data-tab=meter]")
        page.check("#sim")
        page.check("#camOn")
        page.click("nav.tabs button[data-tab=list]")
        page.click("[data-item='H-003']")
        page.wait_for_function("() => window.__survey.CAM.stream && document.querySelector('.cam video')?.videoWidth > 0", timeout=8000)
        page.wait_for_timeout(400)
        check("not seen" in page.inner_text(".camst"), "green paint alone gives 'dot not seen'")
        # the laser went off at the reading: the last frame with the dot (kept by the sampler) is saved instead
        page.evaluate("""() => { const C = window.__survey.CAM; const c = document.createElement('canvas'); c.width = 640; c.height = 360;
            const g = c.getContext('2d'); g.fillStyle = '#555'; g.fillRect(0, 0, 640, 360); g.fillStyle = '#20ff40'; g.beginPath(); g.arc(320, 180, 6, 0, 7); g.fill();
            C.dot = { t: Date.now() - 300, spot: { x: 0.5, y: 0.5, score: 200 }, W: 640, H: 360, canvas: c }; }""")
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 1", timeout=5000)
        ph0 = page.evaluate("() => window.__survey.S.res.entries['H-003'].photos[0]")
        check(ph0.get("spot", {}).get("from") == "image" and ph0.get("width") == 640 and 250 <= ph0.get("frame_age_ms", 0) <= 2000,
              f"laser off at the reading: last frame with the dot is saved ({ph0.get('width')} px, {ph0.get('frame_age_ms')} ms before)")
        px = page.evaluate("""async () => { const S = window.__survey.S; const id = S.res.entries['H-003'].photos[0].id;
            const u = document.querySelector(`#ph [data-ph="${id}"] img`).src; const im = new Image(); im.src = u; await im.decode();
            const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const g = c.getContext('2d'); g.drawImage(im, 0, 0);
            return Array.from(g.getImageData(320, 180, 1, 1).data); }""")
        check(px[1] > 200 and px[0] < 120, f"the dot is visible in that photo (pixel {px[:3]})")
        check(page.evaluate("() => window.__survey.CAM.dot") is None, "the stored frame is used only once")
        page.click("#ph [data-ph]:nth-child(1)")
        page.wait_for_selector("#sheet.open")
        check("before the reading, while the laser was still on" in page.inner_text("#sheet"), "photo sheet says the frame is from before the reading")
        page.click("#ok")
        page.wait_for_timeout(300)
        # change path in the app: a frame from just before with the dot on, the live frame without it
        page.evaluate("""() => { const C = window.__survey.CAM, v = C.video, W = v.videoWidth, H = v.videoHeight;
            const c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d'); g.drawImage(v, 0, 0, W, H);
            g.fillStyle = 'rgb(150,205,140)'; g.beginPath(); g.arc(W * 0.3, H * 0.6, 7, 0, 7); g.fill();
            g.fillStyle = 'rgb(250,255,249)'; g.beginPath(); g.arc(W * 0.3, H * 0.6, 3.5, 0, 7); g.fill();
            const w = Math.min(640, W), h = Math.round(w * H / W), s = document.createElement('canvas'); s.width = w; s.height = h;
            const sg = s.getContext('2d'); sg.drawImage(c, 0, 0, w, h);
            C.ring.unshift({ t: Date.now() - 400, small: new Uint8ClampedArray(sg.getImageData(0, 0, w, h).data), w, h, W, H, canvas: c, spot: null }); }""")
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 2", timeout=8000)
        phc = page.evaluate("() => window.__survey.S.res.entries['H-003'].photos[1]")
        spc = phc.get("spot") or {}
        check(spc.get("found_by") == "change" and abs(spc["x"] - 0.3) < 0.01 and abs(spc["y"] - 0.6) < 0.015 and phc.get("frame_age_ms", 0) >= 350,
              f"app uses the frame where the dot went out ({spc}, {phc.get('frame_age_ms')} ms before)")
        page.click("#ph [data-ph]:nth-child(2)")
        page.wait_for_selector("#sheet.open")
        check("went out when the meter measured" in page.inner_text("#sheet"), "photo sheet says how the dot was found")
        page.click("#ok")
        page.wait_for_timeout(300)
        # camera set up for the laser dot: the fake camera has no controls, so the app says so
        check("does not let Chrome change the camera" in page.inner_text("#camCtl"), "camera without controls: the item says so")
        check(page.locator("#camExp").count() == 0, "no slider to adjust while measuring")
        page.click("nav.tabs button[data-tab=meter]")
        page.wait_for_timeout(200)
        check(page.evaluate("() => window.__survey.CAM.stream === null"), "camera off on the Meter tab")
        check(page.locator("#ctune").is_checked() and page.locator("#cexp").input_value() == "-1" and page.locator("#cwb").input_value() == "fixed",
              "Meter tab: laser-dot setup on, -1 EV, fixed white balance by default")
        check("Camera controls on this phone" in page.inner_text("main"), "meter tab lists the camera controls")
        # pretend to be the S24: the settings are applied by themselves when the camera starts
        MOCK = """() => { const C = window.__survey.CAM; C.caps = { exposureMode: ['continuous', 'manual'], exposureCompensation: { min: -2, max: 2, step: 0.1 },
            whiteBalanceMode: ['continuous', 'manual'], colorTemperature: { min: 2850, max: 7000, step: 50 } };
            C.applied = []; C.tuneKey = ''; C.dark = false; C.lowSince = 0; C.highSince = 0; C.track = { applyConstraints: async c => { C.applied.push(c.advanced[0]); } }; }"""
        page.evaluate(MOCK)
        page.evaluate("() => window.__survey.applyTuning()")
        last = lambda: (page.evaluate("() => window.__survey.CAM.applied") or [None])[-1]
        a0 = last()
        check(a0 and a0.get("exposureCompensation") == -1 and a0.get("whiteBalanceMode") == "manual" and a0.get("colorTemperature") == 5000 and a0.get("exposureMode") == "continuous",
              f"camera set once: -1 EV, 5000 K, auto exposure kept ({a0})")
        check(page.evaluate("() => window.__survey.CAM.ringResetAt > Date.now()"), "frames from before a camera change are not compared")
        page.evaluate("() => window.__survey.applyTuning()")
        check(len(page.evaluate("() => window.__survey.CAM.applied")) == 1, "same settings are not sent twice")
        # dark room: back to normal brightness after a delay, and back again when the lights come on
        t0 = page.evaluate("() => Date.now()")
        page.evaluate(f"() => {{ const L = window.__survey.lowLightStep; L(30, {t0}); L(30, {t0 + 800}); }}")
        check(not page.evaluate("() => window.__survey.CAM.dark"), "a short dark moment does not switch")
        page.evaluate(f"() => window.__survey.lowLightStep(30, {t0 + 1600})")
        page.wait_for_timeout(100)
        check(page.evaluate("() => window.__survey.CAM.dark") and last().get("exposureCompensation") == 0, f"dark room: normal brightness ({last()})")
        page.evaluate(f"() => {{ const L = window.__survey.lowLightStep; L(60, {t0 + 2000}); L(60, {t0 + 4000}); }}")
        check(page.evaluate("() => window.__survey.CAM.dark"), "half-dark does not flip back (no back and forth)")
        page.evaluate(f"() => {{ const L = window.__survey.lowLightStep; L(120, {t0 + 4100}); L(120, {t0 + 5700}); }}")
        page.wait_for_timeout(100)
        check(not page.evaluate("() => window.__survey.CAM.dark") and last().get("exposureCompensation") == -1, "lights on again: darker picture again")
        # choices on the Meter tab are applied and remembered
        page.select_option("#cexp", "-1.5")
        page.wait_for_timeout(200)
        check(page.evaluate("() => window.__survey.S.settings.camExposure") == -1.5 and last().get("exposureCompensation") == -1.5, "darker setting applied and remembered")
        page.select_option("#cwb", "auto")
        page.wait_for_timeout(200)
        check(last().get("whiteBalanceMode") == "continuous" and "colorTemperature" not in last(), "automatic white balance can be chosen")
        page.uncheck("#ctune")
        page.wait_for_timeout(200)
        check(last().get("exposureCompensation") == 0 and last().get("whiteBalanceMode") == "continuous", f"setup off: camera fully automatic ({last()})")
        page.check("#ctune"); page.select_option("#cwb", "fixed"); page.select_option("#cexp", "-1")
        page.wait_for_timeout(200)
        page.evaluate("() => { window.__survey.CAM.track = null; }")
        page.click("nav.tabs button[data-tab=list]")
        page.click("[data-item='H-003']")
        page.wait_for_function("() => window.__survey.CAM.stream && document.querySelector('.cam video')?.videoWidth > 0", timeout=8000)
        page.wait_for_timeout(400)
        # only the position is known (no stored frame): ring from earlier frames
        page.evaluate("() => window.__survey.CAM.buf.push({ t: Date.now() - 300, spot: { x: 0.5, y: 0.5, score: 90 } })")
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 3", timeout=5000)
        sp = page.evaluate("() => window.__survey.S.res.entries['H-003'].photos[2].spot")
        check(sp and sp.get("from") == "before" and sp["x"] == 0.5, f"dot position from just before the reading is used ({sp})")
        page.evaluate("() => { window.__survey.CAM.buf.length = 0; window.__survey.CAM.ring.length = 0; }")
        page.click("[data-clr=lx]")          # all three measurements are taken; clear one so the laser has a field to fill
        page.wait_for_timeout(200)
        page.click("[data-val=lx]")
        page.click("#simBtn")
        page.wait_for_function("() => document.querySelectorAll('#ph [data-ph]').length === 4", timeout=5000)
        sp2 = page.evaluate("() => window.__survey.S.res.entries['H-003'].photos[3].spot")
        check(sp2 is None, "without a dot the photo is saved without a ring")
        page.click("#ph [data-ph]:nth-child(4)")
        page.wait_for_selector("#sheet.open")
        check("not found" in page.inner_text("#sheet") and page.locator("#sheet .ring").count() == 0, "photo sheet says the dot was not found")
        br.close()
finally:
    srv.terminate()

if errors:
    print("\n" + str(len(errors)) + " FAILURES:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("\nALL CAMERA TESTS PASSED")
