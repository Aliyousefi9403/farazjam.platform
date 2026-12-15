"""Bridge to the cutting machine's optimiser (Opty-Way 6.2 on the Windows XP PC).

We never install anything on the cutting PC. Two ways to get a cutting batch
into Opty-Way without typing sizes by hand:

1. **Keyboard QR** (works with any Opty-Way): a USB 2D barcode scanner plugged
   into the cutting PC behaves like a keyboard. Each QR code holds one or more
   order rows plus Tab/Enter keystrokes, so scanning it "types" the rows into
   Opty-Way's order grid. The field order is a template the admin edits.
2. **Import file** (only if Opty-Way's order import is licensed/available): the
   same rows rendered as a text file with a configurable layout, downloaded or
   written into a shared folder that Opty-Way imports from.

Settings live in the database (``meta`` key ``optyway``) so the admin can tune
them from the Settings page while standing next to the machine.

Template tokens: {w} {h} {qty} {label} {order} {customer} {thickness} {glass}
{n} (row number), and keystrokes {TAB} {ENTER}.
"""
from __future__ import annotations

import json
import os
import re

DEFAULTS = {
    # "pieces": one row per piece, qty 1, label = piece code (Opty-Way can print our code on its labels)
    # "sizes":  one row per distinct size with a quantity (fewer rows to scan)
    "mode": "pieces",
    "units": "mm",          # "mm" or "cm"
    "decimal_sep": ".",
    "key_row": "{w}{TAB}{h}{TAB}{qty}{TAB}{label}{ENTER}",
    "rows_per_qr": 1,
    "file_header": "",
    "file_row": "{w};{h};{qty};{label};{order}",
    "file_ext": ".txt",
    "file_encoding": "cp1252",   # XP-era software usually expects ANSI; Persian is replaced by '?'
    "file_dir": "",              # e.g. C:\\farazjam-platform\\optyway (shared on the LAN)
}

TOKENS = ("w", "h", "qty", "label", "order", "customer", "thickness", "glass", "n")
_TOKEN_RE = re.compile(r"\{([A-Za-z]+)\}")
ENCODINGS = ("cp1252", "ascii", "utf-8", "utf-8-sig", "cp1256")


class SettingsError(ValueError):
    pass


def load_settings(conn) -> dict:
    row = conn.execute("SELECT value FROM meta WHERE key = 'optyway'").fetchone()
    s = dict(DEFAULTS)
    if row:
        try:
            s.update({k: v for k, v in json.loads(row["value"]).items() if k in DEFAULTS})
        except (ValueError, AttributeError):
            pass
    return s


def save_settings(conn, data: dict) -> dict:
    s = load_settings(conn)
    for k in DEFAULTS:
        if k in data and data[k] is not None:
            s[k] = data[k]
    s["mode"] = s["mode"] if s["mode"] in ("pieces", "sizes") else "pieces"
    s["units"] = s["units"] if s["units"] in ("mm", "cm") else "mm"
    s["decimal_sep"] = "," if s["decimal_sep"] == "," else "."
    try:
        s["rows_per_qr"] = max(1, min(20, int(s["rows_per_qr"])))
    except (TypeError, ValueError):
        raise SettingsError("تعداد ردیف در هر QR باید عدد باشد")
    if s["file_encoding"] not in ENCODINGS:
        raise SettingsError("کدگذاری فایل نامعتبر است")
    for key in ("key_row", "file_row", "file_header"):
        s[key] = str(s[key] or "")
        for tok in _TOKEN_RE.findall(s[key]):
            if tok not in TOKENS and tok not in ("TAB", "ENTER"):
                raise SettingsError("در الگو نشانه ناشناخته هست: {%s}" % tok)
    if not s["key_row"].strip() or not s["file_row"].strip():
        raise SettingsError("الگوی ردیف نمی‌تواند خالی باشد")
    ext = str(s["file_ext"] or ".txt").strip()
    s["file_ext"] = ext if ext.startswith(".") else "." + ext
    s["file_dir"] = str(s["file_dir"] or "").strip()
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('optyway', ?)", (json.dumps(s),))
    return s


def _num(mm, s) -> str:
    v = mm / 10.0 if s["units"] == "cm" else float(mm)
    text = ("%.1f" % v).rstrip("0").rstrip(".")
    return text.replace(".", s["decimal_sep"])


def rows(batch: dict, s: dict) -> list:
    """Rows in cutting order (largest first), as dicts of template values."""
    out = []
    if s["mode"] == "sizes":
        for sz in batch["sizes"]:
            out.append({"w": sz["w"], "h": sz["h"], "qty": sz["qty"], "label": sz["codes"][0] if sz["qty"] == 1 else "",
                        "order": "", "customer": " / ".join(sz["customers"]), "codes": sz["codes"]})
    else:
        for p in batch["pieces"]:
            if p["status"] == "cancelled":
                continue
            w, h = sorted((p["width_mm"], p["height_mm"]), reverse=True)
            out.append({"w": w, "h": h, "qty": 1, "label": p["code"], "order": str(p["order_no"]),
                        "customer": p["customer_name"] or "", "codes": [p["code"]]})
        out.sort(key=lambda r: (-r["w"], -r["h"], r["label"]))
    for i, r in enumerate(out, 1):
        r["n"] = i
        r["thickness"] = batch["thickness"]
        r["glass"] = batch["glass_type"]
    return out


def render(template: str, row: dict, s: dict, keys: bool) -> str:
    def sub(m):
        tok = m.group(1)
        if tok == "TAB":
            return "\t"
        if tok == "ENTER":
            return "\r" if keys else "\r\n"
        if tok in ("w", "h"):
            return _num(row[tok], s)
        v = row.get(tok, "")
        return str(v)
    return _TOKEN_RE.sub(sub, template)


def key_codes(batch: dict, s: dict) -> list:
    """QR payloads for the keyboard scanner, each with the rows it types."""
    rs = rows(batch, s)
    n = s["rows_per_qr"]
    out = []
    for i in range(0, len(rs), n):
        chunk = rs[i:i + n]
        out.append({"payload": "".join(render(s["key_row"], r, s, True) for r in chunk),
                    "rows": [{"n": r["n"], "w": r["w"], "h": r["h"], "qty": r["qty"], "label": r["label"],
                              "customer": r["customer"]} for r in chunk]})
    return out


def file_name(batch: dict, s: dict) -> str:
    return "FJ%04d%s" % (batch["batch_no"], s["file_ext"])


def file_bytes(batch: dict, s: dict) -> bytes:
    lines = []
    if s["file_header"]:
        lines.append(render(s["file_header"], {"n": 0, "thickness": batch["thickness"],
                                               "glass": batch["glass_type"]}, s, False).rstrip("\r\n"))
    for r in rows(batch, s):
        lines.append(render(s["file_row"], r, s, False).rstrip("\r\n"))
    text = "\r\n".join(lines) + "\r\n"
    return text.encode(s["file_encoding"], errors="replace")


def write_file(batch: dict, s: dict) -> str:
    folder = s["file_dir"]
    if not folder:
        raise SettingsError("پوشه فایل دستگاه برش در تنظیمات مشخص نشده است")
    if not os.path.isdir(folder):
        raise SettingsError("پوشه پیدا نشد: " + folder)
    path = os.path.join(folder, file_name(batch, s))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(file_bytes(batch, s))
    os.replace(tmp, path)
    return path
