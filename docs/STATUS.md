# Status and next steps (read this first)

## Where we are
- Platform works (demo verified). Not yet in real use. Next: run in real mode (`python3 run.py --port 8000`, no `--demo`) and enter one real order from a paper slip.
- Phones could not open the platform from the Mac over the factory Wi-Fi. Check in this order: the URL needs `http://` and `:8000`; the macOS firewall must allow python3; the Wi-Fi may isolate clients (test with the phone's hotspot).

## Cutting machine (facts from photos, Dec 2026)
- CMS cutting table, Siemens control (HMI Siemens, NC-Way 1.2.0.19), Windows XP.
- Optimiser: **Opty-Way 6.2.6.19** by Optima S.r.l., S/N 8316, units **mm**. The PC clock is set to 2015 (leave it).
- Orders screen → "Order" tab form fields: Quantity, ± (defaults to 50 and 2 on a new row), 1st Material (dropdown), Shape, X Dimension, Y Dimension, Grinding, Customer, Order, Delivery Date, Label, Rack, Priority, Preference, Notes, Id, Rotation, Spacer to Glass Dist, Bending Text, Hole.
- Material names in Opty-Way: `4MM 225 NO TRIM`, `6MM 225`, `10MM SEFID 225`, `4MM SEFID 200` (full list is under Stock).
- Right-click in the orders list: Export / Group By / Customize Current View / Configurations. No import found yet.
- Cutting Orders screen: 488 past work orders (M00xxx) with Real Waste / Total Waste (e.g. 27.78% / 30.99%). Upload/Download (Ctrl+D) sends a plan to the table.
- Machine alarm seen: `700035 CARRIER DOWN NO SIGNAL` (machine sensor/air issue, for the CMS technician; not related to the platform).
- AnyDesk is installed on the cutting PC.

## Rules
- Never install or change anything on the cutting PC. Only a USB 2D scanner (keyboard wedge) is plugged in.
- Never write to Sepidar. Read-only, after the backup.

## Open questions (needed to finish the scanner template in Settings → دستگاه برش)
1. Tab order of the Order form, starting from Quantity (phone video while pressing Tab ~20 times).
2. Which key creates a new row: Enter, Insert, or the toolbar "new" icon?
3. Does typing into the Material dropdown select the material (e.g. typing "4MM 225")?
4. Export submenu formats and the toolbar tooltips. Look for an Import option.
5. Ask Optima/CMS whether the order-import-from-file module can be enabled.

## Plan for the first live test
1. Real mode on the Mac, admin PIN from `data/FIRST_ADMIN_PIN.txt`.
2. Enter one real small order (3–5 pieces) → print labels.
3. Cutting → batch → "⌨ ارسال به دستگاه برش" on the phone.
4. At the cutting PC: new order in Opty-Way, scan code 1, 2, 3… Compare with the paper slip. Run in parallel with paper for a few days.
