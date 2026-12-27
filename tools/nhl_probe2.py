import json, sys, os
sys.path.insert(0, "scraper")
from espn import get
os.makedirs("probe/nhl", exist_ok=True)
d = get("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=401893004")
json.dump(d, open("probe/nhl/summary.json", "w"))
fut = [e for e in get("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard")["events"] if e["status"]["type"]["state"] == "pre"]
if fut:
    json.dump(get("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + fut[0]["id"]), open("probe/nhl/summary_pre.json", "w"))
print("ok")
