"""Turn the live 1st-half snapshots of basketball games (probe/live_h1/<day>.json) into closing lines
for the team pages: data/lines/h1_live_cbb.json, keyed by ESPN event id.
Closer = last snapshot taken before tip-off. Book order BetOnline, BetUS, Bovada; spread and total from the same book."""
import json, os, glob, sys, datetime as dt
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("THEODDSAPI_KEY", "x")
from cbb_api_fill import sim

LG = os.environ.get("LEAGUE", "cbb")                # LEAGUE=nba: the same for the NBA
ORDER = ["betonlineag", "betus", "pinnacle"] if LG == "cfb" else ["betonlineag", "betus", "bovada"]   # football: same order as its 1st Half System
OUT = os.path.join(ROOT, "data", "lines", f"h1_live_{LG}.json")
out = json.load(open(OUT)) if os.path.exists(OUT) else {}

hist = {}
for f in glob.glob(os.path.join(ROOT, "data", "history", f"{LG}_20*.json")):
    d = json.load(open(f))
    for e in (d["games"] if isinstance(d, dict) else d):
        if len(e["comps"]) == 2:
            hist[e["id"]] = e
recent = [e for e in hist.values() if e["date"] and e["date"] >= (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(days=10)).isoformat()]

n = 0
for f in sorted(glob.glob(os.path.join(ROOT, "probe", "live_h1", "20*.json")))[-7:]:
    for g in json.load(open(f)).values():
        if g.get("sport") != {"nba": "basketball_nba", "cfb": "americanfootball_ncaaf"}.get(LG, "basketball_ncaab"):
            continue
        pre = [s for s in g["snaps"] if s["mins_to_ko"] >= -1]
        close = None
        for s in reversed(pre):
            for bk in ORDER:
                r = s["books"].get(bk) or {}
                sp = (r.get("spread") or {}).get(g["away"], [None])[0]
                tot = (r.get("total") or {}).get("Over", [None])[0]
                if sp is not None and tot is not None:
                    close = (bk, sp, tot); break
            if close: break
        if not close:
            continue
        ko = dt.datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
        best, sc, away_c = None, 0, None
        for e in recent:
            t = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            if abs((t - ko).total_seconds()) > 4 * 3600:
                continue
            c0, c1 = e["comps"]
            for a, h in ((c0, c1), (c1, c0)):
                s_ = min(sim(g["away"], a), sim(g["home"], h))
                if s_ > sc:
                    best, sc, away_c = e, s_, a
        if not best or sc < 0.6:
            continue
        home_c = [c for c in best["comps"] if c is not away_c][0]
        bk, sp, tot = close
        if LG == "cfb" and best["id"] in out:      # football: keep what the halftime check already saved
            continue
        out[best["id"]] = {"status": "ok", "h1_book": bk, "h1_total": tot,
                           "teams": {away_c["id"]: {"h1_spread": sp}, home_c["id"]: {"h1_spread": -sp}}}
        n += 1
json.dump(out, open(OUT, "w"), separators=(",", ":"))
print(f"basketball 1st-half closers: {n} from recent snapshots, {len(out)} saved in total")
