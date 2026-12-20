"""Fill missing college football lines from The Odds API history.

Reads probe/fill_targets.json (games missing a closing spread, total, moneyline or 1st-half line),
finds each game on The Odds API, and takes the last snapshot before kickoff.
Books in order: Pinnacle, BetOnline, BetUS. Each full-game line comes from the first book that
has it; the 1st-half spread and total come from the first book that has BOTH (else the first
that has either).

Writes probe/oddsapi_fill.json: {espn_event_id: {"teams": {espn_team_id: {...}}, "total", "h1_total", "book"}}
Stops when credits fall to RESERVE.
"""
import json, os, re, sys, time, difflib, datetime as dt, urllib.request, urllib.parse, urllib.error
from collections import defaultdict

KEY = os.environ["THEODDSAPI_KEY"].strip()
BASE = "https://api.the-odds-api.com/v4"
SPORT = "americanfootball_ncaaf"
BOOKS = ["pinnacle", "betonlineag", "betus"]
RESERVE = 400
OUT = "probe/oddsapi_fill.json"
left = None


def get(path, **p):
    global left
    p["apiKey"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(p)}"
    for i in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                left = int(float(r.headers.get("x-requests-remaining", left or 0)))
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(3 * (i + 1)); continue
            return {"error": e.code, "body": e.read().decode()[:200]}
        except urllib.error.URLError:
            time.sleep(3)
    return {"error": "retries"}


def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace("é", "e")
    s = re.sub(r"[().,\-]", " ", s)
    s = re.sub(r"\bstate\b", "st", s)
    return re.sub(r"\s+", " ", s).strip()


def sim(a, b):
    a, b = norm(a), norm(b)
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    targets = json.load(open("probe/fill_targets.json"))
    results = json.load(open(OUT)) if os.path.exists(OUT) else {}
    targets = [t for t in targets if t["id"] not in results]
    limit = int(os.environ.get("LIMIT", "0") or 0)
    if limit:
        targets = targets[:limit]
    # one event list per day the games start (ET day; lists games not yet started at 14:00Z)
    by_day = defaultdict(list)
    for t in targets:
        ko = dt.datetime.fromisoformat(t["date"].replace("Z", "+00:00"))
        by_day[(ko - dt.timedelta(hours=5)).date()].append(t)
    day_events = {}
    stats = defaultdict(int)
    for pr in (0, 1, 2):
        for t in [x for x in targets if x["priority"] == pr]:
            if left is not None and left <= RESERVE:
                stats["stopped_low_credits"] += 1
                continue
            ko = dt.datetime.fromisoformat(t["date"].replace("Z", "+00:00"))
            day = (ko - dt.timedelta(hours=5)).date()
            if day not in day_events:
                start = dt.datetime.combine(day, dt.time(14, 0), dt.timezone.utc)
                d = get(f"/historical/sports/{SPORT}/events", date=iso(start),
                        commenceTimeFrom=iso(start), commenceTimeTo=iso(start + dt.timedelta(hours=20)))
                day_events[day] = d.get("data", []) if isinstance(d, dict) else []
            names = list(t["teams"].items())          # [(espn_id, display name), ...]
            best, ev = 0, None
            for e in day_events[day]:
                ek = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
                if abs((ek - ko).total_seconds()) > 4 * 3600:
                    continue
                s1 = sim(names[0][1], e["home_team"]) + sim(names[1][1], e["away_team"])
                s2 = sim(names[0][1], e["away_team"]) + sim(names[1][1], e["home_team"])
                sc = max(s1, s2)
                if sc > best:
                    best, ev = sc, e
            if not ev or best < 1.4:
                stats["no_event"] += 1
                results[t["id"]] = {"status": "no_event"}
                continue
            ek = dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
            r = get(f"/historical/sports/{SPORT}/events/{ev['id']}/odds", date=iso(ek - dt.timedelta(minutes=2)),
                    bookmakers=",".join(BOOKS), markets=",".join(t["need"]), oddsFormat="american")
            data = (r.get("data") or {}) if isinstance(r, dict) else {}
            books = {b["key"]: {m["key"]: m["outcomes"] for m in b.get("markets", [])} for b in data.get("bookmakers", [])}
            if not books:
                stats["no_lines"] += 1
                results[t["id"]] = {"status": "no_lines"}
                continue
            # which Odds API team name is which ESPN team
            side = {}
            for nm in (ev["home_team"], ev["away_team"]):
                side[nm] = max(names, key=lambda x: sim(x[1], nm))[0]
            out = {"teams": {tid: {} for tid, _ in names}, "book": {}}

            def first(market, fn):
                for bk in BOOKS:
                    oc = books.get(bk, {}).get(market)
                    if oc:
                        return bk, oc
                return None, None

            for market, field in (("spreads", "spread"), ("h2h", "ml")):
                if market not in t["need"]:
                    continue
                bk, oc = first(market, None)
                if oc:
                    for o in oc:
                        tid = side.get(o["name"])
                        if tid:
                            out["teams"][tid][field] = o.get("point") if market == "spreads" else o.get("price")
                    out["book"][field] = bk
            if "totals" in t["need"]:
                bk, oc = first("totals", None)
                if oc:
                    out["total"] = next((o.get("point") for o in oc if o.get("point") is not None), None)
                    out["book"]["total"] = bk
            if {"spreads_h1", "totals_h1"} & set(t["need"]):
                both = next((bk for bk in BOOKS if books.get(bk, {}).get("spreads_h1") and books.get(bk, {}).get("totals_h1")), None)
                for market, field in (("spreads_h1", "h1_spread"), ("totals_h1", "h1_total")):
                    bk = both or next((b for b in BOOKS if books.get(b, {}).get(market)), None)
                    oc = books.get(bk, {}).get(market) if bk else None
                    if not oc:
                        continue
                    if market == "totals_h1":
                        out["h1_total"] = next((o.get("point") for o in oc if o.get("point") is not None), None)
                    else:
                        for o in oc:
                            tid = side.get(o["name"])
                            if tid:
                                out["teams"][tid]["h1_spread"] = o.get("point")
                    out["book"][field] = bk
            out["status"] = "ok"
            results[t["id"]] = out
            stats["filled"] += 1
            if stats["filled"] % 25 == 0:
                print(f"  {stats['filled']} filled, credits left {left}")
                json.dump(results, open(OUT, "w"))
    json.dump(results, open(OUT, "w"))
    print(dict(stats), "credits left", left)


if __name__ == "__main__":
    main()
