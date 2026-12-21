"""Test run: save 1st-half spread/total for CFB and CBB games in their last ~40 minutes before kickoff.
Every run appends a snapshot per game to probe/live_h1/<ET date>.json; the last one before kickoff is the closer.
Only runs on the test days in DAYS, and stops if credits drop below FLOOR."""
import json, os, urllib.request, urllib.error, datetime as dt
KEY = os.environ["THEODDSAPI_KEY"].strip()
B = "https://api.the-odds-api.com/v4"
DAYS = {"2026-12-21"}
FLOOR = 1500
BOOKS = ["pinnacle", "betonlineag", "betus"]
now = dt.datetime.now(dt.timezone.utc)
et_day = (now - dt.timedelta(hours=5)).date().isoformat()
if et_day not in DAYS:
    print("not a test day", et_day); raise SystemExit
def get(p):
    try:
        with urllib.request.urlopen(f"{B}{p}{'&' if '?' in p else '?'}apiKey={KEY}", timeout=60) as r:
            return json.load(r), int(r.headers.get("x-requests-remaining") or 0)
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:200]); return None, None
path = f"probe/live_h1/{et_day}.json"
os.makedirs("probe/live_h1", exist_ok=True)
data = json.load(open(path)) if os.path.exists(path) else {}
left = None
for sport in ("americanfootball_ncaaf", "basketball_ncaab"):
    evs, _ = get(f"/sports/{sport}/events")          # free
    for e in evs or []:
        ko = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        mins = (ko - now).total_seconds() / 60
        if not (-2 < mins <= 40):
            continue
        if left is not None and left < FLOOR:
            print("credit floor reached"); break
        d, left = get(f"/sports/{sport}/events/{e['id']}/odds?bookmakers={','.join(BOOKS)}&markets=spreads_h1,totals_h1&oddsFormat=american")
        snap = {"at": now.isoformat(timespec="seconds"), "mins_to_ko": round(mins, 1), "books": {}}
        for b in (d or {}).get("bookmakers") or []:
            row = {}
            for m in b["markets"]:
                for o in m["outcomes"]:
                    if m["key"] == "spreads_h1":
                        row.setdefault("spread", {})[o["name"]] = [o.get("point"), o.get("price")]
                    else:
                        row.setdefault("total", {})[o["name"]] = [o.get("point"), o.get("price")]
                row["updated"] = m.get("last_update")
            snap["books"][b["key"]] = row
        g = data.setdefault(e["id"], {"sport": sport, "game": f'{e["away_team"]} @ {e["home_team"]}', "kickoff": e["commence_time"], "snaps": []})
        g["snaps"].append(snap)
        print(sport, g["game"], round(mins), list(snap["books"]), "credits", left)
json.dump(data, open(path, "w"), indent=1)
