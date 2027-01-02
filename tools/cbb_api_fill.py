"""Fill missing college basketball lines from The Odds API history.

For every finished D-I vs D-I game that is missing a full-game or 1st-half line (after the Excel import),
take the snapshot just before tip-off: h2h, spreads, totals, spreads_h1, totals_h1.
Books in order: BetOnline, BetUS, Bovada. The full-game spread+total come from the first book that has
both (moneyline from the first that has it); the 1st-half spread+total likewise.

Usage: python tools/cbb_api_fill.py <espn_year> [<espn_year> ...]     (2027 = the 2026-27 season)
Writes data/lines/oddsapi_cbb_<espn_year>.json (kept and resumed between runs).
"""
import json, os, re, sys, time, difflib, datetime as dt, urllib.request, urllib.parse, urllib.error
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
import build

KEY = os.environ.get("THEODDSAPI_KEY", "").strip()
BASE = "https://api.the-odds-api.com/v4"
LG = os.environ.get("LEAGUE", "cbb")                      # LEAGUE=nba: the same backfill for the NBA
RECENT = int(os.environ.get("RECENT_DAYS", "0") or 0)      # >0: only games from the last N days (the daily self-heal run)
SPORT = {"nba": "basketball_nba", "nhl": "icehockey_nhl"}.get(LG, "basketball_ncaab")
PER = "p1" if LG == "nhl" else "h1"          # NHL: the 1st period takes the 1st-half slot (h1_spread / h1_total)
BOOKS = ["betonlineag", "betus", "bovada"]
MARKETS = f"h2h,spreads,totals,spreads_{PER},totals_{PER}"
RESERVE = 50000
ROOT = os.path.join(os.path.dirname(__file__), "..")
left = None


def get(path, **p):
    global left
    p["apiKey"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(p)}"
    for i in range(5):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                left = int(float(r.headers.get("x-requests-remaining") or left or 0))
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503):
                time.sleep(3 * (i + 1)); continue
            return {"error": e.code, "body": e.read().decode()[:200]}
        except Exception:
            time.sleep(3 * (i + 1))
    return {"error": "retries"}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def et_day(s):
    return (dt.datetime.fromisoformat(s.replace("Z", "+00:00")) - dt.timedelta(hours=5)).date()


def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace(".", "")
    s = re.sub(r"\bstate\b", "st", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def sim(api_name, c):
    a = norm(api_name)
    best = 0
    for n in (c.get("name"), f'{c.get("loc")} {c.get("nick")}', c.get("loc"), c.get("short")):
        if n:
            b = norm(n)
            r = 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()
            if b and a.startswith(b + " "):
                r = max(r, 0.9)
            best = max(best, r)
    return best


def targets(year):
    """ESPN games (finished, D-I vs D-I) still missing full-game or 1st-half lines."""
    hist = json.load(open(os.path.join(ROOT, "data", "history", f"{LG}_{year}.json")))["games"]
    teams = set(json.load(open(os.path.join(ROOT, "docs", "data", LG, "teams.json")))["teams"])
    have = {}
    for p in os.listdir(os.path.join(ROOT, "docs", "data", LG, "teams")):
        T = json.load(open(os.path.join(ROOT, "docs", "data", LG, "teams", p)))
        for S in T["seasons"]:
            if S["season"] != year - 1:
                continue
            for g in S["games"]:
                L = g.get("lines") or {}
                fg = (L.get("spread") or {}).get("close") is not None and (L.get("total") or {}).get("close") is not None
                h1 = (L.get("h1") or {}).get("spread") is not None and (L.get("h1") or {}).get("total") is not None
                have[g["id"]] = (fg and have.get(g["id"], (True, True))[0], h1 and have.get(g["id"], (True, True))[1])
    today = dt.date.today()
    out = []
    for e in hist:
        if not e["completed"] or len(e["comps"]) != 2 or not all(c["id"] in teams for c in e["comps"]):
            continue
        if et_day(e["date"]) >= today:
            continue
        if RECENT and et_day(e["date"]) < today - dt.timedelta(days=RECENT):     # daily run: only the last few days
            continue
        fg, h1 = have.get(e["id"], (False, False))
        if not (fg and h1):
            out.append(e)
    return out


def pick(bks, keys):
    for b in BOOKS:
        m = bks.get(b, {})
        if all(k in m for k in keys):
            return b, m
    return None, None


def lines_from(odds, e, flip):
    """odds: API event odds data; e: ESPN event; flip: API home == ESPN comps[0]."""
    bks = {}
    for b in odds.get("bookmakers", []):
        bks[b["key"]] = {m["key"]: m["outcomes"] for m in b.get("markets", [])}
    home, away = odds["home_team"], odds["away_team"]
    c0, c1 = e["comps"]
    tid = {home: c0["id"], away: c1["id"]} if flip else {away: c0["id"], home: c1["id"]}
    res = {"status": "ok", "teams": {c0["id"]: {}, c1["id"]: {}}}
    b, m = pick(bks, ["spreads", "totals"])
    if not b:
        b, m = pick(bks, ["spreads"]) if pick(bks, ["spreads"])[0] else pick(bks, ["totals"])
    if b:
        res["book"] = b
        for o in m.get("spreads", []):
            if o["name"] in tid: res["teams"][tid[o["name"]]]["spread"] = o.get("point")
        for o in m.get("totals", [])[:1]:
            res["total"] = o.get("point")
    b2, m2 = pick(bks, ["h2h"])
    if b2:
        for o in m2["h2h"]:
            if o["name"] in tid: res["teams"][tid[o["name"]]]["ml"] = o.get("price")
    sh, th = f"spreads_{PER}", f"totals_{PER}"
    b3, m3 = pick(bks, [sh, th])
    if not b3:
        b3, m3 = pick(bks, [sh]) if pick(bks, [sh])[0] else pick(bks, [th])
    if b3:
        res["h1_book"] = b3
        for o in m3.get(sh, []):
            if o["name"] in tid: res["teams"][tid[o["name"]]]["h1_spread"] = o.get("point")
        for o in m3.get(th, [])[:1]:
            res["h1_total"] = o.get("point")
    return res


def run(year):
    path = os.path.join(ROOT, "data", "lines", f"oddsapi_{LG}_{year}.json")
    store = json.load(open(path)) if os.path.exists(path) else {}
    store = {k: v for k, v in store.items() if v.get("status") != "no_odds"}     # try those again
    todo = [e for e in targets(year) if e["id"] not in store]
    print(f"{year}: {len(todo)} games to look up ({len(store)} already done), credits {left}")
    by_day = defaultdict(list)
    for e in todo:
        by_day[et_day(e["date"])].append(e)
    n = 0
    for day in sorted(by_day):
        if left is not None and left < RESERVE:
            print("stopping: credit reserve reached"); break
        evs = []
        for hour in ("12", "20"):           # morning list, plus an evening list for late-added games
            r = get(f"/historical/sports/{SPORT}/events", date=f"{day.isoformat()}T{hour}:00:00Z")
            for x in r.get("data") or []:
                if x["id"] not in {y["id"] for y in evs}:
                    evs.append(x)
        for e in by_day[day]:
            c0, c1 = e["comps"]
            t0 = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            best, flip, sc = None, False, 0
            for x in evs:
                ct = dt.datetime.fromisoformat(x["commence_time"].replace("Z", "+00:00"))
                if abs((ct - t0).total_seconds()) > 4 * 3600:
                    continue
                a = min(sim(x["home_team"], c0), sim(x["away_team"], c1))
                b = min(sim(x["home_team"], c1), sim(x["away_team"], c0))
                s, f = (a, True) if a > b else (b, False)
                if s > sc:
                    best, flip, sc = x, f, s
            if not best or sc < 0.6:
                store[e["id"]] = {"status": "no_event"}
                continue
            ct = dt.datetime.fromisoformat(best["commence_time"].replace("Z", "+00:00"))
            o = get(f"/historical/sports/{SPORT}/events/{best['id']}/odds", date=iso(ct - dt.timedelta(minutes=2)),
                    bookmakers=",".join(BOOKS), markets=MARKETS, oddsFormat="american")
            if "error" in o or not o.get("data"):            # 1st-half markets don't exist that far back: full game only
                o = get(f"/historical/sports/{SPORT}/events/{best['id']}/odds", date=iso(ct - dt.timedelta(minutes=2)),
                        bookmakers=",".join(BOOKS), markets="h2h,spreads,totals", oddsFormat="american")
            if "error" in o or not o.get("data"):
                store[e["id"]] = {"status": "no_odds", "err": str(o.get("error", ""))[:40]}
                continue
            res = lines_from(o["data"], e, flip)
            res["snapshot"] = o.get("timestamp")
            res["api_game"] = f'{best["away_team"]} @ {best["home_team"]}'
            store[e["id"]] = res
            n += 1
            if n % 200 == 0:
                json.dump(store, open(path, "w"), separators=(",", ":"))
                print(f"  {day}: {n} done, credits {left}")
    json.dump(store, open(path, "w"), separators=(",", ":"))
    ok = [v for v in store.values() if v.get("status") == "ok"]
    print(f"{year}: saved {len(store)} | with full game {sum('total' in v for v in ok)} | with 1st half "
          f"{sum('h1_total' in v for v in ok)} | no event {sum(v.get('status') == 'no_event' for v in store.values())} | credits {left}")


if __name__ == "__main__":
    get("/sports")
    for y in [int(a) for a in sys.argv[1:]]:
        run(y)
