import json, urllib.request
def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
s = get("https://api-web.nhle.com/v1/schedule/2026-12-27")
print("schedule keys", list(s))
day = s["gameWeek"][0]
print("day", day["date"], len(day["games"]))
g = day["games"][0]
print(json.dumps({k: g[k] for k in g if k in ("id", "gameType", "startTimeUTC", "awayTeam", "homeTeam", "gameState")})[:900])
p = get(f"https://api-web.nhle.com/v1/gamecenter/{g['id']}/play-by-play")
print("pbp keys", list(p))
types = {}
for e in p["plays"]:
    types[e.get("typeDescKey")] = types.get(e.get("typeDescKey"), 0) + 1
print(types)
for e in p["plays"]:
    if e.get("typeDescKey") in ("shot-on-goal", "goal", "missed-shot", "blocked-shot"):
        print(json.dumps(e)[:700]); break
for e in p["plays"]:
    if e.get("typeDescKey") == "goal":
        print(json.dumps(e)[:900]); break
print(json.dumps(p.get("rosterSpots", [])[:2])[:600])
