# What's Cookin' — standalone rebuild (stage 1)

A rebuild of What's Cookin' as its own app, like AXIS and SizeKeeper: plain HTML, data kept on the phone, works offline, no account.
The old Claude-artifact app (and the "personal edition" on `main`) stay as they are until this one replaces them.

- `web/` — the app (`index.html`, `manifest.json`, `sw.js`, icons). This folder is what gets deployed.
- `tests/run.py` — 28 checks in a phone-size headless Chrome. Run: `(cd web && python3 -m http.server 8780 &)` then `python3 tests/run.py`.

Stage 1: kitchen (fridge, crisper, freezer, counter, pantry), add by hand, leftovers, item actions, past-prime review,
staples / household / pet supplies, shopping list, report, settings, backup / restore (also reads the old app's backups), CSV export.
Next: receipt scanning (stage 2), then recipe ideas, door-check audits and the rest, then shared kitchens.
