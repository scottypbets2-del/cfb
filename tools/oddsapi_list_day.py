"""List the football and basketball events The Odds API has for one day (1 credit per list)."""
import json, os, urllib.request, urllib.parse

KEY = os.environ["THEODDSAPI_KEY"].strip()
DAY = os.environ.get("DAY", "2026-11-20")
out = {}
for sport in ("americanfootball_ncaaf", "basketball_ncaab"):
    p = {"apiKey": KEY, "date": f"{DAY}T15:00:00Z",
         "commenceTimeFrom": f"{DAY}T15:00:00Z", "commenceTimeTo": f"{DAY[:8]}{int(DAY[8:])+1:02d}T09:00:00Z"}
    with urllib.request.urlopen("https://api.the-odds-api.com/v4/historical/sports/%s/events?%s"
                                % (sport, urllib.parse.urlencode(p)), timeout=60) as r:
        data = json.load(r).get("data", [])
    out[sport] = [{"id": e["id"], "game": f"{e['away_team']} at {e['home_team']}", "kickoff": e["commence_time"]}
                  for e in data]
    print(sport, len(data))
os.makedirs("probe", exist_ok=True)
json.dump(out, open("probe/oddsapi_day_events.json", "w"), indent=1)
