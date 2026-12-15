"""The agents. Each one: read the snapshot -> analyse -> post suggestions (drafts) for a person to approve.

Rules for every agent (keep them):
* Read-only. Agents never create/change orders, never message customers, never touch money.
* Output = suggestions in Persian, short and actionable, each with a dedupe_key so reruns don't spam.
* Work without the LLM (rule-based) and get better with it.
"""
from __future__ import annotations

import json
from datetime import datetime

SYSTEM_FA = ("تو دستیار تحلیل‌گر کارخانه شیشه سکوریت فرازجام در تهران هستی. فارسی ساده و کوتاه بنویس. "
             "فقط پیشنهاد بده؛ هیچ کاری را خودت انجام نمی‌دهی. اعداد را از داده‌ها بردار و چیزی از خودت نساز.")


def _week() -> str:
    return datetime.utcnow().strftime("%Y-%W")


def _day() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d")


class Agent:
    name = "agent"

    def __init__(self, platform, llm=None):
        self.platform = platform
        self.llm = llm

    def run(self, snap: dict) -> int:
        raise NotImplementedError

    def post(self, kind, title, body="", payload=None, priority=0, key=None) -> int:
        r = self.platform.suggest(kind, "[%s] %s" % (self.name, title), body, payload, priority, key)
        return 0 if r.get("duplicate") else 1


class ProductionAgent(Agent):
    """Cutting plan and waste: which glass to cut first, what to combine, what to wait for."""
    name = "تولید"

    def run(self, snap):
        ins = snap["insights"]
        groups = ins["queue_yield"]
        if not groups:
            return 0
        plan_lines = []
        for g in sorted(groups, key=lambda g: (-g["urgent"], g["earliest_due"] or "9999", -g["yield_pct"])):
            act = "الان برش بزنید" if (g["urgent"] or g["yield_pct"] >= 60) else "اگر تحویل اجازه می‌دهد صبر کنید تا پرتر شود"
            plan_lines.append("• %d میل %s: %d قطعه، %d شیت، بازده %s٪ — %s" % (
                g["thickness"], g["glass_type"], g["count"], g["sheets"], g["yield_pct"], act))
        body = "\n".join(plan_lines)
        if self.llm:
            data = {"queue": groups, "at_risk_orders": [o for o in ins["forecast"] if o["at_risk"]][:10],
                    "stage_hours": ins["stage_hours"], "offcuts": len(snap.get("offcuts", []))}
            text = self.llm.chat(SYSTEM_FA, "داده‌های صف برش و پیش‌بینی سفارش‌ها:\n" + json.dumps(data, ensure_ascii=False) +
                                 "\n\nیک برنامه برش برای شیفت بعد بنویس (حداکثر ۸ خط): ترتیب شیشه‌ها، چه چیزی را با هم بزنیم تا ضایعات کم شود، "
                                 "و کدام سفارش‌ها برای جلوگیری از دیرکرد اولویت دارند.")
            if text:
                body = text.strip() + "\n\n— داده خام —\n" + body
        return self.post("production_plan", "برنامه پیشنهادی برش برای شیفت بعد", body, None, 1, "prodplan:" + _day())


class SalesAgent(Agent):
    """Customers: draft follow-up messages (never sent automatically)."""
    name = "فروش"

    def run(self, snap):
        made = 0
        cust = snap["insights"]["customers"]
        for c in cust["dormant"][:5]:
            draft = ("سلام %s عزیز، وقت بخیر. از کارخانه شیشه سکوریت فرازجام تماس می‌گیریم. مدتی است افتخار همکاری نداشتیم؛ "
                     "اگر پروژه جدیدی دارید خوشحال می‌شویم قیمت و زمان تحویل را برایتان بفرستیم." % c["name"])
            if self.llm:
                t = self.llm.chat(SYSTEM_FA, "یک پیام کوتاه، محترمانه و غیرتبلیغاتی (حداکثر ۳ جمله) برای مشتری قدیمی بنویس. "
                                             "نام: %s. تعداد سفارش‌های قبلی: %d. آخرین سفارش: %d روز پیش. متراژ: %s متر مربع." % (
                                                 c["name"], c["orders"], c["days_since"], c["m2"]))
                if t:
                    draft = t.strip()
            made += self.post("customer_followup", "پیش‌نویس پیام پیگیری برای %s" % c["name"],
                              "پیش‌نویس (پس از تأیید، خودتان بفرستید):\n\n" + draft + ("\n\nتلفن: " + c["phone"] if c.get("phone") else ""),
                              {"customer_id": c["id"]}, 0, "sales:dormant:%d:%s" % (c["id"], _week()))
        for o in [o for o in snap["insights"]["forecast"] if o["at_risk"]][:5]:
            draft = ("سلام، وقت بخیر. درباره سفارش شماره %d: برای حفظ کیفیت، آماده شدن آن حدود %d روز دیرتر از تاریخ قبلی خواهد بود. "
                     "عذرخواهی می‌کنیم؛ به محض آماده شدن خبر می‌دهیم." % (o["order_no"], o["days_late"]))
            made += self.post("customer_delay_notice", "پیش‌نویس اطلاع تأخیر به %s (سفارش %d)" % (o["customer_name"], o["order_no"]),
                              "پیش‌نویس (اول ببینید با اولویت‌دادن می‌شود به موقع رساند یا نه):\n\n" + draft,
                              {"order_id": o["order_id"]}, 1, "sales:delay:%d:%s" % (o["order_id"], o["eta_date"]))
        return made


class FinanceAgent(Agent):
    """Money view from production data. Sepidar (read-only) will be added later; never moves money."""
    name = "مالی"

    def run(self, snap):
        orders = snap["open_orders"]
        ready = [o for o in orders if o["state"] == "ready"]
        if not ready:
            return 0
        m2 = sum(o["m2"] for o in ready)
        body = ("%d سفارش (%s متر مربع) آماده تحویل است. شیشه آماده = پولِ وصول‌نشده. "
                "پیشنهاد: هماهنگی تحویل و صدور فاکتور/دریافت چک برای این‌ها:\n" % (len(ready), round(m2, 1)) +
                "\n".join("• سفارش %d — %s — %s م²" % (o["order_no"], o["customer_name"], o["m2"]) for o in ready[:15]))
        return self.post("cash_collection", "%s متر مربع شیشه آماده منتظر تحویل و وصول" % round(m2, 1), body, None, 1,
                         "fin:ready:" + _day())


class MarketingAgent(Agent):
    """Weekly content ideas from real production numbers (camera highlights come later)."""
    name = "بازاریابی"

    def run(self, snap):
        d = snap["dashboard"]
        week_m2 = sum(x["m2"] for x in d["daily"])
        ideas = [
            "پست «این هفته در فرازجام»: %s متر مربع شیشه برش خورد و سکوریت شد — ویدیو کوتاه از خروج شیشه از کوره." % round(week_m2),
            "ریل ۱۵ ثانیه‌ای: از جامبو شیت تا شیشه سکوریت آماده (برش ← سنگ‌زنی ← کوره ← بسته‌بندی).",
            "پست اعتماد: کنترل کیفیت — هر قطعه QR دارد و مسیر تولیدش ثبت می‌شود.",
        ]
        body = "\n".join("• " + i for i in ideas)
        if self.llm:
            t = self.llm.chat(SYSTEM_FA, "برای اینستاگرام یک کارخانه شیشه سکوریت، ۳ ایده محتوای این هفته بنویس بر اساس این آمار: " +
                              json.dumps({"week_m2": week_m2, "daily": d["daily"], "breakage_rate": d["breakage_week"]["rate_pct"]},
                                         ensure_ascii=False) + ". هر ایده یک خط. بدون اغراق و بدون ادعای ساختگی.")
            if t:
                body = t.strip()
        return self.post("marketing_ideas", "ایده‌های محتوای این هفته", body, None, 0, "mkt:" + _week())


ALL = {"production": ProductionAgent, "sales": SalesAgent, "finance": FinanceAgent, "marketing": MarketingAgent}
