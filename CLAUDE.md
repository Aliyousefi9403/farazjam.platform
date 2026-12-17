# CLAUDE.md — Faraz Jam factory platform

Production tracking for a tempered-glass factory in Tehran (Faraz Jam). The UI is Persian, right-to-left and mobile-first. It runs on one Windows PC in the factory LAN; staff use phones and PCs through a browser.

## Hard constraints (do not break)
- **Python 3.8 compatible, standard library only.** The factory PCs run Windows 7 and the Iranian internet makes pip unreliable. Every module has `from __future__ import annotations`. Do not use `match`, `str.removeprefix`, dict `|` or `functools.cache`.
- **Frontend has no build step and no CDN.** Vanilla ES modules in `web/js`. Vendor files live in `web/vendor` (qrcode-generator MIT, jsQR Apache-2.0); the font is Vazirmatn (OFL).
- **Never touch the accounting system (Sepidar, SQL Server on 192.168.1.150) except read-only.** Never install anything on the cutting-machine PC (Windows XP running Opty-Way 6.2). Never expose this server to the internet; remote access goes over an outbound VPN only.
- Every user-facing string is Persian. API error messages are Persian and shown to users as-is.

## Layout
- `run.py`: entry point (argparse, logging, backups thread, first admin). Inserts its own dir into `sys.path` for embeddable Python.
- `app/config.py`: `DEFAULTS` plus `config.json`. Add every new setting to `DEFAULTS`.
- `app/db.py`: SQLite (WAL). `Database.write()` = process-wide lock + `BEGIN IMMEDIATE` + bumps `meta.data_version`. Migrations are append-only: **add a new string to `MIGRATIONS`, never edit an old one.**
- `app/domain.py`: all business rules (orders → pieces, routes, scanning, breakage/remakes, undo, cutting batches, furnace loads, deliveries, offcuts, dashboard). Functions take `conn` and a user id. Raise `DomainError("<Persian message>")`.
- `app/admin.py`: users and glass types.
- `app/auth.py`: PBKDF2 PINs, session tokens (only sha256 stored), login throttle, agent API keys (`fjk_…`, `Authorization: Bearer`). A key acts as role office, **GET only**, plus `POST /api/suggestions` when its scope is `suggest`.
- Station lock: `users.station`. A locked user can scan or use the furnace only for that stage (`_check_station` in server.py), and the UI goes into kiosk mode.
- `app/packing.py`: shelf-based sheet estimate (an estimate only; the real optimisation is Opty-Way's). Each sheet also lists `leftovers` (reusable offcut rectangles ≥ 300 mm).
- `app/optyway.py`: bridge to Opty-Way on the cutting PC without installing anything there. (1) keyboard-wedge QR codes: a USB scanner on the cutting PC types each row (`{w}{TAB}{h}{TAB}{qty}{TAB}{label}{ENTER}`, template editable in Settings, stored in `meta.optyway`); (2) an import text file with a configurable layout, downloadable or written to a shared folder. UI: `#/print/opty/{batch}`.
- `printing/`: automatic label printing without installing anything. `print_office.py watch` (office PC) renders a 60x40 mm 1-bit bitmap per new piece with headless Edge (`label.js` + `web/vendor/qrcode.js`, payloads from `domain.labels`) into a shared folder; `Sony.ps1` (Windows 7 laptop with the TSC TE200 on USB) prints each file and moves it to `printed/`.
- `tools/sepidar-customers.ps1`: read-only customer export from Sepidar (`localhost\SEPIDAR`, databases Sepidar01/02, `GNR.Party` + `ACC.DL` + `SLS.Invoice`) to CSV for Settings → customer import.
- `app/cameras.py`: read-only NVR snapshots (Hikvision ISAPI `/ISAPI/Streaming/channels/{ch}02/picture` with fallback to `01`, Dahua, or a custom path; digest/basic auth; private LAN IPs only; 2 s cache; max 4 parallel NVR requests). Settings in `meta.cameras`; the password is never returned to the browser or agents. `camera_obs` (migration v3) holds what the vision agent sees (people, vehicles, busy %), kept 14 days. UI `#/cameras` (manager+), settings card for admins. Agent keys with scope `suggest` may GET `/api/cameras*` and POST `/api/cameras/observations`.
- `app/insights.py`: the smart layer, computed from `piece_events`: stage durations, order ETA forecast and at-risk flag, fill suggestions for a batch, queue yield, customers, breakage, Persian daily brief. `run_rules()` (hourly from `run.py`) writes deduped items into `suggestions`.
- Stations: `meta.stages` (JSON list, default cutting/tempering/laminating/assembly; cutting always on). `domain.enabled_stages()` filters every route; `set_enabled_stages` reroutes active pieces. Laminated lines are stored as `kind='double'`, `laminated=1` (migration v4) and go through `laminating` instead of `assembly`.
- Label queue: `print_jobs` (v4). New orders/remakes queue labels when `meta.labels.trigger == 'order'`; in `batch` mode the batch screen queues them sheet by sheet (`domain.batch_label_plan` → a black `kind:'sheet'` header label then that sheet's pieces in (y, x) order). `print_office.py watch` drains the queue in id order.
- `app/scanners.py`: standalone Wi-Fi scanners (table `scanners`, key `fjs_…`, sha256 only). `GET/POST /api/device/scan?key=…&code=…` (no session, no CSRF header) or TCP line protocol on `scanner_tcp_port` (9200, identified by IP). Each scan completes the scanner's station.
- `app/finance.py`: Sepidar sales read from CSVs made by `tools/sepidar-finance.ps1` (read-only SELECTs) in `finance_dir`; imported every 10 min (tables `fin_invoices/fin_items/fin_parties`, full replace per source DB). `summary()` feeds `#/finance` (manager+). Amounts are rial; the UI shows toman.
- `insights.estimate_new_order`: delivery estimate for a draft order from measured m²/day per station (`stage_throughput`, 30 days) plus the current backlog; used live on the new-order form.
- Roles in the UI: office (دفتر و حسابداری) sees dashboard, orders, new order, dispatch, settings only; production pages need floor/manager; finance, insights, cameras need manager. The server enforces manager+ for finance, insights, suggestions, cameras and batch create/cancel, and admin for scanners and stations; `ROUTE_ROLES` in app.js hides the rest.
- `web/js/icons.js`: the SVG line-icon set. Do not use emoji in the UI.
- `app/server.py`: `ThreadingHTTPServer`, `@route(method, pattern, role, write)` decorators, JSON errors, static files with ETag, CSRF via the `X-FJ-Client: 1` header, session cookie `fj_session`.
- `app/seed.py`: demo data generated through the domain functions with a moved clock (`domain.CLOCK`).
- `web/js/app.js`: shell, hash router (`ROUTES`), live refresh (polls `/api/version` every 5 s and calls `view.refresh()`).
- `web/js/core.js`: `api()`, the `h()` DOM builder, Jalali dates (`g2j/j2g/parseJalali`), formatting, toasts, beeps, dialogs, `qrSvg`.
- `web/js/views/*.js`: one module per screen. Each default-exports `async (ctx) => ({ el, refresh?, destroy?, mounted? })`.

## Agents
`agents/vision/vision_agent.py` runs on the GPU PC (ultralytics YOLO + Pillow, pip allowed there): it pulls snapshots through the platform (never the NVR directly), posts per-minute observations, raises after-hours suggestions, and can save frames into a dataset for training factory-specific models.
`agents/` is a separate standard-library package that runs on another machine (laptop now, London GPU later). It reads `/api/agent/snapshot` and posts to `/api/suggestions`. LLM = local Ollama only (sanctions: no US cloud AI for the factory's operations). Agents **draft only**; a human approves in the insights screen.

## Domain model
- Order → lines → **pieces**. A double-glazed line makes two panes per unit (`A`/`B`). Piece code: `<order_no>-<unit:02d>[A|B][R<n>]`.
- Route = cutting → (edging) → (drilling if holes) → washing → (tempering if tempered) → qc → (assembly if double). `current_stage` is the *next* stage to do; `status` is one of active/ready/dispatched/broken/cancelled.
- Scanning at a stage completes it. Earlier skipped stages get `auto` events. Scanning an earlier stage returns "already" (idempotent; safe for offline replay).
- Breakage → status `broken` + a new remake piece (suffix `R1`, `R2`…) starting at cutting. Furnace close turns pieces scanned in but not out into broken pieces (after confirmation).
- `piece_events` is the audit log; undo marks one event group (`grp`) as undone.
- Sizes are stored in **mm**. The UI shows and accepts **cm** (the factory writes cm on paper).
- Dates: timestamps are stored as UTC `YYYY-MM-DDTHH:MM:SSZ`; due dates as ISO dates. The UI shows Jalali. Factory day boundaries use `tz_offset_minutes` (210).

## Commands
- Tests: `python -m unittest discover -s tests -v` (also run them with Python 3.8).
- Demo: `python run.py --demo --port 8000`. Real: `python run.py`.

## Roadmap (next phases)
1. Opty-Way: confirm the real grid column order and import format on site and set them in Settings (`app/optyway.py`). See docs/DEPLOY.md §4b.
2. Read-only Sepidar connector (customers, invoices) on a separate read-only SQL login.
3. Cameras (NVR) in the app; ML on a GPU PC; a plate-reading gate (standalone ANPR camera + relay). See `docs/CAMERAS.md`.
4. Marketing: leads module, site-board OCR, outbox (email/Bale/Telegram), ready-to-post queue. See `docs/MARKETING.md`. Instagram/WhatsApp stay one tap (no Meta business APIs or unofficial bots).
5. Outbound VPN to the owner's PC in London; local LLM agents that **draft only** (a human approves anything outward; agents never move money).
