"""Add the CFB 2nd Half System plays missed while h2plays.py was crashing (Dec 23-30 2026).
Uses exactly the live rules: halftime score from the linescore, the 1st-half line saved before kickoff (probe/live_h1),
the system table and team 2H records as they stood before that game. Each play is marked added_late.
Usage: SPORT=cfb python tools/h2_replay.py 2026-12-23T23:00Z 2026-12-30T15:00Z"""
import os, sys, json, glob, datetime as dt
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "system"))
import h2plays as H

lo, hi = sys.argv[1], sys.argv[2]
NOTE = "Added after a system outage (the 2nd Half System was down Dec 23-30); not sent as an alert"
store = json.load(open(H.PLAYS))
seen = {(p["id"], p["market"]) for p in store["plays"]}
G = H.site_games()
closers = []
for f in sorted(glob.glob(os.path.join(H.ROOT, "probe", "live_h1", "20*.json"))):
    if f[-15:-5] < lo[:10] or f[-15:-5] > hi[:10]: continue
    for g in json.load(open(f)).values():
        if not isinstance(g, dict) or g.get("sport") != H.SPORT_KEY: continue
        pre = [s for s in g["snaps"] if s["mins_to_ko"] >= -1]
        for s in reversed(pre):
            hit = None
            for bk in H.H1_ORDER:
                r = s["books"].get(bk) or {}
                sp = (r.get("spread") or {}).get(g["away"], [None])[0]
                tot = (r.get("total") or {}).get("Over", [None])[0]
                if sp is not None or tot is not None:
                    hit = {"away": g["away"], "home": g["home"], "kickoff": g["kickoff"], "spread_away": sp, "total": tot, "book": bk}; break
            if hit: closers.append(hit); break
if os.environ.get("EXTRA"): closers += json.load(open(os.environ["EXTRA"]))   # closers fetched from The Odds API history
hist = {e["id"]: e for e in json.load(open(os.path.join(ROOT, "data", "history", "cfb_2026.json")))}
TM = {}
for f in glob.glob(os.path.join(H.TEAMS, "*.json")):
    T = json.load(open(f)); TM[T["id"]] = T
def obj(c):
    T = TM.get(c["id"], {})
    return {"id": c["id"], "name": T.get("name") or c.get("name"), "short": T.get("short") or c.get("short"), "loc": T.get("loc") or c.get("loc"),
            "nick": T.get("nick") or c.get("nick"), "abbr": T.get("abbr") or c.get("abbr")}

new = []
for gid, v in G.items():
    side = next(iter(v["sides"].values()))
    if not (lo <= side["date"] <= hi) or side.get("state") != "post": continue
    e = hist.get(gid)
    if not e: continue
    comps = {c["ha"]: c for c in e["comps"]} if all("ha" in c for c in e["comps"]) else {}
    if "home" not in comps or "away" not in comps:
        comps = {"away": e["comps"][1], "home": e["comps"][0]} if len(e["comps"]) == 2 else {}
    if not comps: continue
    a, h = obj(comps["away"]), obj(comps["home"])
    ga, gh = v["sides"].get(a["id"]), v["sides"].get(h["id"])
    if not ga: continue
    ls = ga.get("linescore") or {}
    if len(ls.get("us", [])) < H.NH1 or len(ls.get("them", [])) < H.NH1: continue
    h1a, h1h = sum(ls["us"][:H.NH1]), sum(ls["them"][:H.NH1])
    start = dt.datetime.fromisoformat(side["date"].replace("Z", "+00:00"))
    ln = H.find_line(closers, a, h, start)
    if not ln:
        L1 = (ga.get("lines") or {}).get("h1") or {}
        if L1.get("spread") is None and L1.get("total") is None: print("no 1H line:", a["short"], "@", h["short"]); continue
        ln = {"spread_away": L1.get("spread"), "total": L1.get("total"), "flip": False, "book": "site"}
    sp_away = ln["spread_away"] if not ln["flip"] else (-ln["spread_away"] if ln["spread_away"] is not None else None)
    before = {k: x for k, x in G.items() if next(iter(x["sides"].values()))["date"] < side["date"]}
    tab, rec, season, ourec = H.build_table(before)
    game = f'{a["short"]} @ {h["short"]}'
    half = f'{a["short"]} {h1a}, {h["short"]} {h1h}'
    base = {"id": gid, "date": side["date"], "game": game, "away_id": a["id"], "home_id": h["id"], "half": half,
            "posted": side["date"], "late": False, "status": "pending", "added_late": True, "note": NOTE}
    if sp_away is not None and (gid, "2H spread") not in seen:
        m1 = (h1a - h1h) + sp_away
        if m1:
            cov, oth = (a, h) if m1 > 0 else (h, a)
            w, l = tab["sp"][H.row(m1)]
            r1 = ("cov" if w >= l else "oth") if H.units(w, l) >= H.TH else None
            rc, ro = rec[cov["id"]], rec[oth["id"]]
            r2 = "cov" if (rc[0] - rc[1] >= H.GAP and ro[0] - ro[1] <= -H.GAP) else None
            if (r1 or r2) and not (r1 and r2 and r1 != r2):
                sd = r1 or r2; team = cov if sd == "cov" else oth; n = 2 if (r1 and r2) else 1
                why = [f'1H: {cov["short"]} covered by {abs(m1):g} ({half}, {a["short"]} {sp_away:+g})']
                if r1: why.append(f'Table "Cover by {H.row(m1):g}{"+" if H.row(m1) == 40 else ""}": {w}-{l}, {H.units(w, l):+.1f}u → {"ride" if sd == "cov" else "fade"}')
                why.append(f'2H ATS: {cov["short"]} {rc[0]}-{rc[1]}, {oth["short"]} {ro[0]}-{ro[1]}')
                new.append(dict(base, market="2H spread", team_id=team["id"], pick=f'{team["short"]} 2H', units=n,
                                rules=[x for x, y in (("Table", r1), ("Team records", r2)) if y], why=why))
    if ln["total"] is not None and (gid, "2H total") not in seen:
        d1 = h1a + h1h - ln["total"]
        if d1:
            k = "O" if d1 > 0 else "U"
            w, l = tab[k][H.row(d1)]
            r1 = ("over" if w >= l else "under") if H.units(w, l) >= H.TH else None
            oa, oh = ourec[a["id"]], ourec[h["id"]]
            da, dh = oa[0] - oa[1], oh[0] - oh[1]
            r2 = "over" if (da >= H.GAP and dh >= H.GAP) else ("under" if (da <= -H.GAP and dh <= -H.GAP) else None)
            if (r1 or r2) and not (r1 and r2 and r1 != r2):
                sd = r1 or r2; n = 2 if (r1 and r2) else 1
                why = [f'1H: {"Over" if d1 > 0 else "Under"} by {abs(d1):g} ({h1a + h1h} pts vs {ln["total"]:g})']
                if r1: why.append(f'Table "{"Over" if d1 > 0 else "Under"} by {H.row(d1):g}{"+" if H.row(d1) == 40 else ""}": O {w:g} - U {l:g}, {H.units(w, l):+.1f}u')
                why.append(f'2H O/U: {a["short"]} {oa[0]}-{oa[1]}, {h["short"]} {oh[0]}-{oh[1]}')
                new.append(dict(base, market="2H total", pick=f'2H {"Over" if sd == "over" else "Under"}', side=sd, units=n,
                                rules=[x for x, y in (("Table", r1), ("Team records", r2)) if y], why=why))
print(len(new), "plays added")
for p in new: print(" ", p["date"][:10], p["game"], p["pick"], p["units"], "|", "; ".join(p["why"]))
store["plays"] += new
store["plays"].sort(key=lambda p: p["date"])
json.dump(store, open(H.PLAYS, "w"), indent=1)
