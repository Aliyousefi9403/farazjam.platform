# Deploy day checklist

The platform runs **inside the factory**, on one of the PCs you already have. Phones and PCs open it through the browser on the factory Wi-Fi/LAN. It keeps working when the internet goes down. Nothing is in the cloud.

```
 factory LAN ───────────────────────────────────────────────
  [platform PC]  run.py  :8000   ← phones (Wi-Fi), office PCs, TV
        ▲
        │ read-only key (fjk_…)
  [your laptop]  agents/run_agents.py + Ollama  (now, while you are in Tehran)
        ⋮
  later: [London RTX 5090] same agents, over an outbound VPN (no open ports in the factory)
```

## 0. Before anything
- [ ] Backup of the Sepidar server is done and copied off the machine.
- [ ] **Do not** use the cutting PC (Windows XP, Opty-Way). Prefer **not** to use the Sepidar server either.

## 1. Choose the platform PC
Any Windows 7/10/11 PC that stays on all day (office PC is fine). 4 GB RAM is plenty.
- [ ] Give it a **fixed IP** (router DHCP reservation, or Windows network settings), e.g. `192.168.1.160`.
- [ ] Power settings → never sleep.

## 2. Install (5 minutes, no internet needed)
1. Copy the `farazjam-platform` folder to `C:\farazjam-platform` (it already contains Python in `python\`).
2. Right-click `open-firewall.bat` → **Run as administrator** (opens port 8000 on the LAN only).
3. Double-click `start-server.bat`. The first time it writes the admin PIN to `data\FIRST_ADMIN_PIN.txt`. Log in as `admin`, change the PIN, then delete that file.
4. Auto-start: press Win+R → `shell:startup` → put a **shortcut** to `start-server.bat` there.
5. On a phone on the factory Wi-Fi open `http://192.168.1.160:8000` → browser menu → *Add to Home screen*.

To try first without real data: `start-demo.bat` (separate `data-demo` folder; delete it afterwards).

## 3. People and phones
In **Settings → Users**:
- Father / uncle / cousin: role **manager** (or admin for one person).
- Office: role **office** (enters orders, prints labels, tells customers the stage).
- Each station phone: role **floor** and set **ایستگاه (station)**. A station-locked phone:
  - opens straight into that station's scan screen, no menus;
  - the server refuses scans for any other stage, so a worker can't scan the wrong station by mistake.
  - Tempering phone → furnace screen (scan in / scan out).

Cheap Android phones: install **Fully Kiosk Browser** (or use Android *App pinning*: Settings → Security → Pin app), start URL `http://192.168.1.160:8000`, log in once with the station user. The session stays logged in. Unlocking a phone is done by an admin (change the user in Settings).

## 4. Label printer (office / platform PC, never the cutting PC)
1. Install the printer's Windows driver on the PC that will print (the platform PC or an office PC). Connect by USB or network.
2. In the driver: *Printing Preferences → Page/Stock*: create a paper size **60 × 40 mm** (or your roll size), gap/black-mark as on the roll, darkness medium.
3. If your roll is not 60×40, set `label_width_mm` / `label_height_mm` in `config.json` to match and restart.
4. Test: open any order → **چاپ برچسب‌ها** → print. In Chrome's print dialog choose the label printer, *More settings → Margins: None, Scale: Default*, untick *Headers and footers*. Chrome remembers this.
5. One label per page should come out with a sharp QR. Scan it with a station phone to check.
Labels for a whole cutting batch: batch page → **چاپ برچسب‌ها** (sorted biggest first, so they come out in the same order the operator cuts).

## 4b. Cutting machine: orders go in without typing sizes
Nothing is installed on the cutting PC. Two ways, try A first:

**A. USB QR scanner "types" the orders into Opty-Way** (works with any Opty-Way)
1. Buy a **2D** USB barcode scanner that can read screens (any 2D imager; Honeywell / Zebra / Datalogic or a good Chinese 2D model). In its manual find the setting that sends **Tab and Enter** from QR content ("function key / control character output"), usually by scanning a setup barcode once.
2. Plug it into the cutting PC. It works as a keyboard on Windows XP with no driver.
3. On the cutting PC make sure the keyboard language is **EN** (Alt+Shift), otherwise digits come out wrong.
4. Platform → Settings → **دستگاه برش (اپتی‌وی)**: open Notepad on the cutting PC, scan the test QR. You should see `1250⇥800⇥1⇥TEST-01` and a new line.
5. Open Opty-Way → new order → click the first **width** cell. Scan the test QR again. See where each value lands. If the column order or units differ, change the template in Settings (e.g. `{h}{TAB}{w}{TAB}{qty}{ENTER}`, or units cm) until one scan makes one correct row.
6. Daily use: office creates the cutting batch → **⌨ ارسال به دستگاه برش**. Either print the QR sheet or open the same page on a phone (one big QR at a time, "بعدی" after each scan). The operator scans 1, 2, 3… and then runs Opty-Way's optimisation as usual.
   - Mode "هر قطعه یک ردیف" puts our piece code (e.g. 1026-03) in Opty-Way's **Label** field, so Opty-Way's own label printing (Orders → Label, Ctrl+L) can print our code on each piece in cutting order.

**B. Import file** (only if Opty-Way's order import exists in your licence)
1. Check Opty-Way's menus for *Import / Importa / ASCII / Excel* under File or Orders, or ask the vendor: "Does our Opty-Way 6.2 licence include importing orders from a text/CSV file, and what is the file format?"
2. Put that format into Settings (file row template, separator, extension, encoding).
3. Make a folder `C:\farazjam-platform\optyway` on the platform PC, share it read-only on the LAN, and enter it as **پوشه مشترک** in Settings.
4. Batch page → **⌨ ارسال به دستگاه برش → 📂 نوشتن در پوشه مشترک**. On the cutting PC Opty-Way imports `\\PLATFORM-PC\optyway\FJ0012.txt`. (Or download the file and carry it on a USB stick.)

## 5. Your laptop as the "brain" (now)
1. Settings → **کلیدهای دسترسی عامل‌های هوشمند** → create a key, scope *suggest*. Copy it (shown once).
2. On the laptop: install Python 3.8+ and (optional, for written drafts) [Ollama](https://ollama.com) then `ollama pull qwen2.5:14b` (on a laptop without a big GPU use `qwen2.5:7b`).
3. `cd agents`, copy `agents.example.json` → `agents.json`, set `platform_url` to the factory PC IP and paste the key.
4. `python run_agents.py --once` to test, then `python run_agents.py` to keep it running.
Without Ollama the agents still run using built-in rules. Their output appears in **هوش تولید → پیشنهادها**. Nothing goes out to a customer until someone approves it and sends it by hand.

The key is read-only + "write suggestions". It cannot create orders, change users, or touch money. Revoke it any time in Settings.

## 6. Later: London
Outbound VPN only (e.g. SoftEther/WireGuard client on the platform PC dialling *out* to London). Then on the 5090 run exactly the same `agents/` folder with `platform_url` = the factory PC's VPN address. No port forwarding on the factory router, ever.

## 7. Backups
Automatic: every 6 h into `data\backups` (60 kept). Once a week copy `data\backups` to a USB stick. Settings → Backup now does an immediate one.

## If something goes wrong
- Page doesn't open: is the black `start-server` window open on the platform PC? It restarts itself if it crashes. Check the IP did not change.
- Forgot admin PIN: on the platform PC run `python\python.exe run.py --reset-pin admin`.
- Logs: `data\logs\`.
