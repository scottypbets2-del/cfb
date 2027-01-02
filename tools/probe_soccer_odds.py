import os, json, urllib.request, collections
K = os.environ["THEODDSAPI_KEY"]
for sport in ("soccer_epl", "soccer_italy_serie_a"):
    u = f"https://api.the-odds-api.com/v4/sports/{sport}/odds?apiKey={K}&regions=us,eu&markets=spreads&oddsFormat=decimal"
    r = urllib.request.urlopen(u, timeout=40); d = json.loads(r.read())
    print(sport, "events", len(d), "| credits left", r.headers.get("x-requests-remaining"), "used by this call", r.headers.get("x-requests-last"))
    for e in d[:4]:
        print(" ", e["id"][:8], e["commence_time"], e["home_team"], "v", e["away_team"], "books", len(e["bookmakers"]))
        for b in e["bookmakers"]:
            for m in b["markets"]:
                o = {x["name"]: (x.get("point"), x["price"]) for x in m["outcomes"]}
                print("     ", b["key"], m["key"], o.get(e["home_team"]), o.get(e["away_team"]), b.get("last_update"))
