import json, sys, os
sys.path.insert(0, "scraper")
from espn import get
A = "https://site.api.espn.com/apis"
os.makedirs("probe/nhl", exist_ok=True)
for name, url in [("standings", f"{A}/v2/sports/hockey/nhl/standings"),
                  ("standings_div", f"{A}/v2/sports/hockey/nhl/standings?level=3"),
                  ("scoreboard", f"{A}/site/v2/sports/hockey/nhl/scoreboard?dates=20261222"),
                  ("scoreboard_old", f"{A}/site/v2/sports/hockey/nhl/scoreboard?dates=20230420"),
                  ("teams", f"{A}/site/v2/sports/hockey/nhl/teams")]:
    try:
        d = get(url); json.dump(d, open(f"probe/nhl/{name}.json", "w")); print(name, "ok", len(json.dumps(d)))
    except Exception as e:
        print(name, "ERR", e)
