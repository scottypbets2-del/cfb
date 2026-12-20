"""Which teams were FBS / FCS in each season, from ESPN's standings for that season."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
from espn import get, BASE

def ids(node, out):
    for e in (node.get("standings") or {}).get("entries") or []:
        out.add(str(e["team"]["id"]))
    for ch in node.get("children") or []:
        ids(ch, out)
    return out

res = {}
for s in range(2022, 2027):
    res[s] = {}
    for lvl, gid in (("FBS", 80), ("FCS", 81)):
        d = get(f"{BASE}/v2/sports/football/college-football/standings?group={gid}&season={s}")
        for t in ids(d, set()):
            res[s].setdefault(t, lvl)
    print(s, sum(v == "FBS" for v in res[s].values()), "FBS", sum(v == "FCS" for v in res[s].values()), "FCS")
os.makedirs("probe", exist_ok=True)
json.dump(res, open("probe/levels_by_season.json", "w"))
