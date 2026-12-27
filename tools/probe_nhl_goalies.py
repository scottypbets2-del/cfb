import json, urllib.request
u = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=401893006"
d = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20))
print("keys", list(d))
print(json.dumps(d.get("goalies"))[:2500])
