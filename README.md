# What's Cookin' — standalone rebuild (stages 1 and 2)

A rebuild of What's Cookin' as its own app, like AXIS and SizeKeeper: plain HTML, data kept on the phone, works offline, no account.
The old Claude-artifact app (and the "personal edition" on `main`) stay as they are until this one replaces them.

- `web/` — the app (`index.html`, `manifest.json`, `sw.js`, icons).
- `netlify/functions/scan.mjs` — reads receipt photos with Claude, using the key stored on Netlify. Reading rules carried over from the November app.
- `tests/serve.mjs` — serves the app with the real scan function and a fake Claude (no key, no cost).
- `tests/scan_fn_test.mjs` — checks the scan function's guards. `tests/run.py` — the phone checks. `tests/break.py` — the break-it pass (`scan` = scanner only).

Run: `node tests/scan_fn_test.mjs`, then `node tests/serve.mjs &` and `python3 tests/run.py`.

## Deploying
Deploy folder = `web/` + `netlify/` + `netlify.toml` + `netlify/deploy-package.json` copied as `package.json`.
Needs `ANTHROPIC_API_KEY` in the Netlify site's environment (changing it needs a new deploy). Without it everything else works and scanning says it isn't switched on yet.

| Setting (optional) | Default | What it limits, per day |
|---|---|---|
| `WC_SCAN_PER_INSTALL` | 5 | scans per phone |
| `WC_SCAN_PER_IP` | 10 | scans per internet connection |
| `WC_SCAN_DAILY_CAP` | 60 | scans for everyone together |
| `WC_SCAN_REG_PER_IP` | 5 | new phones per connection |

Stage 1: kitchen, add by hand, leftovers, item actions, past-prime review, staples / household / pets, shopping list, report, settings, backup, CSV.
Stage 2: receipt scanning, review, recent trips, learned names. Next: recipe ideas + meal plan, door-check audits and the rest, then shared kitchens.
