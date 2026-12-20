"""NBA and CBB: pick finished games on two dates and look for 1st/2nd half lines (pre-game and in-game)."""
import json, os, urllib.request, urllib.error, time, collections
KEY = os.environ["SPORTSDATAIO_KEY"].strip()
def get(sport, p):
    req = urllib.request.Request(f"https://api.sportsdata.io/v3/{sport}{p}", headers={"Ocp-Apim-Subscription-Key": KEY})
    try:
        with urllib.request.urlopen(req, timeout=90) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf8", "replace")[:250]
    except Exception as e: return "err", str(e)[:200]
    finally: time.sleep(1)
res = {}
for sport, dates in [("nba", ["2026-02-10", "2026-12-08", "2025-12-09"]), ("cbb", ["2026-02-10", "2026-12-08", "2025-12-09"])]:
    for day in dates:
        key = f"{sport}_{day}"; r = res[key] = {}
        st, d = get(sport, f"/odds/json/GameOddsByDate/{day}")
        r["status"] = st
        if not isinstance(d, list): r["body"] = d; print(key, st, d); continue
        good = [g for g in d if g.get("PregameOdds") and g.get("HomeTeamScore") is not None]
        r["games"] = len(d); r["with_odds"] = len(good)
        print(key, st, len(d), len(good))
        if not good: continue
        g = good[len(good) // 3]; gid = g["GameId"]
        r["game"] = f'{g.get("AwayTeamName")} @ {g.get("HomeTeamName")} {g.get("AwayTeamScore")}-{g.get("HomeTeamScore")} {g.get("DateTime")}'
        st, lm = get(sport, f"/odds/json/GameOddsLineMovement/{gid}")
        if isinstance(lm, list) and lm:
            x = lm[0]; grp = collections.defaultdict(list)
            for k in ("PregameOdds", "AlternateMarketPregameOdds", "LiveOdds"):
                for o in x.get(k) or []: grp[(k, o.get("OddType"), o.get("SportsbookId"))].append(o)
            r["line_movement"] = [{"feed": k[0], "type": k[1], "book": k[2], "n": len(v),
                                   "times": sorted(str(o.get("Updated") or o.get("Created")) for o in v)[-1:] + sorted(str(o.get("Created")) for o in v)[:1]}
                                  for k, v in grp.items()]
        else: r["line_movement"] = [st, str(lm)[:200]]
        st, mk = get(sport, f"/odds/json/BettingMarketsByGameID/{gid}")
        if isinstance(mk, list):
            half = [m for m in mk if "Half" in str(m.get("BettingPeriodType")) and m.get("BettingMarketType") == "Game Line"]
            r["markets_total"] = len(mk)
            r["half_markets"] = [{"period": m["BettingPeriodType"], "bet": m.get("BettingBetType"), "created": m.get("Created"),
                                  "outcomes": len(m.get("BettingOutcomes") or []),
                                  "books": sorted({str((o.get("SportsBook") or {}).get("SportsbookID") if isinstance(o.get("SportsBook"), dict) else o.get("SportsbookID")) for o in m.get("BettingOutcomes") or []})} for m in half]
        else: r["markets"] = [st, str(mk)[:200]]
        st, live = get(sport, f"/odds/json/LiveGameOddsByDate/{day}")
        r["live_by_date"] = st if not isinstance(live, list) else {"games": len(live), "types": dict(collections.Counter(o.get("OddType") for x in live for o in (x.get("LiveOdds") or [])))}
json.dump(res, open("probe/sportsdataio_hoops.json", "w"), indent=1, default=str)
