# Faraz Jam — factory platform (سامانه تولید فرازجام)

Tracks every piece of glass from order to delivery. Phones and PCs on the factory WiFi open it in a browser.

- **Office:** enter orders (sizes in cm, or paste rows from Excel), see every order's live progress, answer customer calls.
- **Cutting:** queue grouped by thickness and type, sheet estimate and layout, a printed size list for the Opty-Way operator, QR labels sorted by size.
- **Every station:** scan a label to record the work done. Skipped stations are filled in automatically, and you can undo.
- **Tempering furnace:** scan pieces in, fire, scan pieces out. Pieces that never come out are recorded as broken and a remake goes back to the cutting queue.
- **Dispatch:** choose ready orders in stop order. The system plans the truck load (last stop first, biggest glass first) and checks weight against capacity.
- **Offcuts:** leftover glass is stored with a rack location and suggested for new cuts.
- **Dashboard (management):** today's output, where every piece is now, 7-day output, breakage rate, late orders, and a live activity feed.

No internet is needed and nothing is installed. It uses Python's standard library and SQLite, and the browser code is bundled.

## Run the demo (Windows)

1. Copy this folder anywhere, e.g. `C:\FarazJam`.
2. Double-click **`start-demo.bat`**. It uses the bundled `python\` folder (Python 3.8, which runs on Windows 7 SP1 and later).
3. On that PC, open `http://localhost:8000`.
4. On phones on the same WiFi, open the address the window prints, e.g. `http://192.168.1.173:8000`.
   - If phones can't connect, right-click **`open-firewall.bat`** → *Run as administrator*. Do this once.
5. Demo logins (shown on the login page): admin/1111 · manager/4444 · office/2222 · floor/3333.

The demo keeps its data in `data-demo\`. Delete that folder to reset it.

## Run for real

Double-click **`start-server.bat`**. On first start it creates user `admin` with a random PIN, written to `data\FIRST_ADMIN_PIN.txt`. Log in, change the PIN, create users (Settings → Users), and delete that file.

- Data: `data\farazjam.db` (SQLite).
- Automatic backups: `data\backups\`, every 6 hours plus one at each start; the last 60 are kept. **Copy that folder to a USB stick or another PC every week.**
- Logs: `data\logs\server.log`.
- Settings: copy `config.example.json` to `config.json` and edit it (port, label size, sheet size…).
- Forgot a PIN: `python\python.exe run.py --reset-pin admin`

### Which PC should run it?
Any always-on Windows PC on the LAN. **Not the cutting-machine PC.** Preferably not the Sepidar server either. Use a small dedicated PC, or the office PC, until a mini-PC arrives. The `.bat` restarts the server if it ever stops. Put a shortcut to `start-server.bat` in `shell:startup` so it starts with Windows.

## Labels and scanners
- **Label printer:** install its normal Windows driver and set the paper size to the label (default 60×40 mm). In the app press Print and choose the label printer, with margins "None". Each label prints on its own page.
- **QR content:** `1-<id>` for pieces, `2-<id>` for offcuts. Only digits and a dash, so a USB/Bluetooth scanner works even when Windows is set to a Persian keyboard.
- **Scanners:** any USB or Bluetooth scanner in keyboard mode with an Enter suffix. A phone camera also works on `https://` or on `localhost`. With plain `http://` over WiFi, phones should use a Bluetooth scanner, or switch `qr_mode` to `url` so the phone's own camera app opens the piece page.

## Smart layer and agents
- **هوش تولید** (insights): daily brief, order ETA forecast, at-risk orders, yield per glass type, breakage analysis and a suggestions inbox (approve/dismiss).
- Cutting batch page: *fill suggestions*, i.e. other queued pieces of the same glass that fit on the sheets already being cut (less waste), plus the reusable offcuts left over.
- `agents/`: production, sales, finance and marketing agents that run on a laptop or GPU PC with a read-only key. They only draft. See `agents/README.md`.

- **Cutting machine**: batch page → *ارسال به دستگاه برش*: QR codes that a USB scanner on the cutting PC types straight into Opty-Way, or an import file. Nothing is installed on the cutting PC.

Deploy steps: **docs/DEPLOY.md**. Cameras/ML plan: **docs/CAMERAS.md**. Marketing plan: **docs/MARKETING.md**.

## For developers
See `CLAUDE.md`. Run the tests with: `python -m unittest discover -s tests -v`
