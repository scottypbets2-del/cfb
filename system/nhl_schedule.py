"""Homepage feed for the NHL: docs/data/nhl/schedule.json (yesterday, today, tomorrow).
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
OUT = os.path.join(ROOT, "docs", "data", "nhl", "schedule.json")
MKT = os.path.join(ROOT, "data", "lines", "nhl_market.json")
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
            js = get(f"{BASE}/site/v2/sports/hockey/nhl/scoreboard?dates={d:%Y%m%d}&limit=100", tries=2)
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


OPEN = os.path.join(ROOT, "data", "lines", "nhl_open.json")   # first price seen for each game (for testing the model vs openers)


def refresh_market(games, mkt):
    opens = json.load(open(OPEN)) if os.path.exists(OPEN) else {}
    key = os.environ.get("THEODDSAPI_KEY", "").strip()
    if not key:
        return
    url = ("https://api.the-odds-api.com/v4/sports/icehockey_nhl/odds?" +
           urllib.parse.urlencode({"apiKey": key, "markets": "h2h,spreads,totals", "bookmakers": ",".join(ORDER), "oddsFormat": "american"}))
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
        for b in ORDER:                                   # moneyline from the first book that has it
            h2h = bks.get(b, {}).get("h2h")
            if h2h and line:
                mh = next((o["price"] for o in h2h if o["name"] == x["home_team"]), None)
                ma = next((o["price"] for o in h2h if o["name"] == x["away_team"]), None)
                if mh is not None and ma is not None:
                    line.update(ml_home=mh, ml_away=ma)
                break
        if line:
            mkt[best["id"]] = {**line, "at": NOW.isoformat(timespec="minutes")}
            if best["id"] not in opens and "ml_home" in line:      # opening line = the first price we see
                opens[best["id"]] = {**line, "at": NOW.isoformat(timespec="minutes"), "kickoff": x.get("commence_time")}
            n += 1
    json.dump(opens, open(OPEN, "w"), separators=(",", ":"))
    print(f"market lines: {n} games, credits left {left}, opening lines saved {len(opens)}")


def main():
    y = espn_year()
    games = []
    for yy in (y - 1, y):
        p = os.path.join(ROOT, "data", "history", f"nhl_{yy}.json")
        if os.path.exists(p):
            games += [e for e in json.load(open(p))["games"] if e.get("date") and len(e["comps"]) == 2]
    today = ET(NOW)
    days = [today + dt.timedelta(days=k) for k in (-1, 0, 1)]
    games = [e for e in games if ET(when(e)) in days]
    d1 = set(json.load(open(os.path.join(ROOT, "docs", "data", "nhl", "teams.json")))["teams"])

    closing = {}
    for f in glob.glob(os.path.join(ROOT, "docs", "data", "nhl", "teams", "*.json")):
        T = json.load(open(f)); tid = os.path.basename(f)[:-5]
        for s in T["seasons"][:1]:
            for g in s["games"]:
                if g["date"][:10] < (today - dt.timedelta(days=2)).isoformat():
                    continue
                L = g.get("lines") or {}
                d = closing.setdefault(g["id"], {})
                if (L.get("spread") or {}).get("close") is not None: d[tid] = L["spread"]["close"]
                if (L.get("total") or {}).get("close") is not None: d["total"] = L["total"]["close"]
                if (L.get("ml") or {}).get("close") is not None: d["ml_" + tid] = L["ml"]["close"]

    mkt = json.load(open(MKT)) if os.path.exists(MKT) else {}
    if os.environ.get("MARKET") == "1":
        refresh_market(games, mkt)
        json.dump(mkt, open(MKT, "w"), separators=(",", ":"))

    y_ = espn_year()
    mp = os.path.join(ROOT, "data", "ratings", "nhl", f"model_lines_{y_}.json")
    ml_all = json.load(open(mp)) if os.path.exists(mp) else {}
    mlines = {k: {"ml_home": v["ml_home"], "ml_away": v["ml_away"], "total": v["total"], "p_home": v["p_home"],
                  "g_home": v.get("g_home"), "g_away": v.get("g_away"), "g_src": v.get("g_src")} for k, v in ml_all.items()}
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
        if ("ml_" + h["id"]) in cl and ("ml_" + a["id"]) in cl:
            line.update(ml_home=cl["ml_" + h["id"]], ml_away=cl["ml_" + a["id"]])
        if not line and e["id"] in mkt:
            line = {k: mkt[e["id"]][k] for k in ("home_spread", "total", "ml_home", "ml_away") if k in mkt[e["id"]]}
        out.append({"id": e["id"], "date": lv.get("date") or e["date"], "neutral": e["neutral"], "note": e["note"], "tv": e["tv"],
                    "state": state, "completed": done, "detail": lv.get("detail") or e["detail"],
                    "away": side(a, aw), "home": side(h, hw), "line": line,
                    "model": mlines.get(e["id"])})
    json.dump({"updated": NOW.isoformat(timespec="minutes"), "games": out}, open(OUT, "w"), separators=(",", ":"))
    print(f"nhl schedule: {len(out)} games")


if __name__ == "__main__":
    main()
