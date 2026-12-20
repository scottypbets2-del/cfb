"""What does a SportsDataIO trial key return for college football odds, and how far back?"""
import json, os, urllib.request, urllib.error, time

KEY = os.environ["SPORTSDATAIO_KEY"].strip()
B = "https://api.sportsdata.io/v3/cfb"
res = {}


def get(path):
    req = urllib.request.Request(f"{B}{path}", headers={"Ocp-Apim-Subscription-Key": KEY})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf8", "replace")[:300]
    except Exception as e:
        return "err", str(e)[:200]


def note(name, path, keep=lambda d: d):
    st, d = get(path)
    summ = {"status": st}
    if isinstance(d, list):
        summ["count"] = len(d)
        summ["sample"] = keep(d)
    else:
        summ["body"] = d if not isinstance(d, dict) else {k: d[k] for k in list(d)[:40]}
    res[name] = summ
    print(name, st, summ.get("count"))
    time.sleep(1)
    return d


note("current_season", "/scores/json/CurrentSeason")
note("sportsbooks", "/odds/json/ActiveSportsbooks", lambda d: d)
note("period_types", "/odds/json/BettingPeriodTypes", lambda d: d)
note("market_types", "/odds/json/BettingMarketTypes", lambda d: d)

first_game = None
for season, week in [(2026, 13), (2026, 1), (2025, 13), (2025, 1), (2024, 10), (2023, 10), (2022, 10), (2020, 10), (2018, 10), (2015, 10)]:
    d = note(f"odds_{season}_w{week}", f"/odds/json/GameOddsByWeek/{season}/{week}",
             lambda d: [{k: g.get(k) for k in ("GameId", "Day", "HomeTeamName", "AwayTeamName", "HomeTeamScore", "AwayTeamScore")}
                        | {"books": sorted({o.get("Sportsbook") for o in g.get("PregameOdds") or []}),
                           "odds_keys": sorted((g.get("PregameOdds") or [{}])[0].keys()) if g.get("PregameOdds") else [],
                           "first_odds": (g.get("PregameOdds") or [None])[0]}
                        for g in d[:2]])
    if isinstance(d, list) and d and first_game is None:
        first_game = d[0].get("GameId")

if first_game:
    for name, path in [("markets_by_game", f"/odds/json/BettingMarkets/{first_game}"),
                       ("markets_by_game_id", f"/odds/json/BettingMarketsByGameID/{first_game}"),
                       ("line_movement", f"/odds/json/GameOddsLineMovement/{first_game}")]:
        note(name, path, lambda d: [{k: m.get(k) for k in ("BettingMarketType", "BettingBetType", "BettingPeriodType", "AnyBetsAvailable")}
                                    | {"books": sorted({o.get("SportsBook") or o.get("Sportsbook") for o in m.get("BettingOutcomes") or []})}
                                    for m in d[:40]] if d and isinstance(d[0], dict) and "BettingMarketType" in d[0] else d[:2])

os.makedirs("probe", exist_ok=True)
json.dump(res, open("probe/sportsdataio.json", "w"), indent=1, default=str)
