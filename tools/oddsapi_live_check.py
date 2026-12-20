"""Does The Odds API history keep ANY odds after kickoff (any book, any region)?"""
import json, os, urllib.request, urllib.parse, urllib.error

KEY = os.environ["THEODDSAPI_KEY"].strip()
BASE = "https://api.the-odds-api.com/v4"
CHECKS = [  # sport, event date (for event lookup), kickoff, snapshot times to test
    ("americanfootball_ncaaf", "2025-11-22T15:00:00Z", "2025-11-22T16:55:00Z", ["2025-11-22T17:30:00Z", "2025-11-22T18:30:00Z"]),
    ("basketball_ncaab", "2025-02-15T15:00:00Z", "2025-02-15T16:55:00Z", ["2025-02-15T17:20:00Z", "2025-02-15T17:55:00Z"]),
]
out = []


def get(path, **p):
    p["apiKey"] = KEY
    try:
        with urllib.request.urlopen(f"{BASE}{path}?{urllib.parse.urlencode(p)}", timeout=60) as r:
            return json.load(r), r.headers.get("x-requests-remaining")
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:300]}, None


for sport, evdate, pre, snaps in CHECKS:
    ev, _ = get(f"/historical/sports/{sport}/events", date=evdate,
                commenceTimeFrom=evdate, commenceTimeTo=pre.replace("16:55", "17:05"))
    for e in ev.get("data", [])[:2]:
        for t in snaps:
            r, left = get(f"/historical/sports/{sport}/events/{e['id']}/odds", date=t,
                          regions="us,us2,eu", markets="spreads,spreads_h2,totals_h2", oddsFormat="american")
            d = r.get("data") or {}
            books = {b["key"]: [m["key"] for m in b["markets"]] for b in d.get("bookmakers", [])}
            row = {"game": f"{e['away_team']} at {e['home_team']}", "kickoff": e["commence_time"],
                   "asked": t, "got": r.get("timestamp"), "books": books, "credits_left": left}
            out.append(row); print(row)

os.makedirs("probe", exist_ok=True)
json.dump(out, open("probe/oddsapi_live_check.json", "w"), indent=1)
