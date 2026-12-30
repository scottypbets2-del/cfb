"""Print 1st-half closers from The Odds API (historical) for the CFB bowl games missing one (used by tools/h2_replay.py)."""
import os, sys, json, datetime as dt, urllib.request
os.environ.setdefault("SPORT", "cfb")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system"))
import h2plays as H
K = os.environ["THEODDSAPI_KEY"].strip(); B = "https://api.the-odds-api.com/v4"
want = [("Oklahoma St", "Clemson"), ("Minnesota", "UCF"), ("Marshall", "C Michigan"), ("Illinois", "North Carolina")]
get = lambda u: json.load(urllib.request.urlopen(u, timeout=60))
for e in json.load(open(os.path.join(H.ROOT, "data", "history", "cfb_2026.json"))):
    if e["date"] < "2026-12-23": continue
    c = {x["ha"]: x for x in e["comps"]}
    if "home" not in c or (c["away"]["short"], c["home"]["short"]) not in want: continue
    ko = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
    when = (ko - dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    evs = get(f"{B}/historical/sports/{H.SPORT_KEY}/events?apiKey={K}&date={when}").get("data") or []
    o = lambda x: {"id": x["id"], "name": x["name"], "short": x["short"], "loc": x["loc"], "nick": x["nick"], "abbr": x["abbr"]}
    best = max(((min(H.b.sim(v["away_team"], o(c["away"])), H.b.sim(v["home_team"], o(c["home"]))),
                 max(min(H.b.sim(v["away_team"], o(c["home"])), H.b.sim(v["home_team"], o(c["away"]))), 0), v) for v in evs),
               key=lambda t: max(t[0], t[1]), default=None)
    if not best or max(best[0], best[1]) < 0.72: print("HC", json.dumps({"id": e["id"], "line": None, "why": "no event"})); continue
    ev = best[2]; flip = best[1] > best[0]
    t = (min(dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")), ko) - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = get(f"{B}/historical/sports/{H.SPORT_KEY}/events/{ev['id']}/odds?apiKey={K}&date={t}&bookmakers={','.join(H.H1_ORDER)}"
            f"&markets=spreads_h1,totals_h1&oddsFormat=american").get("data") or {}
    bk = {x["key"]: x for x in d.get("bookmakers") or []}
    line = None
    for name in H.H1_ORDER:
        x = bk.get(name)
        if not x: continue
        m = {mm["key"]: mm for mm in x["markets"]}
        sp = next((q["point"] for q in (m.get("spreads_h1") or {}).get("outcomes", []) if q["name"] == ev["away_team"]), None)
        tot = next((q["point"] for q in (m.get("totals_h1") or {}).get("outcomes", []) if q["name"] == "Over"), None)
        if sp is not None or tot is not None:
            line = {"away": ev["away_team"], "home": ev["home_team"], "kickoff": ev["commence_time"], "spread_away": sp, "total": tot, "book": name}; break
    print("HC", json.dumps({"id": e["id"], "game": c["away"]["short"] + " @ " + c["home"]["short"], "flip": flip, "line": line}))
