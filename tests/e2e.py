"""Browser test of the survey app with a simulated Bosch meter (Playwright + Chrome)."""
import io
import os
import json
import struct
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
VINA = ROOT / "packages" / "vina_onboard_check.package.json"

srv = subprocess.Popen([sys.executable, "-m", "http.server", "8765", "-d", str(ROOT / "dist")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.8)
errors = []


def check(cond, msg):
    print(("OK    " if cond else "FAIL  ") + msg)
    if not cond:
        errors.append(msg)


def jpeg_bytes():
    from PIL import Image
    im = Image.new("RGB", (4000, 3000), (200, 60, 40))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return b.getvalue()


try:
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = br.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2, accept_downloads=True)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append("console: " + m.text))
        page.goto("http://localhost:8765/index.html")
        page.wait_for_selector(".card")
        check("The house (ship 0)" in page.inner_text("#hdrObj"), "house package is active at start")
        check(page.evaluate("document.documentElement.lang") == "en", "page language is English")

        # parser against a known frame (1.825 m)
        frame = bytes([0xC0, 0x55, 0x10, 0x06, 0, 0, 0]) + struct.pack("<f", 1.825) + bytes(5)
        m = page.evaluate("f => window.__survey.parseBosch(new Uint8Array(f))", list(frame))
        check(m and abs(m["m"] - 1.825) < 1e-6, f"parser reads 1.825 m ({m})")
        hb = page.evaluate("() => window.__survey.parseBosch(new Uint8Array([0xC0,0x11,0x00,0x3A]))")
        check(hb is None, "heartbeat ignored")
        page.screenshot(path=str(OUT / "1_checklist.png"), full_page=False)

        # simulator on
        page.click("nav.tabs button[data-tab=meter]")
        page.check("#sim")
        page.screenshot(path=str(OUT / "2_meter.png"))
        page.click("nav.tabs button[data-tab=list]")
        page.click("[data-item='H-001']")
        check(page.locator(".mrow.armed").get_attribute("data-row") == "lx", "first measurement waits for laser")
        page.click("#simBtn")
        page.wait_for_timeout(300)
        v1 = page.input_value("[data-val=lx]")
        check(v1 != "" and "," not in v1, f"simulated reading filled in with decimal point ({v1} m)")
        check(page.locator(".mrow.armed").get_attribute("data-row") == "ly", "moves on to next measurement")
        page.click("#simBtn")
        page.wait_for_timeout(300)
        check(page.input_value("[data-val=ly]") != "", "second measurement filled in")
        page.click("#simBtn")
        page.wait_for_timeout(300)
        check(page.locator(".mrow.armed").count() == 0, "no measurements left waiting")
        check("Basement plan 1954" in page.inner_text("main"), "model source shown")
        page.screenshot(path=str(OUT / "3_item.png"), full_page=True)

        # photo
        img = OUT / "test.jpg"
        img.write_bytes(jpeg_bytes())
        page.set_input_files("#galIn", str(img))
        page.wait_for_selector("#ph img[src^=blob]")
        check(page.locator("#ph button").count() == 1, "photo saved and shown")
        page.fill("#note", "Test note")
        page.dispatch_event("#note", "change")
        page.click("[data-st=done]")

        # manual number with decimal point, and a pcs field
        for _ in range(5): page.click("#next")
        check("Basement stairs" in page.inner_text("h2"), "navigation to H-006")
        page.fill("[data-val=in_steps]", "14")
        page.dispatch_event("[data-val=in_steps]", "change")
        page.fill("[data-val=in_width]", "0.92")
        page.dispatch_event("[data-val=in_width]", "change")
        page.wait_for_timeout(200)
        check(page.input_value("[data-val=in_width]") == "0.920", "decimal point accepted and shown")

        # extra measurement and new item
        page.click("#addM")
        page.fill("#nl", "Handrail height")
        page.click("#ok")
        page.fill("[data-val=x1]", "0.9")
        page.dispatch_event("[data-val=x1]", "change")
        page.click("#back")
        page.click("#newItem")
        page.fill("#nt", "Damp patch at floor")
        page.select_option("#nl-level", "Basement")
        page.click("#ok")
        page.wait_for_timeout(300)
        check("Damp patch" in page.inner_text("h2") and "NEW-001" in page.inner_text("main"), "new item created")

        # reload – data must survive
        page.reload()
        page.wait_for_selector(".card")
        page.click("[data-f=all]")
        check("NEW-001" in page.inner_text("main"), "data survives reload")

        # ZIP export
        page.click("nav.tabs button[data-tab=export]")
        page.fill("#sv", "MVJ")
        page.dispatch_event("#sv", "change")
        page.screenshot(path=str(OUT / "4_export.png"))
        with page.expect_download() as dl:
            page.click("[data-x=zip-save]")
        zpath = OUT / dl.value.suggested_filename
        dl.value.save_as(str(zpath))
        check("_result_" in zpath.name, f"English file name ({zpath.name})")
        z = zipfile.ZipFile(zpath)
        check(z.testzip() is None, "ZIP is valid")
        names = z.namelist()
        check({"result.json", "measurements.csv", "README.txt"} <= set(names), f"ZIP contains result, CSV and README ({names[:3]})")
        photos = [n for n in names if n.startswith("photos/")]
        check(photos == ["photos/H-001_01.jpg"], f"photo in ZIP ({photos})")
        from PIL import Image
        im = Image.open(io.BytesIO(z.read(photos[0])))
        check(max(im.size) == 2048, f"photo scaled down to 2048 px ({im.size})")
        res = json.loads(z.read("result.json"))
        schema = json.loads((ROOT / "schema" / "survey-result.schema.json").read_text(encoding="utf-8"))
        try:
            jsonschema.validate(res, schema)
            check(True, "result.json follows the schema")
        except jsonschema.ValidationError as e:
            check(False, "schema error: " + e.message)
        ent = {e["item_id"]: e for e in res["entries"]}
        check(ent["H-001"]["state"] == "done" and len(ent["H-001"]["measurements"]) == 3, "H-001 done with 3 measurements")
        check(all(m.get("height_m") == 0.1 for m in ent["H-001"]["measurements"]), "measuring height 0.10 m carried over from the package")
        check(all(m["status"] == "confirmed" for m in ent["H-001"]["measurements"]), "default status 'confirmed'")
        check(any(m["key"] == "x1" and m["value"] == 0.9 for m in ent["H-006"]["measurements"]), "extra measurement saved as a number")
        check(ent.get("NEW-001", {}).get("new_item") is True, "new item exported")
        check(res.get("surveyor") == "MVJ", "surveyor in the result")
        csv = z.read("measurements.csv").decode("utf-8-sig")
        check(csv.splitlines()[0] == 'item,measurement,from,to,value,unit,height_m,method,status,taken,photo', "CSV has English header")
        check('"0.92"' in csv and "Handrail height" in csv, "CSV with decimal point")
        (OUT / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))

        # H-008: tape fields are typed in and never wait for the laser
        page.click("nav.tabs button[data-tab=list]")
        page.click("[data-item='H-008']")
        check(page.locator(".mrow.armed").get_attribute("data-row") == "k1_laser", "H-008: first laser field waits")
        page.click("#simBtn")
        page.wait_for_timeout(300)
        check(page.locator(".mrow.armed").get_attribute("data-row") == "k2_laser", "H-008: laser skips the tape field")
        check(page.locator("[data-row=k1_tape] [data-last]").count() == 0, "H-008: no laser button on a tape field")
        page.click("[data-val=k1_tape]")
        check(page.locator(".mrow.armed").get_attribute("data-row") == "k2_laser", "H-008: tapping a tape field does not take the laser")
        page.fill("[data-val=k1_tape]", "1.003")
        page.press("[data-val=k1_tape]", "Tab")
        page.wait_for_timeout(300)
        meth = page.evaluate("window.__survey.S.res.entries['H-008'].measurements.find(m => m.key === 'k1_tape').method")
        check(meth == "tape", f"H-008: typed tape value gets method tape ({meth})")
        page.screenshot(path=str(OUT / "4b_h008.png"), full_page=True)

        # VINA package (only when it has been built in English)
        if VINA.exists():
            vp = json.loads(VINA.read_text(encoding="utf-8"))
            pid = vp["package_id"]
            page.click("nav.tabs button[data-tab=pkgs]")
            page.click(f"[data-act={pid}]")
            page.wait_for_selector(".card")
            page.click("[data-f=open]")
            n = page.locator(".card").count()
            exp = sum(1 for i in vp["items"] if i.get("state") != "done")
            check(n == exp, f"VINA: {exp} open/partial items shown ({n})")
            with_model = next(i for i in vp["items"] if any(isinstance(m.get("model_value"), (int, float)) for m in i.get("measurements", [])))
            page.click(f"[data-item={with_model['id']}]")
            page.click("#simBtn")
            page.wait_for_timeout(300)
            check("Deviation from model" in page.inner_text("main"), "deviation from model calculated")
            page.screenshot(path=str(OUT / "5_vina_item.png"), full_page=True)
        else:
            print("SKIP  VINA package not built yet")

        # dark mode
        page.emulate_media(color_scheme="dark")
        page.click("nav.tabs button[data-tab=list]")
        page.screenshot(path=str(OUT / "6_dark.png"))
        br.close()
finally:
    srv.terminate()

print("\n" + ("ALL TESTS PASSED" if not errors else f"{len(errors)} FAILURES:\n" + "\n".join(errors)))
sys.exit(1 if errors else 0)
