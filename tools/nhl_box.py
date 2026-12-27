"""NHL box scores for every finished game: team shots on goal and power plays, and each goalie's
shots faced, saves and minutes.

Writes data/history/nhl_box_<espn year>.json  {event_id: {team_id: {"sog":, "ppg":, "ppo":, "pim":,
                                                                     "g": [[goalie_id, shots_against, saves, minutes], ...]}}}
and data/history/nhl_players.json            {goalie_id: name}
Resumable: games already saved are skipped. Stops after MAXMIN minutes so a run never times out.
Usage: python tools/nhl_box.py [espn_year ...]
"""
import json, os, sys, time, glob
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
from espn import get
ROOT = os.path.join(os.path.dirname(__file__), "..")
H = os.path.join(ROOT, "data", "history")
MAXMIN = float(os.environ.get("MAXMIN", "300"))
T0 = time.time()
PF = os.path.join(H, "nhl_players.json")
players = json.load(open(PF)) if os.path.exists(PF) else {}


def num(x):
    try: return int(str(x).replace("+", ""))
    except Exception: return 0


def mins(x):
    try:
        m, sec = str(x).split(":"); return round(int(m) + int(sec) / 60, 1)
    except Exception: return 0.0


def one(gid):
    d = get(f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={gid}", tries=3)
    out = {}
    for t in d["boxscore"].get("teams") or []:
        s = {x["name"]: x.get("displayValue") for x in t.get("statistics") or []}
        out[t["team"]["id"]] = {"sog": num(s.get("shotsTotal")), "ppg": num(s.get("powerPlayGoals")),
                                "ppo": num(s.get("powerPlayOpportunities")), "pim": num(s.get("penaltyMinutes")), "g": []}
    for p in d["boxscore"].get("players") or []:
        tid = p["team"]["id"]
        for st in p.get("statistics") or []:
            if (st.get("name") or st.get("type")) != "goalies": continue
            keys = st.get("names") or st.get("labels") or []
            for a in st.get("athletes") or []:
                if not a.get("stats"): continue
                v = dict(zip(keys, a["stats"])); ath = a.get("athlete") or {}
                if mins(v.get("TOI")) <= 0: continue
                players[ath["id"]] = ath.get("displayName")
                out.setdefault(tid, {"g": []})["g"].append([ath["id"], num(v.get("SA")), num(v.get("SV")), mins(v.get("TOI"))])
    return out


def main():
    years = [int(x) for x in sys.argv[1:]] or sorted(int(f[-9:-5]) for f in glob.glob(os.path.join(H, "nhl_20*.json")))
    for y in sorted(years, reverse=True):
        hp = os.path.join(H, f"nhl_{y}.json")
        if not os.path.exists(hp): continue
        bp = os.path.join(H, f"nhl_box_{y}.json")
        box = json.load(open(bp)) if os.path.exists(bp) else {}
        todo = [e["id"] for e in json.load(open(hp))["games"] if e.get("completed") and e["id"] not in box and e.get("stype") in (2, 3)]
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
