"""Browser test of offline use: service worker, opening without network, the update bar.

The built dist/ is copied to tests/out/offline_site/survey/ and served from tests/out/offline_site,
so the app runs under /survey/ as on GitHub Pages. Run tools/build.py first.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "out"
SITE = OUT / "offline_site"
APP = SITE / "survey"
PORT = 8767
URL = f"http://localhost:{PORT}/survey/"
CHROME = os.environ.get("CHROME_PATH") or ("/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)

if SITE.exists():
    shutil.rmtree(SITE)
shutil.copytree(ROOT / "dist", APP)
APP_VERSION = re.search(r"const APP_VERSION = '([^']+)'", (APP / "index.html").read_text(encoding="utf-8")).group(1)

srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "-d", str(SITE)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.8)
errors = []


def check(cond, msg):
    print(("OK    " if cond else "FAIL  ") + msg)
    if not cond:
        errors.append(msg)


def offl_text(page):
    page.click('nav.tabs button[data-tab="pkgs"]')
    page.wait_for_selector("#offl")
    return page.inner_text("#offl")


try:
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = br.new_context(viewport={"width": 412, "height": 915})
        page = ctx.new_page()
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # 1. first visit: the service worker installs and takes control
        page.goto(URL)
        page.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=15000)
        check(True, "service worker installed and in control after the first visit")
        keys = page.evaluate("caches.keys()")
        app_cache = [k for k in keys if k.startswith("survey-app-")]
        check(len(app_cache) == 1 and app_cache[0].startswith("survey-app-" + APP_VERSION + "+"), f"one app cache for {APP_VERSION} ({app_cache})")
        cached = page.evaluate("caches.open(%r).then(c => c.keys()).then(ks => ks.map(r => new URL(r.url).pathname))" % app_cache[0])
        check(sorted(cached) == sorted(["/survey/", "/survey/manifest.webmanifest", "/survey/icon-192.png", "/survey/icon-512.png"]), f"app files cached ({cached})")
        check("ready" in offl_text(page), "Packages tab: offline use ready")
        check(page.evaluate("document.querySelector('link[rel=manifest]') !== null"), "manifest linked")

        # data written online must be there offline
        page.evaluate("window.__survey.S.settings.surveyor = 'OFFLINE-TEST'")
        page.evaluate("""new Promise(res => { const r = indexedDB.open('survey'); r.onsuccess = () => {
            const tx = r.result.transaction('kv', 'readwrite'); tx.objectStore('kv').put('offline-marker', 'test_marker'); tx.oncomplete = () => res(); }; })""")

        # 2. no network: the app still opens, from the stored copy
        ctx.set_offline(True)
        page.reload()
        page.wait_for_selector("header.top h1")
        check(page.inner_text("header.top h1") == "Survey", "app opens with the network off")
        check(page.evaluate("window.__survey && window.__survey.S !== undefined"), "app script runs offline")
        check(APP_VERSION in page.content(), f"offline page is version {APP_VERSION}")
        marker = page.evaluate("""new Promise(res => { const r = indexedDB.open('survey'); r.onsuccess = () => {
            const g = r.result.transaction('kv').objectStore('kv').get('test_marker'); g.onsuccess = () => res(g.result); }; })""")
        check(marker == "offline-marker", "stored data is there offline")
        page2 = ctx.new_page()
        page2.goto(URL)
        page2.wait_for_selector("header.top h1")
        check(page2.inner_text("header.top h1") == "Survey", "a new tab opens the app offline (closed-tab case)")
        page2.close()
        r = page.evaluate("fetch('/survey/README.md').then(r => r.status).catch(e => 'network error')")
        check(r == "network error", "other files are not served from the cache (only the app)")
        ctx.set_offline(False)

        # 3. a new version is published: the bar appears, nothing reloads by itself
        sw = (APP / "sw.js").read_text(encoding="utf-8")
        (APP / "sw.js").write_bytes(re.sub(r"const VERSION = '([^']+)'", r"const VERSION = '\1-next'", sw).encode("utf-8"))
        page.reload()
        page.wait_for_selector("header.top h1")
        page.evaluate("window.__survey.S.__marker = 'same page'")
        page.evaluate("navigator.serviceWorker.getRegistration().then(r => r.update())")
        page.wait_for_selector("#upd:not([hidden])", timeout=15000)
        check(True, "update bar shown when a new version is published")
        page.wait_for_timeout(1500)
        check(page.evaluate("window.__survey.S.__marker") == "same page", "no reload by itself")

        # 4. tapping Reload: the new version takes over and the page reloads
        with page.expect_navigation(timeout=15000):
            page.click("#updBtn")
        page.wait_for_selector("header.top h1")
        check(page.evaluate("window.__survey.S.__marker") is None, "page reloaded after tapping Reload")
        check(page.is_hidden("#upd"), "update bar gone after the reload")
        keys = page.evaluate("caches.keys()")
        app_cache = [k for k in keys if k.startswith("survey-app-")]
        check(len(app_cache) == 1 and app_cache[0].endswith("-next"), f"old app cache removed, new one in use ({app_cache})")
        ver = page.evaluate("""new Promise(res => { navigator.serviceWorker.addEventListener('message', e => res(e.data.version), { once: true });
            navigator.serviceWorker.controller.postMessage('version'); })""")
        check(ver.endswith("-next"), f"new service worker in control ({ver})")

        page.screenshot(path=str(OUT / "offline_packages.png"), full_page=True)
        check(not page_errors, f"no script errors ({page_errors})")
        br.close()
finally:
    srv.terminate()

if errors:
    print(f"\n{len(errors)} FAILED")
    sys.exit(1)
print("\nALL OFFLINE TESTS PASSED")
