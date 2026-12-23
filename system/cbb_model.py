"""College basketball prediction model — the user's Nov 16 workbook, rebuilt.

  Power   = composite z (KenPom 30%, Torvik 25%, EvanMiya 20%, Massey slot 15%, BPI 10%; population z over D-I)
            x population SD of KenPom net x blended tempo / 100
  Off/Def/Tempo = 60% KenPom + 40% Torvik
  Spread  : home margin = home power - away power + 3.0 (0 on a neutral court)
  Total   : possessions = average of the two tempos; each side's efficiency = its offense x opponent defense / 105;
            total = (away eff + home eff) x possessions / 100
  Scores  : (total +/- margin) / 2, so they add to the total and differ by the margin.

Writes docs/data/cbb/ratings.json (team ratings) and data/ratings/cbb/model_<date>.json (snapshot).
Usage: python system/cbb_model.py [--check]   (--check compares with the Nov 16 workbook)"""
import json, os, sys, glob, statistics as st, datetime as dt

ROOT = os.path.join(os.path.dirname(__file__), "..")
DIR = os.path.join(ROOT, "data", "ratings", "cbb")
SET = {"w": {"kp": .30, "tv": .25, "em": .20, "own": .15, "bpi": .10}, "eff_kp": .60, "eff_tv": .40,
       "nat_avg": 105.0, "hca": 3.0}
NET = {"kp": "kp_net", "tv": "tv_net", "em": "em_net", "own": "own", "bpi": "bpi"}


def ratings(src, settings=SET):
    """src: {tid: {...source fields}} -> {tid: {power, off, def, tempo, z}}"""
    stats = {}
    for k, f in NET.items():
        v = [t[f] for t in src.values() if t.get(f) is not None]
        stats[k] = (st.fmean(v), st.pstdev(v))
    kp_sd = stats["kp"][1]
    out = {}
    for tid, t in src.items():
        zs = {k: (t[f] - stats[k][0]) / stats[k][1] for k, f in NET.items() if t.get(f) is not None}
        if not zs:
            continue
        wsum = sum(settings["w"][k] for k in zs)            # a team missing a source: the rest are scaled up
        cz = sum(settings["w"][k] * z for k, z in zs.items()) / wsum
        def blend(a, b):
            x, y = t.get(a), t.get(b)
            if x is None: return y
            if y is None: return x
            return x * settings["eff_kp"] + y * settings["eff_tv"]
        tempo = blend("kp_t", "tv_t") or 68.0
        out[tid] = {"power": cz * kp_sd * tempo / 100, "off": blend("kp_o", "tv_o"), "def": blend("kp_d", "tv_d"),
                    "tempo": tempo, "z": cz, "sources": len(zs)}
    return out


def project(away, home, neutral, settings=SET):
    hca = 0.0 if neutral else settings["hca"]
    margin = home["power"] - away["power"] + hca
    poss = (away["tempo"] + home["tempo"]) / 2
    ae = away["off"] * home["def"] / settings["nat_avg"]
    he = home["off"] * away["def"] / settings["nat_avg"]
    total = (ae + he) * poss / 100
    return {"home_spread": -margin, "total": total, "home_score": (total + margin) / 2,
            "away_score": (total - margin) / 2, "possessions": poss}


def check():
    B = json.load(open(os.path.join(DIR, "benchmark_2026-11-16.json")))["teams"]
    src = {k: {"kp_net": v["KenPom Net"], "kp_o": v["KP AdjO"], "kp_d": v["KP AdjD"], "kp_t": v["KP Tempo"],
               "tv_net": v["Torvik Net"], "tv_o": v["Torvik AdjO"], "tv_d": v["Torvik AdjD"], "tv_t": v["Torvik Tempo"],
               "em_net": v["EvanMiya Net"], "own": v["Massey Power"], "bpi": v["ESPN BPI"]} for k, v in B.items()}
    R = ratings(src)
    err = max(abs(R[k]["power"] - B[k]["Power Rating"]) for k in B)
    print(f"check vs Nov 16 workbook: {len(R)} teams, largest power difference {err:.2e}")
    a, h = R["150"], R["57"]      # Duke at Florida, example
    print("Duke @ Florida:", {k: round(v, 2) for k, v in project(a, h, False).items()})


def main():
    if "--check" in sys.argv:
        return check()
    snaps = sorted(glob.glob(os.path.join(DIR, "sources_*.json")))
    S = json.load(open(snaps[-1]))
    R = ratings(S["teams"])
    teams = json.load(open(os.path.join(ROOT, "docs", "data", "cbb", "teams.json")))["teams"]
    rows = sorted(({"id": k, "name": teams.get(k, {}).get("short"), "conf": teams.get(k, {}).get("conf"),
                    **{x: round(v[x], 2) for x in ("power", "off", "def", "tempo")}, "sources": v["sources"]}
                   for k, v in R.items()), key=lambda r: -r["power"])
    out = {"date": S["date"], "updated": S["updated"], "stale": S.get("stale", []), "settings": SET, "teams": rows}
    json.dump(out, open(os.path.join(ROOT, "docs", "data", "cbb", "ratings.json"), "w"), separators=(",", ":"))
    json.dump(out, open(os.path.join(DIR, f"model_{S['date']}.json"), "w"), separators=(",", ":"))
    print(f"cbb ratings {S['date']}: {len(rows)} teams, top: " + ", ".join(f"{r['name']} {r['power']:+.1f}" for r in rows[:5])
          + (f" | stale: {S['stale']}" if S.get("stale") else ""))


if __name__ == "__main__":
    main()
