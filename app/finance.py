"""Sales figures read from Sepidar (read-only), for the managers' finance page.

``tools/sepidar-finance.ps1`` (on the Sepidar server, by hand or every hour) exports
invoices, invoice lines and customer balances to CSV files in a shared folder. This
module imports those files (from the folder by itself, or uploaded in Settings) and
summarises them. Nothing is ever written to Sepidar. Amounts are stored in rial, as
Sepidar keeps them; the page shows toman.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("faraz.finance")

KINDS = ("invoices", "items", "parties")
FILE_RE = re.compile(r"^sepidar-(invoices|items|parties)-([A-Za-z0-9_]+)\.csv$", re.I)
JMONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


class FinanceError(ValueError):
    pass


# --------------------------------------------------------------------------- #
# Jalali calendar (for monthly buckets)
# --------------------------------------------------------------------------- #

def g2j(gy: int, gm: int, gd: int) -> tuple:
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jmonth_key(iso: str) -> str:
    y, m, d = (int(x) for x in iso[:10].split("-"))
    jy, jm, _ = g2j(y, m, d)
    return "%04d-%02d" % (jy, jm)


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #

def _num(v) -> float:
    v = (v or "").strip().replace(",", "")
    try:
        return float(v)
    except ValueError:
        return 0.0


def _date(v) -> str | None:
    v = (v or "").strip()[:10]
    return v if re.match(r"^\d{4}-\d\d-\d\d$", v) else None


def import_text(conn, name: str, text: str) -> dict:
    m = FILE_RE.match(os.path.basename(name or ""))
    if not m:
        raise FinanceError("نام فایل باید مثل sepidar-invoices-Sepidar01.csv باشد")
    kind, src = m.group(1).lower(), m.group(2)
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    n = 0
    if kind == "invoices":
        conn.execute("DELETE FROM fin_invoices WHERE src = ?", (src,))
        for r in rows:
            d = _date(r.get("date"))
            if not d or not (r.get("number") or "").strip().isdigit():
                continue
            conn.execute("INSERT OR REPLACE INTO fin_invoices(src, number, date, party_code, party_name, net, state) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (src, int(r["number"]), d, (r.get("code") or "").strip(), (r.get("name") or "").strip(),
                          _num(r.get("net")), int(_num(r.get("state")))))
            n += 1
    elif kind == "items":
        conn.execute("DELETE FROM fin_items WHERE src = ?", (src,))
        for r in rows:
            d = _date(r.get("date"))
            if not d:
                continue
            conn.execute("INSERT INTO fin_items(src, number, date, item, qty, net) VALUES (?, ?, ?, ?, ?, ?)",
                         (src, int(_num(r.get("number"))), d, (r.get("item") or "—").strip()[:120],
                          _num(r.get("qty")), _num(r.get("net"))))
            n += 1
    else:
        conn.execute("DELETE FROM fin_parties WHERE src = ?", (src,))
        for r in rows:
            name = (r.get("name") or "").strip()
            if not name:
                continue
            conn.execute("INSERT OR REPLACE INTO fin_parties(src, code, name, remaining) VALUES (?, ?, ?, ?)",
                         (src, (r.get("code") or "").strip(), name, _num(r.get("remaining"))))
            n += 1
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                 ("finance_import_" + kind + "_" + src, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
    return {"kind": kind, "src": src, "rows": n}


def import_folder(db, folder: str, seen: dict) -> list:
    """Import files from the shared folder that changed since last time (``seen`` = name -> mtime)."""
    if not folder or not os.path.isdir(folder):
        return []
    done = []
    for name in sorted(os.listdir(folder)):
        if not FILE_RE.match(name):
            continue
        path = os.path.join(folder, name)
        try:
            mtime = os.path.getmtime(path)
            if seen.get(name) == mtime:
                continue
            with open(path, "r", encoding="utf-8-sig") as fh:
                text = fh.read()
            with db.write() as conn:
                done.append(import_text(conn, name, text))
            seen[name] = mtime
        except Exception as exc:  # a half-written file or a share hiccup: try next round
            log.warning("finance import %s: %s", name, exc)
    return done


# --------------------------------------------------------------------------- #
# Summary
# --------------------------------------------------------------------------- #

def _jmonth_label(key: str) -> str:
    y, m = key.split("-")
    return "%s %s" % (JMONTHS[int(m) - 1], y)


def summary(conn, cfg) -> dict:
    n_inv = conn.execute("SELECT COUNT(*) FROM fin_invoices").fetchone()[0]
    imported = {r["key"][len("finance_import_"):]: r["value"] for r in conn.execute(
        "SELECT key, value FROM meta WHERE key LIKE 'finance_import_%'")}
    if not n_inv:
        return {"empty": True, "imported": imported}
    local_today = (datetime.now(timezone.utc) + timedelta(minutes=cfg.tz_offset_minutes)).date()
    since = (local_today - timedelta(days=400)).isoformat()
    rows = conn.execute("SELECT date, net, party_name, party_code FROM fin_invoices WHERE date >= ?", (since,)).fetchall()
    months = {}
    for r in rows:
        k = jmonth_key(r["date"])
        mm = months.setdefault(k, {"key": k, "sales": 0.0, "invoices": 0, "customers": set()})
        mm["sales"] += r["net"]
        mm["invoices"] += 1
        mm["customers"].add(r["party_code"] or r["party_name"])
    cur_key = jmonth_key(local_today.isoformat())
    keys = sorted(months)[-13:]
    month_list = [{"key": k, "label": _jmonth_label(k), "sales": round(months[k]["sales"]), "invoices": months[k]["invoices"],
                   "customers": len(months[k]["customers"])} for k in keys]
    jy, jm = (int(x) for x in cur_key.split("-"))
    prev_key = "%04d-%02d" % ((jy, jm - 1) if jm > 1 else (jy - 1, 12))
    ly_key = "%04d-%02d" % (jy - 1, jm)

    def msum(k):
        return round(months[k]["sales"]) if k in months else 0

    # Same point of last month, to compare a month that is still running fairly.
    jd = g2j(local_today.year, local_today.month, local_today.day)[2]
    month_to_date_prev = 0.0
    for r in rows:
        if jmonth_key(r["date"]) == prev_key:
            y, m, d = (int(x) for x in r["date"].split("-"))
            if g2j(y, m, d)[2] <= jd:
                month_to_date_prev += r["net"]
    ytd = sum(v["sales"] for k, v in months.items() if k.startswith("%04d-" % jy))
    ytd_ly = 0.0
    for r in conn.execute("SELECT date, net FROM fin_invoices WHERE date >= ? AND date <= ?",
                          ((local_today - timedelta(days=740)).isoformat(), (local_today - timedelta(days=365)).isoformat())):
        if jmonth_key(r["date"]).startswith("%04d-" % (jy - 1)):
            ytd_ly += r["net"]
    d365 = (local_today - timedelta(days=365)).isoformat()
    d90 = (local_today - timedelta(days=90)).isoformat()
    top_customers = [dict(r) for r in conn.execute(
        "SELECT party_name AS name, party_code AS code, SUM(net) AS sales, COUNT(*) AS invoices, MAX(date) AS last "
        "FROM fin_invoices WHERE date >= ? GROUP BY party_code, party_name ORDER BY sales DESC LIMIT 12", (d365,))]
    total_365 = conn.execute("SELECT COALESCE(SUM(net), 0), COUNT(*) FROM fin_invoices WHERE date >= ?", (d365,)).fetchone()
    for c in top_customers:
        c["share"] = round(100.0 * c["sales"] / total_365[0], 1) if total_365[0] else 0
        c["sales"] = round(c["sales"])
    # Good customers who stopped buying: bought 3+ times in the year before, nothing in 90 days.
    sleeping = [dict(r) for r in conn.execute(
        "SELECT party_name AS name, party_code AS code, SUM(net) AS sales, COUNT(*) AS invoices, MAX(date) AS last "
        "FROM fin_invoices WHERE date >= ? GROUP BY party_code, party_name HAVING COUNT(*) >= 3 AND MAX(date) < ? "
        "ORDER BY sales DESC LIMIT 10", (d365, d90))]
    for c in sleeping:
        c["sales"] = round(c["sales"])
    top_items = [dict(r) for r in conn.execute(
        "SELECT item, SUM(qty) AS qty, SUM(net) AS sales FROM fin_items WHERE date >= ? GROUP BY item "
        "ORDER BY sales DESC LIMIT 10", (d365,))]
    for it in top_items:
        it["sales"] = round(it["sales"])
        it["qty"] = round(it["qty"] or 0, 1)
    receivables = [dict(r) for r in conn.execute(
        "SELECT name, code, SUM(remaining) AS remaining FROM fin_parties GROUP BY code, name HAVING SUM(remaining) > 0 "
        "ORDER BY remaining DESC LIMIT 15")]
    total_recv = conn.execute("SELECT COALESCE(SUM(remaining), 0) FROM fin_parties WHERE remaining > 0").fetchone()[0]
    last_inv = conn.execute("SELECT MAX(date) FROM fin_invoices").fetchone()[0]
    return {
        "empty": False, "imported": imported, "last_invoice_date": last_inv,
        "kpi": {
            "this_month": msum(cur_key), "this_month_label": _jmonth_label(cur_key),
            "prev_month": msum(prev_key), "prev_month_to_date": round(month_to_date_prev),
            "same_month_last_year": msum(ly_key),
            "ytd": round(ytd), "ytd_last_year_same_period": round(ytd_ly), "year": jy,
            "sales_365": round(total_365[0]), "invoices_365": total_365[1],
            "avg_invoice_365": round(total_365[0] / total_365[1]) if total_365[1] else 0,
            "receivables": round(total_recv),
            "active_customers_90": conn.execute("SELECT COUNT(DISTINCT COALESCE(NULLIF(party_code, ''), party_name)) "
                                                "FROM fin_invoices WHERE date >= ?", (d90,)).fetchone()[0],
        },
        "months": month_list, "top_customers": top_customers, "sleeping_customers": sleeping,
        "top_items": top_items, "receivables": receivables,
    }
