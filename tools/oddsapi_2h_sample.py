"""2nd-half lines from DraftKings / FanDuel / Bovada through halftime for a few 11/20/26 games.

Steps through 5-minute snapshots during each game and records every 2H spread/total
each book showed. The last value seen before the market came down = the 2H line.
"""
import json, os, datetime as dt, urllib.request, urllib.parse, urllib.error

KEY = os.environ["THEODDSAPI_KEY"].strip()
BASE = "https://api.the-odds-api.com/v4"
BOOKS = "draftkings,fanduel,bovada"
EV = json.load(open("probe/oddsapi_day_events.json"))

WANT = {
    "americanfootball_ncaaf": (["Iowa State Cyclones at UCF Knights", "Bowling Green Falcons at Toledo Rockets",
                                "UTEP Miners at Air Force Falcons", "New Mexico Lobos at Wyoming Cowboys"], 3, range(55, 150, 5)),
    "basketball_ncaab": (["Western Illinois Leathernecks at Albany Great Danes",
                          "Mercyhurst Lakers at Canisius Golden Griffins",
                          "South Carolina St Bulldogs at The Citadel Bulldogs",
                          "Tenn-Martin Skyhawks at Southern Illinois Salukis",
                          "Bellarmine Knights at Eastern Kentucky Colonels",
                          "Niagara Purple Eagles at Delaware St Hornets"], 3, range(30, 90, 5)),
}
left = None


def get(path, **p):
    global left
    p["apiKey"] = KEY
    try:
        with urllib.request.urlopen(f"{BASE}{path}?{urllib.parse.urlencode(p)}", timeout=60) as r:
            left = r.headers.get("x-requests-remaining", left)
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:300]}


results = []
for sport, (names, n, offsets) in WANT.items():
    byname = {e["game"]: e for e in EV[sport]}
    done = 0
    for name in names:
        if done >= n or name not in byname:
            continue
        e = byname[name]
        ko = dt.datetime.fromisoformat(e["kickoff"].replace("Z", "+00:00"))
        seen = {}   # book -> list of [snapshot, upd, spread outcomes, total outcomes]
        for off in offsets:
            t = (ko + dt.timedelta(minutes=off)).strftime("%Y-%m-%dT%H:%M:%SZ")
            r = get(f"/historical/sports/{sport}/events/{e['id']}/odds", date=t, bookmakers=BOOKS,
                    markets="spreads_h2,totals_h2", oddsFormat="american")
            if "error" in r:
                print("error", r); break
            for b in (r.get("data") or {}).get("bookmakers", []):
                mk = {m["key"]: m for m in b["markets"]}
                sp = mk.get("spreads_h2"); to = mk.get("totals_h2")
                row = {"snap": r.get("timestamp"),
                       "spread": [[o["name"], o.get("point"), o["price"]] for o in sp["outcomes"]] if sp else None,
                       "spread_upd": sp and sp.get("last_update"),
                       "total": [[o["name"], o.get("point"), o["price"]] for o in to["outcomes"]] if to else None,
                       "total_upd": to and to.get("last_update")}
                lst = seen.setdefault(b["key"], [])
                if not lst or (lst[-1]["spread"], lst[-1]["total"]) != (row["spread"], row["total"]):
                    lst.append(row)
                else:
                    lst[-1]["last_seen"] = r.get("timestamp")
        if seen:
            done += 1
        results.append({"sport": sport, "game": name, "kickoff": e["kickoff"], "books": seen})
        print(name, {k: len(v) for k, v in seen.items()}, "credits left", left)

json.dump({"credits_left": left, "games": results}, open("probe/oddsapi_2h_sample.json", "w"), indent=1)
