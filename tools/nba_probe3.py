import json, sys, os
sys.path.insert(0, "scraper")
from espn import get
d = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=401909091")
os.makedirs("probe/nba", exist_ok=True)
json.dump(d, open("probe/nba/summary.json", "w"))
print("keys", list(d))
inj = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries")
json.dump(inj, open("probe/nba/injuries.json", "w"))
