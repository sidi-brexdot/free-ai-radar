#!/usr/bin/env python3
"""Append reported items to the radar ledger so later runs do not repeat them.

Usage: python3 mark_seen.py --seen radar/seen.json --items items.json
items.json: [{"url": "...", "title": "...", "category": "..."}]
"""
import argparse
import json
import os
import re
import time


def norm(u):
    u = str(u).strip()
    u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I)
    u = re.sub(r"[?&](utm_[^=&]+|ref|fbclid|gclid)=[^&#]*", "", u)
    u = re.sub(r"\.html?$", "", u)
    return u.lower().rstrip("/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seen", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen.json"))
    ap.add_argument("--items", required=True)
    a = ap.parse_args()
    ledger = []
    if os.path.exists(a.seen):
        try:
            ledger = json.load(open(a.seen))
        except Exception:
            ledger = []
    known = {e["key"]: e for e in ledger if isinstance(e, dict) and e.get("key")}
    today = time.strftime("%Y-%m-%d")
    added = 0
    for it in json.load(open(a.items)):
        url = it.get("url")
        if not url:
            continue
        k = norm(url)
        if k in known:
            known[k]["last_seen"] = today
            continue
        rec = {"key": k, "url": url, "title": it.get("title", ""), "category": it.get("category", ""),
               "first_seen": today, "last_seen": today}
        known[k] = rec
        ledger.append(rec)
        added += 1
    json.dump(ledger, open(a.seen, "w"), ensure_ascii=False, indent=1)
    print(f"[mark_seen] +{added} new, total {len(ledger)}")


if __name__ == "__main__":
    main()
