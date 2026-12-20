"""Pick two finished CFB games with odds (2025 and 2026) and look for 1st/2nd half lines in every odds feed."""
import json, os, urllib.request, urllib.error, time, collections
KEY = os.environ["SPORTSDATAIO_KEY"].strip()
B = "https://api.sportsdata.io/v3/cfb"
res = {}
def get(path):
    req = urllib.request.Request(f"{B}{path}", headers={"Ocp-Apim-Subscription-Key": KEY})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf8", "replace")[:300]
    except Exception as e: return "err", str(e)[:200]
    finally: time.sleep(1)

picks = []
for season, week in [(2025, 10), (2026, 10)]:
    st, d = get(f"/odds/json/GameOddsByWeek/{season}/{week}")
    print(season, week, st, len(d) if isinstance(d, list) else d)
    good = [g for g in d if isinstance(d, list) and g.get("PregameOdds") and g.get("HomeTeamScore") is not None] if isinstance(d, list) else []
    if good: picks.append(good[len(good) // 2])

for g in picks:
    gid, day = g["GameId"], g["Day"][:10]
    r = {"game": f'{g["AwayTeamName"]} @ {g["HomeTeamName"]}', "day": day, "score": f'{g["AwayTeamScore"]}-{g["HomeTeamScore"]}',
         "pregame_books": len(g["PregameOdds"]), "pregame_types": sorted({o.get("OddType") for o in g["PregameOdds"]}),
         "alt_in_weekly": sorted({o.get("OddType") for o in g.get("AlternateMarketPregameOdds") or []})}
    feeds = {}
    for name, path in [("alt_by_date", f"/odds/json/AlternateMarketGameOddsByDate/{day}"),
                       ("alt_by_week", f"/odds/json/AlternateMarketGameOddsByWeek/{g['Season']}/{g['Week']}"),
                       ("line_movement", f"/odds/json/GameOddsLineMovement/{gid}"),
                       ("alt_line_movement", f"/odds/json/AlternateMarketGameOddsLineMovement/{gid}"),
                       ("markets_by_gameid", f"/odds/json/BettingMarketsByGameID/{gid}"),
                       ("betting_events_by_date", f"/odds/json/BettingEventsByDate/{day}"),
                       ("betting_events_season", f"/odds/json/BettingEvents/{g['Season']}"),
                       ("ingame", f"/odds/json/LiveGameOddsByDate/{day}")]:
        st, d = get(path)
        info = {"status": st}
        if isinstance(d, list):
            rows = [x for x in d if x.get("GameId") == gid or x.get("GameID") == gid] or d
            info["count"] = len(d)
            types = collections.Counter()
            for x in rows[:50]:
                for k in ("AlternateMarketPregameOdds", "PregameOdds", "LiveOdds", "GameOddLineMovement"):
                    for o in x.get(k) or []: types[f'{k}:{o.get("OddType")}'] += 1
                if "BettingPeriodType" in x: types[f'market:{x.get("BettingPeriodType")}|{x.get("BettingMarketType")}'] += 1
            info["types"] = dict(types)
            for x in rows:
                for k in ("AlternateMarketPregameOdds",):
                    halves = [o for o in x.get(k) or [] if "Half" in str(o.get("OddType"))]
                    if halves: info["half_sample"] = halves[:3]; break
            if name.startswith("betting_events"):
                ev = next((x for x in d if x.get("GameID") == gid or x.get("GameId") == gid), None)
                info["event"] = {k: ev.get(k) for k in ("BettingEventID", "Name", "GameID")} if ev else None
                if ev:
                    st2, m = get(f"/odds/json/BettingMarkets/{ev['BettingEventID']}")
                    info["markets"] = {"status": st2, "count": len(m) if isinstance(m, list) else m,
                                       "types": dict(collections.Counter(f'{x.get("BettingPeriodType")}|{x.get("BettingMarketType")}|{x.get("BettingBetType")}' for x in m)) if isinstance(m, list) else None}
        else:
            info["body"] = d
        feeds[name] = info
        print(gid, name, st, info.get("count"), info.get("types"))
    r["feeds"] = feeds
    res[str(gid)] = r
os.makedirs("probe", exist_ok=True)
json.dump(res, open("probe/sportsdataio_halves.json", "w"), indent=1, default=str)
