"""NBA box scores for every finished game: who played, minutes, plus/minus, starters,
and the team numbers needed for possessions (FGA, FTA, offensive rebounds, turnovers).

Writes data/history/nba_box_<espn year>.json  {event_id: {team_id: {"p": [[player_id, min, plus_minus, starter], ...],
                                                                     "fga":, "fta":, "orb":, "tov":, "pts":}}}
and data/history/nba_players.json            {player_id: name}
Resumable: games already saved are skipped. Stops after MAXMIN minutes so a run never times out.
Usage: python tools/nba_box.py [espn_year ...]
"""
import json, os, sys, time, glob
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
from espn import get
ROOT = os.path.join(os.path.dirname(__file__), "..")
H = os.path.join(ROOT, "data", "history")
MAXMIN = float(os.environ.get("MAXMIN", "300"))
T0 = time.time()
PF = os.path.join(H, "nba_players.json")
players = json.load(open(PF)) if os.path.exists(PF) else {}


def num(x):
    try: return int(str(x).replace("+", ""))
    except Exception: return 0


def one(gid):
    d = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={gid}", tries=3)
    out = {}
    tstat = {}
    for t in d["boxscore"].get("teams") or []:
        s = {x["name"]: x.get("displayValue") for x in t.get("statistics") or []}
        fg = (s.get("fieldGoalsMade-fieldGoalsAttempted") or "0-0").split("-")
        ft = (s.get("freeThrowsMade-freeThrowsAttempted") or "0-0").split("-")
        tstat[t["team"]["id"]] = {"fga": num(fg[1]), "fta": num(ft[1]), "orb": num(s.get("offensiveRebounds")),
                                 "tov": num(s.get("totalTurnovers") or s.get("turnovers"))}
    for p in d["boxscore"].get("players") or []:
        tid = p["team"]["id"]
        st = (p.get("statistics") or [{}])[0]
        keys = st.get("names") or st.get("labels") or []
        rows, pts = [], 0
        for a in st.get("athletes") or []:
            ath = a.get("athlete") or {}
            if not a.get("stats"):
                continue
            v = dict(zip(keys, a["stats"]))
            mins = num(v.get("MIN"))
            if mins <= 0:
                continue
            players[ath["id"]] = ath.get("displayName")
            rows.append([ath["id"], mins, num(v.get("+/-")), 1 if a.get("starter") else 0])
            pts += num(v.get("PTS"))
        out[tid] = {"p": rows, "pts": pts, **tstat.get(tid, {})}
    return out


def main():
    years = [int(x) for x in sys.argv[1:]] or sorted(int(f[-9:-5]) for f in glob.glob(os.path.join(H, "nba_2*.json")))
    for y in sorted(years, reverse=True):
        hp = os.path.join(H, f"nba_{y}.json")
        if not os.path.exists(hp): continue
        bp = os.path.join(H, f"nba_box_{y}.json")
        box = json.load(open(bp)) if os.path.exists(bp) else {}
        todo = [e["id"] for e in json.load(open(hp))["games"] if e.get("completed") and e["id"] not in box and e.get("stype") in (2, 3, 5)]
        print(y, len(box), "saved,", len(todo), "to get", flush=True)
        n = 0
        for gid in todo:
            if (time.time() - T0) / 60 > MAXMIN:
                print("time limit"); break
            try:
                r = one(gid)
                if len(r) == 2: box[gid] = r
            except Exception as e:
                print(" ", gid, e, file=sys.stderr)
            n += 1
            if n % 200 == 0:
                json.dump(box, open(bp, "w"), separators=(",", ":")); json.dump(players, open(PF, "w"), separators=(",", ":"))
                print(f"  {y}: {len(box)} saved", flush=True)
            time.sleep(0.1)
        json.dump(box, open(bp, "w"), separators=(",", ":")); json.dump(players, open(PF, "w"), separators=(",", ":"))
        print(y, "done:", len(box), flush=True)


if __name__ == "__main__":
    main()
