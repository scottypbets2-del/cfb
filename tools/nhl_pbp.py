"""NHL play-by-play shots for every regular-season and playoff game, from the NHL's public API (api-web.nhle.com).

Writes data/history/nhl_pbp_<espn year>.json
  {espn_game_id: {"nhl": nhl_game_id, "home": nhl_team_id, "away": nhl_team_id,
                  "s": [[period, seconds, home_shot(1/0), ev, x, y, zone, shot_type, situation, goalie_id, shooter_id], ...]}}
  ev: G goal, S shot on goal, M missed, B blocked.  situation: NHL code, e.g. "1551" (away goalie, away skaters, home skaters, home goalie)
and data/history/nhl_pbp_goalies.json {nhl_goalie_id: name}.
Resumable; stops after MAXMIN minutes. Usage: python tools/nhl_pbp.py [espn_year ...]
"""
import json, os, sys, time, glob, datetime as dt, urllib.request
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.join(os.path.dirname(__file__), "..")
H = os.path.join(ROOT, "data", "history")
MAXMIN = float(os.environ.get("MAXMIN", "300")); T0 = time.time()
GF = os.path.join(H, "nhl_pbp_goalies.json")
goalies = json.load(open(GF)) if os.path.exists(GF) else {}
EV = {"goal": "G", "shot-on-goal": "S", "missed-shot": "M", "blocked-shot": "B"}


def get(u, tries=4):
    for k in range(tries):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
        except Exception as e:
            if k == tries - 1: raise
            time.sleep(2 + 3 * k)


def secs(t):
    m, s = t.split(":"); return int(m) * 60 + int(s)


def pbp(nid):
    p = get(f"https://api-web.nhle.com/v1/gamecenter/{nid}/play-by-play")
    hid = p["homeTeam"]["id"]
    team_of = {r["playerId"]: r["teamId"] for r in p.get("rosterSpots") or []}
    for r in p.get("rosterSpots") or []:
        if r.get("positionCode") == "G":
            goalies[str(r["playerId"])] = f'{r["firstName"]["default"]} {r["lastName"]["default"]}'
    out = []
    for e in p.get("plays") or []:
        k = EV.get(e.get("typeDescKey"))
        if not k: continue
        d = e.get("details") or {}
        per = (e.get("periodDescriptor") or {}).get("number", 0)
        if per >= 5: continue                                   # shootout
        shooter = d.get("shootingPlayerId") or d.get("scoringPlayerId")
        own = team_of.get(shooter, d.get("eventOwnerTeamId"))     # shooter's team (a blocked shot's owner can be the blocker)
        home_shot = 1 if own == hid else 0
        out.append([per, secs(e.get("timeInPeriod", "0:00")), home_shot, k, d.get("xCoord"), d.get("yCoord"), d.get("zoneCode"),
                    d.get("shotType"), e.get("situationCode"), d.get("goalieInNetId"), shooter])
    return {"nhl": nid, "home": hid, "away": p["awayTeam"]["id"], "hname": p["homeTeam"].get("commonName", {}).get("default"),
            "aname": p["awayTeam"].get("commonName", {}).get("default"), "start": p.get("startTimeUTC"), "s": out}


def nhl_games(y):
    """all NHL game ids (types 2, 3) for ESPN year y = season (y-1)-y"""
    out = {}
    d = dt.date(y - 1, 9, 25)
    while d < dt.date(y, 7, 5):
        s = get(f"https://api-web.nhle.com/v1/schedule/{d.isoformat()}")
        for day in s.get("gameWeek") or []:
            for g in day.get("games") or []:
                if g.get("gameType") in (2, 3) and g.get("gameState") in ("OFF", "FINAL"):
                    out[g["id"]] = g
        d += dt.timedelta(days=7)
    return out


def norm(s):
    return "".join(c for c in (s or "").lower() if c.isalnum())


def main():
    years = [int(x) for x in sys.argv[1:]] or [2023, 2024, 2025, 2026, 2027]
    for y in years:
        hp = os.path.join(H, f"nhl_{y}.json")
        if not os.path.exists(hp): continue
        espn = [e for e in json.load(open(hp))["games"] if e.get("completed") and e.get("stype") in (2, 3) and len(e["comps"]) == 2]
        op = os.path.join(H, f"nhl_pbp_{y}.json")
        store = json.load(open(op)) if os.path.exists(op) else {}
        done_nhl = {v["nhl"] for v in store.values()}
        NG = nhl_games(y)
        todo = [nid for nid in NG if nid not in done_nhl]
        print(f"{y}: {len(NG)} NHL games, {len(todo)} to fetch, {len(espn)} ESPN games")
        # ESPN lookup: (date, home short name) -> espn id ; times within 6 hours
        idx = []
        for e in espn:
            c = {x["ha"]: x for x in e["comps"]}
            if "home" not in c: continue
            idx.append((dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")), e["id"],
                        {norm(c["home"].get("short")), norm(c["home"].get("loc")), norm(c["home"].get("name"))},
                        {norm(c["away"].get("short")), norm(c["away"].get("loc")), norm(c["away"].get("name"))}))
        def match(g):
            t = dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
            best = None
            for tt, eid, hn, an in idx:
                if abs((tt - t).total_seconds()) > 6 * 3600: continue
                hs = norm(g["hname"]) in hn or any(norm(g["hname"]) in x or x in norm(g["hname"]) for x in hn if x)
                as_ = norm(g["aname"]) in an or any(norm(g["aname"]) in x or x in norm(g["aname"]) for x in an if x)
                if hs and as_: return eid
                if hs or as_: best = best or eid
            return best
        miss = 0
        with ThreadPoolExecutor(6) as ex:
            for i in range(0, len(todo), 60):
                if (time.time() - T0) / 60 > MAXMIN: print("time limit"); break
                for r in ex.map(lambda n: (n, pbp(n)), todo[i:i + 60]):
                    nid, g = r
                    eid = match(g)
                    if not eid: miss += 1; continue
                    store[eid] = g
                json.dump(store, open(op, "w"), separators=(",", ":"))
                json.dump(goalies, open(GF, "w"), separators=(",", ":"))
                print(f"  {y}: {len(store)} saved, {miss} unmatched")
        json.dump(store, open(op, "w"), separators=(",", ":"))
        json.dump(goalies, open(GF, "w"), separators=(",", ":"))
        print(f"{y} done: {len(store)} games, {miss} unmatched")


if __name__ == "__main__":
    main()
