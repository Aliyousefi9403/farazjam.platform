#!/usr/bin/env python3
"""Faraz Jam - type a cutting batch into Opty-Way from a Mac (through AnyDesk). No scanner needed.

Open the cutting PC in AnyDesk, click Opty-Way's first field, and this presses exactly the keys a
USB scanner would (values + Tab/Enter). Nothing is installed on the cutting PC.

    python3 tools/type_to_optyway_mac.py --test
    python3 tools/type_to_optyway_mac.py --batch 12 --key fjk_... [--server http://192.168.1.23:8000]

macOS asks once to allow Terminal to control the computer:
System Settings > Privacy & Security > Accessibility > turn on Terminal.
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request

KEY_TAB, KEY_RETURN = 48, 36


def fetch(server, batch, key):
    req = urllib.request.Request("%s/api/cutting/batches/%d/optyway" % (server.rstrip("/"), batch),
                                 headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def actions(payload):
    """Split a payload into ('text', s) and ('key', code) steps."""
    out, buf = [], ""
    for ch in payload:
        if ch in "\t\r":
            if buf:
                out.append(("text", buf))
                buf = ""
            out.append(("key", KEY_TAB if ch == "\t" else KEY_RETURN))
        elif ch != "\n":
            buf += ch
    if buf:
        out.append(("text", buf))
    return out


def osa(script):
    subprocess.run(["osascript", "-e", script], check=True)


def type_payload(payload, char_delay):
    for kind, val in actions(payload):
        if kind == "key":
            osa('tell application "System Events" to key code %d' % val)
            time.sleep(0.15)
        else:
            for ch in val:  # one character at a time so AnyDesk never drops keys
                osa('tell application "System Events" to keystroke "%s"' % ch.replace("\\", "\\\\").replace('"', '\\"'))
                time.sleep(char_delay)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="type one test row: 1250 Tab 800 Tab 1 Tab TEST-01 Enter")
    ap.add_argument("--batch", type=int)
    ap.add_argument("--key")
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--start-delay", type=int, default=8)
    ap.add_argument("--char-delay", type=float, default=0.04)
    ap.add_argument("--row-delay", type=float, default=0.8)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.test:
        rows = [("1250\t800\t1\tTEST-01\r", "TEST 1250 x 800")]
    else:
        if not a.batch or not a.key:
            sys.exit("Use --test, or --batch <number> --key <fjk_... key from Settings>")
        r = fetch(a.server, a.batch, a.key)
        rows = [(c["payload"], " | ".join("%s x %s %s" % (x["w"], x["h"], x["label"]) for x in c["rows"]))
                for c in r["codes"]]
        print("Batch %s: %s mm - %d code(s)" % (r["batch_no"], r["thickness"], len(rows)))
    for _, text in rows:
        print("  " + text)
    if a.dry_run:
        for p, _ in rows:
            print(actions(p))
        return
    print("\nClick Opty-Way's first field in the AnyDesk window now. Typing starts in %d seconds..." % a.start_delay)
    for i in range(a.start_delay, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)
    print()
    for n, (p, text) in enumerate(rows, 1):
        type_payload(p, a.char_delay)
        print("typed %d/%d: %s" % (n, len(rows), text))
        time.sleep(a.row_delay)
    print("Done. Check the rows in Opty-Way against the paper slip.")


if __name__ == "__main__":
    main()
