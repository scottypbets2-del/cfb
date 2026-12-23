"""NBA 2022-23: does SportsDataIO have real 1st-half lines for late-March 2023 games?"""
import json, os, urllib.request, urllib.error, collections
KEY = os.environ["SPORTSDATAIO_KEY"].strip()
def get(p):
    req = urllib.request.Request(f"https://api.sportsdata.io/v3/nba{p}", headers={"Ocp-Apim-Subscription-Key": KEY})
    try:
        with urllib.request.urlopen(req, timeout=90) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf8", "replace")[:300]
for day in ["2023-03-29", "2023-04-05"]:
    st, d = get(f"/odds/json/GameOddsByDate/{day}")
    print(day, st, len(d) if isinstance(d, list) else d)
    if not isinstance(d, list) or not d: continue
    g = d[0]
    print(" game", g.get("AwayTeamName"), "@", g.get("HomeTeamName"), g.get("AwayTeamScore"), g.get("HomeTeamScore"))
    for o in (g.get("PregameOdds") or [])[:3]: print("  pregame", o.get("Sportsbook"), o.get("HomePointSpread"), o.get("OverUnder"))
    st, lm = get(f"/odds/json/GameOddsLineMovement/{g['GameId']}")
    if isinstance(lm, list) and lm:
        c = collections.Counter(o.get("OddType") for k in ("PregameOdds", "AlternateMarketPregameOdds") for o in lm[0].get(k) or [])
        print("  line movement types", dict(c))
        for o in [o for o in lm[0].get("AlternateMarketPregameOdds") or [] if o.get("OddType") == "1st-half"][-3:]:
            print("   1H", o.get("Sportsbook"), o.get("HomePointSpread"), o.get("OverUnder"), o.get("Updated"))
    else: print("  line movement", st, str(lm)[:200])
