"""Configuration.

Values are read from ``config.json`` next to ``run.py`` (optional). Anything not
set there falls back to DEFAULTS. Keep this file free of secrets: the config is
shown (read-only) on the admin settings page.
"""
from __future__ import annotations

import json
import logging
import os

log = logging.getLogger("fj.config")

DEFAULTS = {
    # Network
    "host": "0.0.0.0",
    "port": 8000,
    # Where the database, backups and logs live (relative to the project folder)
    "data_dir": "data",
    "backup_dir": "data/backups",
    "log_dir": "data/logs",
    # Shown in the app header and on printouts
    "company_name": "فرازجام",
    # Iran Standard Time is UTC+3:30 (no daylight saving since 2022)
    "tz_offset_minutes": 210,
    # What the QR code on a label holds:
    #   "code" -> a short code like 1-245 (works with any USB/Bluetooth scanner)
    #   "url"  -> public_base_url + "/#/s/1-245" (phone camera opens the app directly)
    "qr_mode": "code",
    "public_base_url": "",
    # Jumbo sheet used for the cutting estimate (mm)
    "sheet_width_mm": 3210,
    "sheet_height_mm": 2250,
    "sheet_trim_mm": 10,
    "kerf_mm": 0,
    # Label size for the label printer (mm)
    "label_width_mm": 60,
    "label_height_mm": 40,
    # Automatic backups
    "backup_interval_hours": 6,
    "backup_keep": 60,
    # Login sessions
    "session_days": 30,
    # First order number
    "order_no_start": 1001,
    # Glass weight used for truck loading (kg per m² per mm of thickness)
    "glass_kg_per_m2_mm": 2.5,
    # Wi-Fi scanners in "TCP client" mode connect to this port (0 = off). HTTP scanners use the main port.
    "scanner_tcp_port": 9200,
    # Where tools/sepidar-finance.ps1 writes its read-only CSV export (checked every 10 minutes; "" = off)
    "finance_dir": "\\\\192.168.1.150\\Salon\\FJ-Finance",
}


class Config:
    """Attribute access over a dict of settings."""

    def __init__(self, values: dict, root: str):
        self._values = dict(values)
        self.root = root

    def __getattr__(self, name):
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(name)

    def get(self, name, default=None):
        return self._values.get(name, default)

    def path(self, name: str) -> str:
        """Resolve a directory setting relative to the project root."""
        value = self._values[name]
        if os.path.isabs(value):
            return value
        return os.path.join(self.root, value)

    def public(self) -> dict:
        """Settings the browser is allowed to see."""
        keys = (
            "company_name", "tz_offset_minutes", "qr_mode", "public_base_url",
            "sheet_width_mm", "sheet_height_mm", "label_width_mm",
            "label_height_mm", "glass_kg_per_m2_mm",
        )
        return {k: self._values[k] for k in keys}

    def as_dict(self) -> dict:
        return dict(self._values)


def load_config(root: str, path: str | None = None, overrides: dict | None = None) -> Config:
    values = dict(DEFAULTS)
    cfg_path = path or os.path.join(root, "config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            unknown = set(loaded) - set(DEFAULTS)
            if unknown:
                log.warning("Unknown config keys ignored: %s", ", ".join(sorted(unknown)))
            for key in DEFAULTS:
                if key in loaded:
                    values[key] = loaded[key]
        except (OSError, ValueError) as exc:
            # A broken config file must never stop the factory: log and use defaults.
            log.error("Could not read %s (%s); using defaults", cfg_path, exc)
    if overrides:
        values.update({k: v for k, v in overrides.items() if v is not None})
    return Config(values, root)
