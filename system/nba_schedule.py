"""Homepage feed for the NBA: docs/data/nba/schedule.json (yesterday, today, tomorrow).
Finished games show their closing spread/total from the team pages. Upcoming games show the current market line
(The Odds API, BetOnline > BetUS > Bovada, refreshed about every 30 minutes; the last line before tip-off is kept).
Today's games get live status and scores from ESPN.
Env MARKET=1 refreshes the market lines (costs 2 credits); without it the saved lines are used."""
import json, os, sys, glob, datetime as dt, urllib.request, urllib.parse
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from espn import get, BASE
os.environ.setdefault("THEODDSAPI_KEY", "")
from cbb_api_fill import sim

NOW = dt.datetime.now(dt.timezone.utc)
ET = lambda t: (t - dt.timedelta(hours=5)).date()
OUT = os.path.join(ROOT, "docs", "data", "nba", "schedule.json")
MKT = os.path.join(ROOT, "data", "lines", "nba_market.json")
ORDER = ["betonlineag", "betus", "bovada"]


def espn_year():
    d = ET(NOW)
    return d.year + 1 if d.month >= 8 else d.year


def when(e):
    return dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))


def live_overlay(days):
    out = {}
    for d in days:
        try:
            js = get(f"{BASE}/site/v2/sports/basketball/nba/scoreboard?dates={d:%Y%m%d}&limit=100", tries=2)
        except Exception as e:
            print("scoreboard error", e); continue
        for ev in js.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            st = (comp.get("status") or ev.get("status") or {}).get("type") or {}
            out[ev["id"]] = {"state": st.get("state"), "completed": st.get("completed"),
                             "detail": st.get("shortDetail") or st.get("detail"),
                             "scores": {str(c.get("id")): c.get("score") for c in comp.get("competitors") or []},
                             "date": ev.get("date")}
    return out


def refresh_market(games, mkt):
    key = os.environ.get("THEODDSAPI_KEY", "").strip()
    if not key:
        return
    url = ("https://api.the-odds-api.com/v4/sports/basketball_nba/odds?" +
           urllib.parse.urlencode({"apiKey": key, "markets": "spreads,totals", "bookmakers": ",".join(ORDER), "oddsFormat": "american"}))
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            data = json.load(r); left = r.headers.get("x-requests-remaining")
    except Exception as e:
        print("market error", e); return
    pre = [e for e in games if when(e) > NOW]
    n = 0
    for x in data:
        ct = dt.datetime.fromisoformat(x["commence_time"].replace("Z", "+00:00"))
        if ct <= NOW:
            continue                                     # never take in-game lines
        best, sc, away = None, 0, None
        for e in pre:
            if abs((when(e) - ct).total_seconds()) > 4 * 3600:
                continue
            c0, c1 = e["comps"]
            for a, h in ((c0, c1), (c1, c0)):
                s = min(sim(x["away_team"], a), sim(x["home_team"], h))
                if s > sc:
                    best, sc, away = e, s, a
        if not best or sc < 0.6:
            continue
        home = [c for c in best["comps"] if c is not away][0]
        bks = {b["key"]: {m["key"]: m["outcomes"] for m in b.get("markets", [])} for b in x.get("bookmakers", [])}
        line = {}
        for b in ORDER:
            m = bks.get(b, {})
            if "spreads" in m and "totals" in m:
                hs = next((o.get("point") for o in m["spreads"] if o["name"] == x["home_team"]), None)
                tot = m["totals"][0].get("point")
                if hs is not None:
                    line = {"home_spread": hs, "total": tot}
                break
        if line:
            mkt[best["id"]] = {**line, "at": NOW.isoformat(timespec="minutes")}
            n += 1
    print(f"market lines: {n} games, credits left {left}")


def main():
    y = espn_year()
    games = []
    for yy in (y - 1, y):
        p = os.path.join(ROOT, "data", "history", f"nba_{yy}.json")
        if os.path.exists(p):
            games += [e for e in json.load(open(p))["games"] if e.get("date") and len(e["comps"]) == 2]
    today = ET(NOW)
    days = [today + dt.timedelta(days=k) for k in (-1, 0, 1)]
    games = [e for e in games if ET(when(e)) in days]
    d1 = set(json.load(open(os.path.join(ROOT, "docs", "data", "nba", "teams.json")))["teams"])

    closing = {}
    for f in glob.glob(os.path.join(ROOT, "docs", "data", "nba", "teams", "*.json")):
        T = json.load(open(f)); tid = os.path.basename(f)[:-5]
        for s in T["seasons"][:1]:
            for g in s["games"]:
                if g["date"][:10] < (today - dt.timedelta(days=2)).isoformat():
                    continue
                L = g.get("lines") or {}
                d = closing.setdefault(g["id"], {})
                if (L.get("spread") or {}).get("close") is not None: d[tid] = L["spread"]["close"]
                if (L.get("total") or {}).get("close") is not None: d["total"] = L["total"]["close"]

    mkt = json.load(open(MKT)) if os.path.exists(MKT) else {}
    if os.environ.get("MARKET") == "1":
        refresh_market(games, mkt)
        json.dump(mkt, open(MKT, "w"), separators=(",", ":"))

    # the model's number, kept as of its last calculation before tip-off
    sys.path.insert(0, os.path.dirname(__file__))
    import nba_model
    rp = os.path.join(ROOT, "docs", "data", "nba", "ratings.json")
    R = nba_model.ratings_by_id() if os.path.exists(rp) else None
    mp = os.path.join(ROOT, "data", "ratings", "nba", f"model_lines_{y}.json")
    os.makedirs(os.path.dirname(mp), exist_ok=True)
    mlines = json.load(open(mp)) if os.path.exists(mp) else {}
    if R:
        played = nba_model.last_played(nba_model.games())
        for e in games:
            if when(e) <= NOW:
                continue
            c = {x["ha"]: x for x in e["comps"]}
            a, h = c.get("away"), c.get("home")
            if a and h and a["id"] in R["teams"] and h["id"] in R["teams"]:
                day = nba_model.et_day(e["date"])
                p = nba_model.project(R, a["id"], h["id"], e["neutral"], nba_model.b2b(played, a["id"], day), nba_model.b2b(played, h["id"], day),
                                     nba_model.three_in_four(played, a["id"], day), nba_model.three_in_four(played, h["id"], day))
                mlines[e["id"]] = {"home_spread": round(p["home_spread"], 2), "total": round(p["total"], 2),
                                   "home_score": round(p["home_score"], 1), "away_score": round(p["away_score"], 1),
                                   "at": NOW.isoformat(timespec="minutes")}
                # game-time decisions: price every in/out combination of each team's questionable players
                ga, gh = R["teams"][a["id"]].get("gtd"), R["teams"][h["id"]].get("gtd")
                if ga or gh:
                    alts, who = [], (ga or {}).get("players", []) + (gh or {}).get("players", [])
                    for sa in (["in", "out"] if ga else [None]):
                        for sh in (["in", "out"] if gh else [None]):
                            T = dict(R); T["teams"] = dict(R["teams"])
                            if sa: T["teams"][a["id"]] = dict(R["teams"][a["id"]], **ga[sa])
                            if sh: T["teams"][h["id"]] = dict(R["teams"][h["id"]], **gh[sh])
                            q = nba_model.project(T, a["id"], h["id"], e["neutral"], nba_model.b2b(played, a["id"], day), nba_model.b2b(played, h["id"], day),
                                                  nba_model.three_in_four(played, a["id"], day), nba_model.three_in_four(played, h["id"], day))
                            alts.append({"away": sa, "home": sh, "home_spread": round(q["home_spread"], 2), "total": round(q["total"], 2)})
                    mlines[e["id"]]["gtd"] = who
                    mlines[e["id"]]["alt"] = alts
        json.dump(mlines, open(mp, "w"), separators=(",", ":"))
    live = live_overlay([today])
    out = []
    for e in sorted(games, key=lambda e: e["date"]):
        c = {x["ha"]: x for x in e["comps"]}
        a, h = c.get("away"), c.get("home")
        if not a or not h:
            a, h = e["comps"]
        if a["id"] not in d1 and h["id"] not in d1:
            continue
        lv = live.get(e["id"], {})
        state = lv.get("state") or ("post" if e.get("completed") else e["state"])
        done = lv.get("completed", e["completed"])
        sc = lv.get("scores") or {}
        side = lambda t, won: {"id": t["id"], "short": t["short"] or t["loc"], "rank": None, "d1": t["id"] in d1, "logo": t.get("logo"),
                               "score": sc.get(t["id"], t["score"]) if state != "pre" else None, "winner": won}
        aw, hw = None, None
        if done:
            asc, hsc = sc.get(a["id"], a["score"]), sc.get(h["id"], h["score"])
            try: aw, hw = int(asc) > int(hsc), int(hsc) > int(asc)
            except (TypeError, ValueError): pass
        line = {}
        cl = closing.get(e["id"], {})
        if h["id"] in cl or a["id"] in cl:
            line["home_spread"] = cl[h["id"]] if h["id"] in cl else -cl[a["id"]]
        if "total" in cl:
            line["total"] = cl["total"]
        if not line and e["id"] in mkt:
            line = {"home_spread": mkt[e["id"]]["home_spread"], "total": mkt[e["id"]]["total"]}
        out.append({"id": e["id"], "date": lv.get("date") or e["date"], "neutral": e["neutral"], "note": e["note"], "tv": e["tv"],
                    "state": state, "completed": done, "detail": lv.get("detail") or e["detail"],
                    "away": side(a, aw), "home": side(h, hw), "line": line,
                    "model": mlines.get(e["id"])})
    json.dump({"updated": NOW.isoformat(timespec="minutes"), "games": out}, open(OUT, "w"), separators=(",", ":"))
    print(f"nba schedule: {len(out)} games")


if __name__ == "__main__":
    main()
