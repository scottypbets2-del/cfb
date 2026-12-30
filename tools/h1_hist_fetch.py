"""Print 1st-half closers from The Odds API for the CFB bowl games missing one (used by tools/h2_replay.py)."""
import os, sys, json, glob, datetime as dt
os.environ.setdefault("SPORT", "cfb")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system"))
import h2plays as H
want = [("Oklahoma St", "Clemson"), ("Minnesota", "UCF"), ("Marshall", "C Michigan"), ("Illinois", "North Carolina")]
hist = json.load(open(os.path.join(H.ROOT, "data", "history", "cfb_2026.json")))
for e in hist:
    if e["date"] < "2026-12-23": continue
    c = {x["ha"]: x for x in e["comps"]}
    if "home" not in c: continue
    if (c["away"]["short"], c["home"]["short"]) in want:
        o = lambda x: {"id": x["id"], "name": x["name"], "short": x["short"], "loc": x["loc"], "nick": x["nick"], "abbr": x["abbr"]}
        r = H.historical_closer(o(c["away"]), o(c["home"]), dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")))
        print("HC", json.dumps({"id": e["id"], "game": c["away"]["short"] + " @ " + c["home"]["short"], "line": r}))
