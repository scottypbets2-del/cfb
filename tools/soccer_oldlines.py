#!/usr/bin/env python3
"""Older free odds files from football-data.co.uk (results + pre-match handicap/total odds), for out-of-sample checks.
Writes data/lines/soccer_old/<code>_<season>.csv. No API key, no credits."""
import os, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "lines", "soccer_old"); os.makedirs(OUT, exist_ok=True)
CODES = ["E0", "F1", "D1", "I1", "N1", "SP1"]
SEASONS = sys.argv[1:] or ["0910", "1011", "1112", "1213", "1314", "1415", "1516", "1617", "1718", "1819"]
ok = bad = 0
for s in SEASONS:
    for c in CODES:
        f = os.path.join(OUT, f"{c}_{s}.csv")
        if os.path.exists(f) and os.path.getsize(f) > 5000: ok += 1; continue
        for attempt in range(3):
            try:
                req = urllib.request.Request(f"https://www.football-data.co.uk/mmz4281/{s}/{c}.csv", headers={"User-Agent": "Mozilla/5.0"})
                b = urllib.request.urlopen(req, timeout=40).read()
                if len(b) < 5000: raise ValueError("short file")
                open(f, "wb").write(b); ok += 1; break
            except Exception as e:
                if attempt == 2: bad += 1; print("FAILED", c, s, e)
                time.sleep(3)
        time.sleep(0.5)
print("files ok", ok, "failed", bad)
