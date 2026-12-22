import json, urllib.request, os
UA = {"User-Agent": "Mozilla/5.0"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r: return json.load(r)
os.makedirs("probe/cbb", exist_ok=True)
B = "https://site.api.espn.com/apis"
tests = {
 "standings": f"{B}/v2/sports/basketball/mens-college-basketball/standings?group=50&season=2027",
 "teams": f"{B}/site/v2/sports/basketball/mens-college-basketball/teams?groups=50&limit=500",
 "scoreboard": f"{B}/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates=20261220&groups=50&limit=400",
 "scoreboard_old": f"{B}/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates=20230315&groups=50&limit=400",
 "groups": f"{B}/site/v2/sports/basketball/mens-college-basketball/groups",
}
for k, u in tests.items():
    try:
        d = get(u); json.dump(d, open(f"probe/cbb/{k}.json", "w"))
        print(k, "ok", len(json.dumps(d)))
    except Exception as e: print(k, "ERR", e)
