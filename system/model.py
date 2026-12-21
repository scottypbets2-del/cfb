"""College football prediction model (spreads, totals, projected scores).

Method (from the user's ChatGPT model, Nov 18 2026 workbook):
  FBS power  = 13.31 x (0.30 z SP+ + 0.25 z FPI + 0.15 z FEI + 0.15 z Sagarin + 0.15 z Massey-slot)
  FCS power  = 13.31 x (0.50 z Sagarin + 0.50 z Massey-slot)
  Offense    = FBS 0.70 SP+ off + 0.30 Massey-slot off ; FCS Massey-slot off      (points scale, higher = better)
  Defense    = FBS 0.70 SP+ def + 0.30 Massey-slot def ; FCS Massey-slot def      (points allowed, lower = better)
  Pace       = offensive plays / games (NCAA); missing -> division average (flagged)
  Spread     = away power - home power - 2.5 (0 at neutral sites); negative = home favoured
  Total      = ((AwayOff+HomeDef)/2 + (HomeOff+AwayDef)/2) x (1 + 0.5 (game pace / D-I avg pace - 1))
One change, on purpose: every z-score (FBS and FCS) is measured against the FBS average and spread of that source,
so FCS teams land on the FBS scale (the old workbook centred FCS at 0, rating South Dakota State above Ohio State).
"Massey-slot" = Massey if a Massey file is supplied, otherwise our own score-based ratings (see score_ratings).
"""
import json, os, glob, statistics as st, datetime as dt, math, sys, collections
ROOT = os.path.join(os.path.dirname(__file__), "..")
SET = {"scale": 13.31, "hfa": 2.5, "pace_w": 0.5,
       "fbs_w": {"sp": 0.30, "fpi": 0.25, "fei": 0.15, "sagarin": 0.15, "massey": 0.15},
       "fcs_w": {"sagarin": 0.50, "massey": 0.50}, "od_sp_w": 0.70}


def latest_sources():
    f = sorted(glob.glob(os.path.join(ROOT, "data", "ratings", "sources_*.json")))[-1]
    return json.load(open(f)), f


PRIOR_GAMES = 4.0          # a preseason rating counts like this many games, then fades as real games pile up


def load_prior(season, teams):
    """Preseason starting point for each team, in points vs the average FBS team: {tid: (O, A)}.
    1st choice: Massey preseason exports dropped in data/ratings/preseason/<season>_fbs.csv and <season>_fcs.csv
    (Massey Off/Def are already points above/below average). Otherwise: last season's final score ratings,
    pulled halfway back to the division average (automatic, no files needed)."""
    import csv
    sys.path.insert(0, os.path.dirname(__file__))
    import sources as S
    base = os.path.join(ROOT, "data", "ratings", "preseason", f"{season}")
    if os.path.exists(base + "_fbs.csv"):
        T = S.Teams(); rows = {}
        for lv in ("fbs", "fcs"):
            f = f"{base}_{lv}.csv"
            if not os.path.exists(f): continue
            for r in csv.reader(open(f, encoding="utf-8-sig")):
                if not r or r[0] == "Team" or len(r) < 13: continue
                tid = T.find(r[0], lv.upper()) or T.find(r[0])
                if tid: rows[tid] = (float(r[10]), float(r[12]), lv.upper())
        fb = [v for v in rows.values() if v[2] == "FBS"]
        mo, md = st.mean(v[0] for v in fb), st.mean(v[1] for v in fb)
        return {t: (o - mo, -(d - md)) for t, (o, d, _) in rows.items()}, "Massey preseason"
    if os.path.exists(os.path.join(ROOT, "data", "history", f"cfb_{season - 1}.json")):
        last, _ = score_ratings(season - 1, teams, prior=False)
        grp = collections.defaultdict(list)
        for t, v in last.items(): grp[teams[t]["level"]].append(v)
        dm = {g: (st.mean(x["off"] for x in v), st.mean(x["def"] for x in v)) for g, v in grp.items()}
        mu = st.mean(x["off"] for x in grp["FBS"])
        return {t: (0.5 * (v["off"] - mu) + 0.5 * (dm[teams[t]["level"]][0] - mu),
                    0.5 * (v["def"] - mu) + 0.5 * (dm[teams[t]["level"]][1] - mu)) for t, v in last.items()}, "last season"
    return {}, None


def score_ratings(season, teams, prior=True, through=None):
    """Massey-style ratings from this season's scores: points = mu + O[team] + A[opp] (+/- home), ridge-shrunk.
    O = points scored above average, A = points allowed above average. Solved by alternating least squares."""
    games = [e for e in json.load(open(os.path.join(ROOT, "data", "history", f"cfb_{season}.json")))
             if e.get("completed") and len(e["comps"]) == 2 and all(c.get("score") is not None for c in e["comps"])
             and (through is None or (e.get("date") or "") < through)]
    P, prior_src = load_prior(season, teams) if prior else ({}, None)
    rows = []
    for e in games:
        a, h = (e["comps"] if e["comps"][0]["ha"] == "away" else e["comps"][::-1])
        hv = 0 if e.get("neutral") else 1
        rows.append((h["id"], a["id"], h["score"], hv))      # home offense vs away defense
        rows.append((a["id"], h["id"], a["score"], -hv))
    mu = st.mean(r[2] for r in rows)
    O = {}; A = {}; hfa = 1.25; lam = 3.0
    ids = {r[0] for r in rows} | {r[1] for r in rows}
    for t in ids: O[t] = 0.0; A[t] = 0.0
    by_off = {t: [] for t in ids}; by_def = {t: [] for t in ids}
    for i, r in enumerate(rows): by_off[r[0]].append(r); by_def[r[1]].append(r)
    grp = {t: (teams[t]["level"] if t in teams else "other") for t in ids}      # FBS / FCS / non-D-I
    gm = {"O": collections.defaultdict(float), "A": collections.defaultdict(float)}
    for _ in range(80):
        # each team is shrunk toward its own division's average (not toward 0), so the FBS-FCS gap is not squeezed
        for t in ids:
            rs = by_off[t]
            tgt, w = ((P[t][0], PRIOR_GAMES) if t in P else (gm["O"][grp[t]], lam))
            O[t] = (sum(p - mu - A[d] - hfa * hv for _, d, p, hv in rs) + w * tgt) / (len(rs) + w)
        for t in ids:
            rs = by_def[t]
            tgt, w = ((P[t][1], PRIOR_GAMES) if t in P else (gm["A"][grp[t]], lam))
            A[t] = (sum(p - mu - O[o] - hfa * hv for o, _, p, hv in rs) + w * tgt) / (len(rs) + w)
        for k, D in (("O", O), ("A", A)):
            acc = collections.defaultdict(list)
            for t in ids: acc[grp[t]].append(D[t])
            for g2, v in acc.items(): gm[k][g2] = sum(v) / len(v)
        shift = gm["O"]["FBS"]; mu += shift                      # keep the average FBS team at 0
        for t in ids: O[t] -= shift
        for g2 in gm["O"]: gm["O"][g2] -= shift
        shift = gm["A"]["FBS"]; mu += shift
        for t in ids: A[t] -= shift
        for g2 in gm["A"]: gm["A"][g2] -= shift
    out = {t: {"off": mu + O[t], "def": mu + A[t], "power": O[t] - A[t]} for t in ids if t in teams}
    return out, {"mu": mu, "hfa_half": hfa, "games": len(games), "prior": prior_src, "fcs_gap": gm["O"]["FBS"] - gm["A"]["FBS"] - (gm["O"]["FCS"] - gm["A"]["FCS"])}


def z_against(values, ref_ids):
    ref = [values[t] for t in ref_ids if t in values]
    m, s = st.mean(ref), st.pstdev(ref)
    return {t: (v - m) / s for t, v in values.items()}


def linfit(x, y):
    mx, my = st.mean(x), st.mean(y)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return my - b * mx, b


def build(season=None, massey=None):
    src, path = latest_sources()
    season = season or src["season"]
    T = json.load(open(os.path.join(ROOT, "docs", "data", "teams.json")))["teams"]
    S = {k: v["teams"] for k, v in src["sources"].items()}
    fbs = [t for t, v in T.items() if v["level"] == "FBS"]
    fcs = [t for t, v in T.items() if v["level"] == "FCS"]
    sr, sr_info = score_ratings(season, T)
    mslot = massey or sr                       # {tid: {"power", "off", "def"}}
    vals = {"sp": {t: v["sp"] for t, v in S.get("sp", {}).items()},
            "fpi": {t: v["fpi"] for t, v in S.get("fpi", {}).items()},
            "fei": {t: v["fei"] for t, v in S.get("fei", {}).items()},
            "sagarin": {t: v["predictor"] for t, v in S.get("sagarin", {}).items()},
            "massey": {t: v["power"] for t, v in mslot.items()}}
    Z = {k: z_against(v, fbs) for k, v in vals.items() if v}
    # offense/defense: put the Massey-slot numbers on the SP+ scale (fit on FBS teams that have both)
    both = [t for t in fbs if t in S.get("sp", {}) and t in mslot]
    ao, bo = linfit([mslot[t]["off"] for t in both], [S["sp"][t]["off"] for t in both])
    ad, bd = linfit([mslot[t]["def"] for t in both], [S["sp"][t]["def"] for t in both])
    plays = {**S.get("ncaa_fbs", {}), **S.get("ncaa_fcs", {})}
    pace = {t: v["plays"] / v["games"] for t, v in plays.items() if v["games"]}
    avg = {lv: st.mean(pace[t] for t in ids if t in pace) for lv, ids in (("FBS", fbs), ("FCS", fcs))}
    d1_avg = st.mean(pace[t] for t in fbs + fcs if t in pace)
    teams = {}
    for t, info in T.items():
        lv = info["level"]
        w = SET["fbs_w"] if lv == "FBS" else SET["fcs_w"]
        have = {k: wt for k, wt in w.items() if k in Z and t in Z[k]}
        if not have:
            continue
        C = sum(Z[k][t] * wt for k, wt in have.items()) / sum(have.values())
        mo = ao + bo * mslot[t]["off"] if t in mslot else None
        md = ad + bd * mslot[t]["def"] if t in mslot else None
        sp = S.get("sp", {}).get(t)
        if lv == "FBS" and sp:
            off = SET["od_sp_w"] * sp["off"] + (1 - SET["od_sp_w"]) * (mo if mo is not None else sp["off"])
            de = SET["od_sp_w"] * sp["def"] + (1 - SET["od_sp_w"]) * (md if md is not None else sp["def"])
        else:
            off, de = mo, md
        teams[t] = {"name": info["name"], "short": info["short"], "level": lv, "logo": info.get("logo"),
                    "power": round(C * SET["scale"], 3), "off": None if off is None else round(off, 3),
                    "def": None if de is None else round(de, 3),
                    "pace": round(pace.get(t, avg[lv]), 3), "pace_est": t not in pace,
                    "sources": sorted(have), "missing": sorted(set(w) - set(have))}
    meta = {"season": season, "sources_file": os.path.basename(path), "sources_asof": {k: v.get("asof") for k, v in src["sources"].items()},
            "d1_avg_pace": d1_avg, "avg_pace": avg, "score_model": sr_info, "massey_slot": "massey" if massey else "score-based",
            "od_fit": {"off": [ao, bo], "def": [ad, bd]}, "settings": SET}
    return teams, meta


def project(away, home, neutral, meta):
    hfa = 0 if neutral else SET["hfa"]
    spread = away["power"] - home["power"] - hfa                     # home team's number
    out = {"home_spread": spread}
    if None not in (away["off"], away["def"], home["off"], home["def"]):
        base = (away["off"] + home["def"]) / 2 + (home["off"] + away["def"]) / 2
        mult = 1 + SET["pace_w"] * (((away["pace"] + home["pace"]) / 2) / meta["d1_avg_pace"] - 1)
        total = base * mult
        out.update(total=total, home_score=(total - spread) / 2, away_score=(total + spread) / 2)
    return out


if __name__ == "__main__":
    teams, meta = build()
    fb = sorted((v for v in teams.values() if v["level"] == "FBS"), key=lambda v: -v["power"])
    fc = sorted((v for v in teams.values() if v["level"] == "FCS"), key=lambda v: -v["power"])
    for v in fb[:8] + fb[-3:]: print("FBS", v["short"], v["power"], v["off"], v["def"], round(v["pace"], 1), v["missing"])
    for v in fc[:6] + fc[-2:]: print("FCS", v["short"], v["power"], v["off"], v["def"], round(v["pace"], 1), v["missing"])
    print(json.dumps({k: meta[k] for k in ("d1_avg_pace", "avg_pace", "score_model", "od_fit")}, default=str))
    print(len(teams), "teams rated")
