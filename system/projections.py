"""Project every upcoming college football game and write docs/data/projections.json.
Also writes data/ratings/model_<date>.json (team ratings snapshot, never overwritten) and adds the current
market spread/total (BetOnline > BetUS > Pinnacle, same book for both) when THEODDSAPI_KEY is set."""
import json, os, sys, datetime as dt, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import model as M
sys.path.insert(0, os.path.join(M.ROOT, "scraper"))
import build as b

ROOT = M.ROOT
NOW = dt.datetime.now(dt.timezone.utc)
BOOKS = ["betonlineag", "betus", "pinnacle"]          # same order as the 2nd Half System


def market_lines():
    key = os.environ.get("THEODDSAPI_KEY", "").strip()
    if not key: return []
    url = (f"https://api.the-odds-api.com/v4/sports/americanfootball_ncaaf/odds?apiKey={key}"
           f"&bookmakers={','.join(BOOKS)}&markets=spreads,totals&oddsFormat=american")
    try:
        with urllib.request.urlopen(url, timeout=60) as r: evs = json.load(r)
    except Exception as e:
        print("odds error", e); return []
    out = []
    for e in evs:
        bk = {x["key"]: x for x in e.get("bookmakers") or []}
        for name in BOOKS:
            x = bk.get(name)
            if not x: continue
            m = {mm["key"]: mm for mm in x["markets"]}
            if "spreads" in m and "totals" in m:
                sp = next((o["point"] for o in m["spreads"]["outcomes"] if o["name"] == e["home_team"]), None)
                tot = next((o["point"] for o in m["totals"]["outcomes"] if o["name"] == "Over"), None)
                out.append({"away": e["away_team"], "home": e["home_team"], "kickoff": e["commence_time"], "home_spread": sp, "total": tot})
                break
    return out


def main():
    if os.environ.get("ONLY_IF_SOON"):
        # live loop: only refresh (and spend Odds API credits) when a game starts within the next 3 hours
        ev = json.load(open(os.path.join(ROOT, "docs", "data", "schedule.json"))).get("games", [])
        soon = [g for g in ev if g.get("state") == "pre"
                and 0 < (dt.datetime.fromisoformat(g["date"].replace("Z", "+00:00")) - NOW).total_seconds() < 3 * 3600]
        if not soon:
            print("no game starting within 3 hours; projections not refreshed"); return
    teams, meta = M.build()
    day = (NOW - dt.timedelta(hours=5)).date().isoformat()
    os.makedirs(os.path.join(ROOT, "data", "ratings"), exist_ok=True)
    json.dump({"meta": meta, "teams": teams}, open(os.path.join(ROOT, "data", "ratings", f"model_{day}.json"), "w"), indent=0, default=str)
    ev = json.load(open(os.path.join(ROOT, "data", "history", f"cfb_{meta['season']}.json")))
    mk = market_lines()
    games = []
    for e in ev:
        if e.get("completed") or e.get("state") != "pre" or len(e["comps"]) != 2: continue      # once a game starts, its lines are in-game, not closers
        if dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")) <= NOW: continue
        a, h = (e["comps"] if e["comps"][0]["ha"] == "away" else e["comps"][::-1])
        if a["id"] not in teams or h["id"] not in teams: continue
        P = M.project(teams[a["id"]], teams[h["id"]], e.get("neutral"), meta)
        g = {"id": e["id"], "date": e["date"], "neutral": bool(e.get("neutral")), "note": e.get("note"), "venue": e.get("venue"),
             "away": {"id": a["id"], "short": teams[a["id"]]["short"], "level": teams[a["id"]]["level"], "logo": a.get("logo")},
             "home": {"id": h["id"], "short": teams[h["id"]]["short"], "level": teams[h["id"]]["level"], "logo": h.get("logo")},
             "matchup": f'{teams[a["id"]]["level"]} vs {teams[h["id"]]["level"]}',
             "model": {k: round(v, 2) for k, v in P.items()},
             "flags": [f'{teams[x["id"]]["short"]} pace estimated' for x in (a, h) if teams[x["id"]]["pace_est"]]}
        # market line (same game within 4 hours, names matched)
        start = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
        best = (0, None)
        for m in mk:
            if abs((dt.datetime.fromisoformat(m["kickoff"].replace("Z", "+00:00")) - start).total_seconds()) > 4 * 3600: continue
            s = min(b.sim(m["away"], a), b.sim(m["home"], h)); s2 = min(b.sim(m["away"], h), b.sim(m["home"], a))
            if s > best[0]: best = (s, (m, False))
            if s2 > best[0]: best = (s2, (m, True))
        if best[0] >= 0.72:
            m, flip = best[1]
            hs = m["home_spread"] if not flip or m["home_spread"] is None else -m["home_spread"]
            g["market"] = {"home_spread": hs, "total": m["total"]}
            if hs is not None:
                g["edge_spread"] = round(hs - P["home_spread"], 2)          # + favours home, - favours away
            if m["total"] is not None and "total" in P:
                g["edge_total"] = round(P["total"] - m["total"], 2)         # + favours over
        games.append(g)
    games.sort(key=lambda g: g["date"])
    out = {"updated": NOW.isoformat(timespec="minutes"), "season": meta["season"], "sources_file": meta["sources_file"],
           "sources_asof": meta["sources_asof"], "massey_slot": meta["massey_slot"], "d1_avg_pace": round(meta["d1_avg_pace"], 2),
           "settings": M.SET, "games": games,
           "teams": sorted(({"id": t, **{k: v[k] for k in ("short", "level", "power", "off", "def", "pace", "pace_est", "logo")}} for t, v in teams.items()),
                           key=lambda x: -x["power"])}
    json.dump(out, open(os.path.join(ROOT, "docs", "data", "projections.json"), "w"), indent=0)
    print(len(games), "games projected;", sum("market" in g for g in games), "with market lines")
    for g in games[:12]:
        m = g["model"]
        print(g["date"][:10], g["away"]["short"], "@", g["home"]["short"], "| model home %+.1f total %s" % (m["home_spread"], m.get("total")), "| market", g.get("market"))


if __name__ == "__main__":
    main()
