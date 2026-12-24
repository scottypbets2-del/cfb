import json, sys
sys.path.insert(0, "scraper")
from espn import get
for name, url in [("bpi", "https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/nba/powerindex?region=us&lang=en&limit=40"),
                  ("teamstats", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/2/statistics"),
                  ("summary", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=401909458"),
                  ("injuries", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries")]:
    try:
        d = get(url); s = json.dumps(d)
        print(name, "ok", len(s)); print("  keys", list(d)[:15])
        if name == "bpi":
            t = (d.get("teams") or [{}])[0]; print("  ", json.dumps(t)[:900]); print("  categories", json.dumps(d.get("categories"))[:600])
        if name == "summary":
            print("  predictor", json.dumps(d.get("predictor"))[:400]); print("  pickcenter", json.dumps(d.get("pickcenter"))[:300])
        if name == "injuries":
            print("  ", s[:600])
    except Exception as e:
        print(name, "ERR", e)
