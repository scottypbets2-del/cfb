"""For the two test games: which sportsbooks have 1st/2nd half spreads and totals, and when were they posted."""
import json, os, urllib.request, time, collections
KEY = os.environ["SPORTSDATAIO_KEY"].strip()
def get(p):
    req = urllib.request.Request("https://api.sportsdata.io/v3/cfb" + p, headers={"Ocp-Apim-Subscription-Key": KEY})
    with urllib.request.urlopen(req, timeout=60) as r: d = json.load(r)
    time.sleep(1); return d
res = {"books": get("/odds/json/ActiveSportsbooks")}
for ev, gid in [(4836, 15784), (5815, 16800)]:
    out = {}
    g = get(f"/odds/json/GameOddsLineMovement/{gid}")[0]
    out["game"] = {k: g.get(k) for k in ("AwayTeamName", "HomeTeamName", "DateTime", "AwayTeamScore", "HomeTeamScore", "Status")}
    alt = collections.defaultdict(list)
    for o in g.get("AlternateMarketPregameOdds") or []:
        alt[(o.get("OddType"), o.get("SportsbookId"), o.get("Sportsbook"))].append(o)
    out["alt"] = [{"type": k[0], "bookId": k[1], "book": k[2], "n": len(v),
                   "first": {x: v[0].get(x) for x in ("Created", "Updated", "AwayPointSpread", "OverUnder")},
                   "last": {x: v[-1].get(x) for x in ("Created", "Updated", "AwayPointSpread", "OverUnder")}} for k, v in alt.items()]
    mk = get(f"/odds/json/BettingMarkets/{ev}")
    rows = []
    for m in mk:
        if m.get("BettingMarketType") == "Game Line" and m.get("BettingBetType") in ("Spread", "Total Points") and "Half" in (m.get("BettingPeriodType") or ""):
            bybook = collections.defaultdict(list)
            for o in m.get("BettingOutcomes") or []:
                bybook[(o.get("SportsBook", {}) or {}).get("SportsbookID") if isinstance(o.get("SportsBook"), dict) else o.get("SportsbookID")].append(o)
            rows.append({"period": m["BettingPeriodType"], "bet": m["BettingBetType"], "created": m.get("Created"),
                         "books": {str(b): len(v) for b, v in bybook.items()},
                         "sample": [{x: o.get(x) for x in ("BettingOutcomeType", "Value", "PayoutAmerican", "Created", "Updated", "IsAvailable", "SportsBook", "SportsbookUrl")} for o in (m.get("BettingOutcomes") or [])[:4]]})
    out["markets"] = rows
    res[str(gid)] = out
json.dump(res, open("probe/sportsdataio_halves2.json", "w"), indent=1, default=str)
print("ok")
