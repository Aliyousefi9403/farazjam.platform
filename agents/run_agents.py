"""Run the Faraz Jam agents against the platform.

    python run_agents.py --once                 run every agent once
    python run_agents.py                        keep running (every 30 min by default)

Config: agents.json next to this file (copy agents.example.json). Standard library only, Python 3.8+.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from fjagent.agents import ALL  # noqa: E402
from fjagent.client import Platform, PlatformError  # noqa: E402
from fjagent.llm import LocalLLM  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "agents.json"))
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--only", help="comma list: production,sales,finance,marketing")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    platform = Platform(cfg["platform_url"], cfg["token"])
    llm = None
    if cfg.get("llm", {}).get("enabled"):
        llm = LocalLLM(cfg["llm"].get("url", "http://localhost:11434"), cfg["llm"].get("model", "qwen2.5:14b"))
        if not llm.available():
            print("! LLM not available (is Ollama running and the model pulled?) - using rule-based output")
            llm = None
    names = (args.only or ",".join(cfg.get("agents", list(ALL)))).split(",")
    interval = int(cfg.get("interval_minutes", 30)) * 60
    while True:
        try:
            snap = platform.snapshot()
            for n in names:
                try:
                    made = ALL[n.strip()](platform, llm).run(snap)
                    print("%s  %-11s %d new suggestion(s)" % (time.strftime("%H:%M"), n, made))
                except Exception:
                    traceback.print_exc()
        except PlatformError as e:
            print("! " + str(e))
        if args.once:
            break
        time.sleep(interval)


if __name__ == "__main__":
    main()
