# survey – rules for Claude Code

This repo is **public**, and GitHub Pages serves `main` from the repo root: whatever is pushed to `main` is the live app on the surveyor's phone. Private pointers (folders, logbook) are in `CLAUDE.local.md`, which is not committed.

## Layout
- `src/app.html` – the app (one file, no dependencies). `APP_VERSION` near the top.
- `src/sw.js` – service worker (offline use); `src/static/` – manifest and icons (`tools/make_icons.py` draws the icons).
- `tools/build.py` – inserts packages into the template → `dist/index.html`; stamps `dist/sw.js` with APP_VERSION + hash of index.html; copies `src/static/`.
- `tools/release.py` – public build (house package only) + checks; `--write` copies all of `dist/` to the root.
- `tools/private_sync.py` – copies the private test files into ignored places.
- Root `index.html`, `sw.js`, `manifest.webmanifest`, `icon-*.png`, `README.md` – what is deployed. The first four are only ever written by `tools/release.py --write`.
- `schema/` – `survey-package/1`, `survey-result/1`. `tests/` – browser tests (Playwright).

## Commands (Windows: `py -3.12`)
- Private files in: `py -3.12 tools/private_sync.py` (needs `SURVEY_PRIVATE`).
- Full build for the tests: `py -3.12 tools/build.py`
- Tests: `py -3.12 tests/e2e.py` (port 8765), `py -3.12 tests/e2e_camera.py` (port 8766), `py -3.12 tests/e2e_offline.py` (port 8767, serves dist/ under /survey/). All must pass before a release; run the offline test also on the public build (after `release.py`).
- Release: `py -3.12 tools/release.py` (dry run), then `--write`.

## Rules
1. **Never commit a non-public package, real photos or private documents.** `.gitignore` keeps them out; `private_sync.py` refuses targets git does not ignore. Never run `tools/build.py` without arguments and copy the result to `index.html`.
2. **Work on a branch.** Merge and push to `main` only with the owner's OK, after all test suites pass and `release.py` is clean. After a push, fetch the live page and check `APP_VERSION`.
3. **Bump `APP_VERSION`** (`0.MINOR.PATCH`) on every release, with one line in the version notes.
4. **Do not break stored data on the phone:** IndexedDB database `survey` (version 1) with stores `packages`, `results`, `photos`, `kv`; results keyed by `package_id`, entries by `item_id`, measurements by `key`, photos by id. Internal field names stay; rename only in the export. If the DB version is raised, guard store creation with `objectStoreNames.contains`.
5. **The origin is the data.** Never move the app to another domain, account or path base, and host nothing else on the same GitHub Pages origin.
6. Formats `survey-package/1` and `survey-result/1` are fixed: only optional fields may be added.
7. Keep `window.__survey` (test hook).
8. Line ends: LF everywhere (`.gitattributes`: `* -text`; `core.autocrlf false`).
9. English only, decimal point everywhere, numbered questions to the owner. Bluetooth and the real camera can only be tested on the phone (Chrome on Android, from the https page).
10. **Offline:** the service worker serves the stored app first; a new version waits until the user taps "Reload" (never `skipWaiting` on install – a reload drops the meter connection). It handles only the app's own files and the Google font. Every change to index.html changes the sw.js stamp, so phones see the update.
