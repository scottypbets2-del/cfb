import json, os, urllib.request, datetime as dt
KEY = os.environ["THEODDSAPI_KEY"].strip()
now = dt.datetime.now(dt.timezone.utc)
with urllib.request.urlopen(f"https://api.the-odds-api.com/v4/sports/americanfootball_ncaaf/events?apiKey={KEY}", timeout=60) as r:
    evs = json.load(r); print("remaining", r.headers.get("x-requests-remaining"))
for e in evs[:6]:
    ko = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
    print(e["away_team"], "@", e["home_team"], e["commence_time"], round((ko - now).total_seconds() / 60, 1))
