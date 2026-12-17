"""Faraz Jam vision agent: runs on the GPU PC (the RTX 5090 in London).

What it does, in a loop:
1. Asks the factory platform (over the VPN) for the camera list and fetches one small
   snapshot per camera. It never talks to the NVR directly: the NVR password stays in
   the factory, and only small JPEGs cross the internet (about 1-2 Mbit/s for 32 cameras
   every 10 s, well under the factory's upload).
2. Runs a YOLO detector on the GPU: people and vehicles per camera, and whether someone
   is inside each camera's work zone (cutting table, furnace...).
3. Every minute posts a summary per camera to the platform (people, vehicles, % busy).
   The camera screen shows these numbers on each tile, with a 24 h chart per camera.
4. Raises a suggestion (never an action) when people are seen after hours.
5. Optionally saves a frame per camera every N minutes into a dataset folder: these
   are what we label later to train factory-specific models (rack fullness, trucks).

Install on the GPU PC (not in the factory, pip is fine there):
    pip install ultralytics pillow
    (PyTorch with CUDA for the 5090: see https://pytorch.org, "CUDA 12.8" build)

Run:
    copy vision.example.json vision.json   (set platform_url + token)
    python vision_agent.py --once           one round, prints what it sees
    python vision_agent.py                  keep running
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from fjagent.client import Platform, PlatformError  # noqa: E402

PERSON = 0
VEHICLES = {2, 3, 5, 7}   # car, motorcycle, bus, truck (COCO)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def in_poly(x, y, poly) -> bool:
    """Point in polygon, coordinates normalised 0..1."""
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def tehran_hour(t=None) -> float:
    lt = time.gmtime((t or time.time()) + 210 * 60)
    return lt.tm_hour + lt.tm_min / 60.0


def in_quiet_hours(rng) -> bool:
    if not rng:
        return False
    start, end = rng
    h = tehran_hour()
    return start <= h or h < end if start > end else start <= h < end


class Window:
    """Per-camera samples between two posts."""

    def __init__(self):
        self.people, self.vehicles, self.busy = [], [], []

    def add(self, people, vehicles, busy):
        self.people.append(people)
        self.vehicles.append(vehicles)
        self.busy.append(1 if busy else 0)

    def summary(self, ch):
        n = len(self.people)
        return {"ch": ch, "people": max(self.people), "vehicles": max(self.vehicles),
                "busy": round(100.0 * sum(self.busy) / n),
                "data": {"people_avg": round(sum(self.people) / n, 2), "samples": n}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "vision.json"))
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)

    from PIL import Image
    from ultralytics import YOLO

    model = YOLO(cfg.get("model", "yolo11m.pt"))
    conf = float(cfg.get("confidence", 0.35))
    platform = Platform(cfg["platform_url"], cfg["token"])
    interval = float(cfg.get("interval_seconds", 10))
    post_every = float(cfg.get("post_every_seconds", 60))
    zones = {str(k): v for k, v in (cfg.get("zones") or {}).items()}
    quiet = cfg.get("quiet_hours")            # e.g. [22, 6] Tehran time
    ds = cfg.get("dataset") or {}
    ds_dir = os.path.join(HERE, ds.get("dir", "dataset")) if ds.get("every_minutes") else None
    last_saved = {}
    windows = {}
    last_post = time.time()
    pool = ThreadPoolExecutor(int(cfg.get("parallel_fetch", 4)))

    while True:
        t0 = time.time()
        try:
            cams = platform.get("/api/cameras")["channels"]
            only = cfg.get("channels")
            if only:
                cams = [c for c in cams if c["ch"] in only]

            def fetch(c):
                try:
                    return c, platform.get_bytes("/api/cameras/%d/snapshot.jpg" % c["ch"])
                except PlatformError as e:
                    log("camera", c["ch"], "skipped:", e)
                    return c, None

            frames = [(c, b) for c, b in pool.map(fetch, cams) if b]
            images = [Image.open(io.BytesIO(b)).convert("RGB") for _, b in frames]
            results = model.predict(images, conf=conf, classes=[PERSON] + sorted(VEHICLES), verbose=False) if images else []
            alerts = []
            for (c, raw), res in zip(frames, results):
                ch = c["ch"]
                cls = [int(x) for x in res.boxes.cls.tolist()]
                boxes = res.boxes.xyxyn.tolist()
                people = [b for k, b in zip(cls, boxes) if k == PERSON]
                vehicles = sum(1 for k in cls if k in VEHICLES)
                zone = zones.get(str(ch))
                # Feet (bottom centre of the box) inside the work zone = someone working there.
                busy = any(in_poly((b[0] + b[2]) / 2, b[3], zone) for b in people) if zone else bool(people)
                windows.setdefault(ch, Window()).add(len(people), vehicles, busy)
                if people and in_quiet_hours(quiet):
                    alerts.append((ch, c["name"], len(people)))
                if ds_dir and time.time() - last_saved.get(ch, 0) >= ds["every_minutes"] * 60:
                    d = os.path.join(ds_dir, "ch%02d" % ch)
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, time.strftime("%Y%m%d-%H%M%S") + ".jpg"), "wb") as fh:
                        fh.write(raw)
                    last_saved[ch] = time.time()
                if args.once:
                    log("ch %2d %-20s people=%d vehicles=%d busy=%s" % (ch, c["name"], len(people), vehicles, busy))

            for ch, name, n in alerts:
                hour_key = time.strftime("%Y%m%d%H", time.gmtime(time.time() + 210 * 60))
                platform.suggest("camera", "حضور %d نفر خارج از ساعت کاری در دوربین «%s»" % (n, name),
                                 "عامل تصویر در ساعت غیرکاری کسی را دید. لطفاً تصویر دوربین را نگاه کنید.",
                                 payload={"ch": ch, "people": n}, priority=2, dedupe_key="after-hours-%d-%s" % (ch, hour_key))

            if args.once or time.time() - last_post >= post_every:
                items = [w.summary(ch) for ch, w in windows.items() if w.people]
                if items:
                    platform.post("/api/cameras/observations", {"items": items})
                    log("posted %d cameras (%d frames this round)" % (len(items), len(frames)))
                windows.clear()
                last_post = time.time()
        except PlatformError as e:
            log("platform:", e)
        except Exception as e:  # keep running whatever happens; this runs unattended
            log("error:", repr(e))
        if args.once:
            return
        time.sleep(max(0.5, interval - (time.time() - t0)))


if __name__ == "__main__":
    main()
