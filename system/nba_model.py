"""NBA prediction model ("My Model" for the NBA).

Three parts:
  1. Player ratings (70% of our own number): every box score since 2022-23 (data/history/nba_box_*.json).
     Each team's points in a game = league level + home edge + back-to-back + 3-in-4-nights
       + its players' offense ratings (weighted by minutes share) - the opponent players' defense ratings.
     Ridge regression, recency half-life 120 days. Tonight's lineup = players who played for the team in the
     last 15 days, minus anyone ESPN's injury report lists as Out (Day-To-Day counts half), with each
     player's recent average minutes.
  2. Team ratings (30% of our own number): margin and points ratings from game results (half-life 60 days).
  3. ESPN's NBA Basketball Power Index (BPI): 30% of the final spread.

Spread (home) = -(0.7 * our margin + 0.3 * BPI margin);  total = our total.

Backtest of parts 1+2 on 2023-24 to 2025-26 (ratings from games before each day; lineups = who actually played,
so somewhat better than live): margin MAE 11.07 vs closing line 10.78; 5-10 point gaps ATS 252-226,
10+ point gaps 20-7; totals about break-even. BPI has no history to backtest.

Writes docs/data/nba/ratings.json (teams, tonight's lineups, settings) and data/ratings/nba/model_<date>.json.
Usage: python system/nba_model.py
"""
import json, os, sys, glob, datetime as dt
import numpy as np
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))

SET = {"half_life": 60, "ridge": 1.0, "level_half_life": 7, "total_bias": -0.8, "w_own": 0.7, "w_bpi": 0.3,
       "p_half_life": 120, "p_ridge": 6.0, "p_min_half_life": 20, "p_total_bias": -1.0, "w_player": 0.7,
       "onoff_half_life": 180, "onoff_prior_min": 400, "w_lineup": 0.25}
OUT = os.path.join(ROOT, "docs", "data", "nba", "ratings.json")


def et_day(s):
    return (dt.datetime.fromisoformat(s.replace("Z", "+00:00")) - dt.timedelta(hours=5)).date()


def games():
    """Finished NBA games between two NBA teams, oldest first."""
    teams = set(json.load(open(os.path.join(ROOT, "docs", "data", "nba", "teams.json")))["teams"])
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "history", "nba_20*.json"))):
        for e in json.load(open(f))["games"]:
            c = {x["ha"]: x for x in e["comps"]}
            if not e.get("completed") or len(e["comps"]) != 2 or e.get("stype") not in (2, 3, 5):
                continue
            if "home" not in c:          # neutral site: ESPN still lists a home side in "ha"; fall back to order
                c = {"home": e["comps"][0], "away": e["comps"][1]}
            h, a = c["home"], c.get("away") or [x for x in e["comps"] if x is not c["home"]][0]
            if h["id"] not in teams or a["id"] not in teams or h.get("score") is None or a.get("score") is None:
                continue
            out.append({"id": e["id"], "day": et_day(e["date"]), "home": h["id"], "away": a["id"],
                        "neutral": bool(e.get("neutral")), "hs": int(h["score"]), "as": int(a["score"])})
    out.sort(key=lambda r: r["day"])
    return out


def last_played(G):
    """Each team's dates played, to spot back-to-backs."""
    d = {}
    for r in G:
        d.setdefault(r["home"], set()).add(r["day"]); d.setdefault(r["away"], set()).add(r["day"])
    return d


def b2b(played, team, day):
    return 1 if (day - dt.timedelta(days=1)) in played.get(team, ()) else 0


def fit(G, day, S=SET):
    played = last_played(G)
    teams = sorted({r["home"] for r in G} | {r["away"] for r in G})
    idx = {t: i for i, t in enumerate(teams)}; n = len(teams)
    X, y, w, Xp, yp = [], [], [], [], []
    for r in G:
        if r["day"] >= day: continue
        wt = 0.5 ** ((day - r["day"]).days / S["half_life"])
        if wt < 0.01: continue
        h, a = idx[r["home"]], idx[r["away"]]
        bh, ba = b2b(played, r["home"], r["day"]), b2b(played, r["away"], r["day"])
        nh = 0 if r["neutral"] else 1
        x = np.zeros(n + 2); x[h] += 1; x[a] -= 1; x[n] = nh; x[n + 1] = ba - bh
        X.append(x); y.append(r["hs"] - r["as"]); w.append(wt)
        for o, d_, pts, home, bb in ((h, a, r["hs"], 1, bh), (a, h, r["as"], 0, ba)):
            z = np.zeros(2 * n + 3); z[o] = 1; z[n + d_] = -1; z[2 * n] = 1; z[2 * n + 1] = home * nh; z[2 * n + 2] = bb
            Xp.append(z); yp.append(pts)
    X, y, w = np.array(X), np.array(y, float), np.array(w)
    reg = np.eye(n + 2) * S["ridge"]; reg[n, n] = reg[n + 1, n + 1] = 1e-6
    beta = np.linalg.solve(X.T @ (X * w[:, None]) + reg, X.T @ (w * y))
    Xp, yp, wp = np.array(Xp), np.array(yp, float), np.repeat(w, 2)
    reg = np.eye(2 * n + 3) * S["ridge"]; reg[2 * n:, 2 * n:] = np.eye(3) * 1e-6
    gam = np.linalg.solve(Xp.T @ (Xp * wp[:, None]) + reg, Xp.T @ (wp * yp))
    past = [r for r in G if r["day"] < day]
    tot = np.array([r["hs"] + r["as"] for r in past], float)
    age = np.array([(day - r["day"]).days for r in past], float)
    lvl = lambda hl: float((0.5 ** (age / hl) * tot).sum() / (0.5 ** (age / hl)).sum())
    return {"teams": {t: {"own": float(beta[i]), "off": float(gam[i]), "def": float(gam[n + i])} for t, i in idx.items()},
            "hca": float(beta[n]), "b2b": float(beta[n + 1]), "mu": float(gam[2 * n]), "home_pts": float(gam[2 * n + 1]),
            "b2b_pts": float(gam[2 * n + 2]), "level_adj": lvl(S["level_half_life"]) - lvl(S["half_life"])}


def bpi():
    from espn import get
    d = get("https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/nba/powerindex?region=us&lang=en&limit=40")
    names = d["categories"][0]["names"]
    out = {}
    for t in d.get("teams") or []:
        vals = next((c.get("values") for c in t.get("categories") or [] if c.get("name") == "bpi"), None)
        if vals:
            v = dict(zip(names, vals))
            out[str(t["team"]["id"])] = {"bpi": v.get("bpi"), "off": v.get("bpioffense"), "def": v.get("bpidefense")}
    return out


def box_games():
    """Box scores joined to game dates: [(day, event_id, home_id, away_id, neutral, box)]."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "history", "nba_20*.json"))):
        bp = f.replace("nba_20", "nba_box_20")
        if not os.path.exists(bp): continue
        box = json.load(open(bp))
        for e in json.load(open(f))["games"]:
            b = box.get(e["id"])
            if not b or len(b) != 2: continue
            c = {x["ha"]: x for x in e["comps"]}
            if "home" not in c: c = {"home": e["comps"][0], "away": e["comps"][1]}
            out.append({"day": et_day(e["date"]), "id": e["id"], "home": c["home"]["id"], "away": c["away"]["id"],
                        "neutral": bool(e.get("neutral")), "hs": int(c["home"]["score"]), "as": int(c["away"]["score"]), "box": b})
    out.sort(key=lambda r: r["day"])
    return out


def three_in_four(played, team, day):
    return 1 if sum((day - dt.timedelta(days=k)) in played.get(team, ()) for k in (1, 2, 3)) >= 2 else 0


def fit_players(BG, day, played, S=SET):
    from scipy.sparse import csr_matrix, diags
    from scipy.sparse.linalg import spsolve
    tr = [r for r in BG if r["day"] < day]
    pids = sorted({p[0] for r in tr for t in r["box"].values() for p in t["p"]})
    pi = {p: i for i, p in enumerate(pids)}; P = len(pids)
    rows, cols, vals, y, w = [], [], [], [], []
    k = 0
    for r in tr:
        wt = 0.5 ** ((day - r["day"]).days / S["p_half_life"])
        if wt < 0.02: continue
        nh = 0 if r["neutral"] else 1
        for side, opp, pts in (("home", "away", r["hs"]), ("away", "home", r["as"])):
            me, op = r["box"].get(r[side]), r["box"].get(r[opp])
            if not me or not op: continue
            tm = sum(p[1] for p in me["p"]) or 1; to = sum(p[1] for p in op["p"]) or 1
            for p in me["p"]: rows.append(k); cols.append(pi[p[0]]); vals.append(5.0 * p[1] / tm)
            for p in op["p"]: rows.append(k); cols.append(P + pi[p[0]]); vals.append(-5.0 * p[1] / to)
            rows += [k] * 4; cols += [2 * P, 2 * P + 1, 2 * P + 2, 2 * P + 3]
            vals += [1.0, float(nh * (side == "home")), float(b2b(played, r[side], r["day"])), float(three_in_four(played, r[side], r["day"]))]
            y.append(pts); w.append(wt); k += 1
    X = csr_matrix((vals, (rows, cols)), shape=(k, 2 * P + 4))
    reg = np.full(2 * P + 4, S["p_ridge"]); reg[2 * P:] = 1e-6
    wv = np.array(w)
    beta = spsolve((X.T @ diags(wv) @ X + diags(reg)).tocsc(), X.T @ (wv * np.array(y, float)))
    mins, last_team = {}, {}
    acc = {}
    for r in tr:
        wt = 0.5 ** ((day - r["day"]).days / S["p_min_half_life"])
        for tid, t in r["box"].items():
            for p in t["p"]:
                a = acc.setdefault(p[0], [0.0, 0.0]); a[0] += wt * p[1]; a[1] += wt
                last_team[p[0]] = (tid, r["day"])
    mins = {p: a / b for p, (a, b) in acc.items() if b > 0}
    return {"off": {p: float(beta[i]) for p, i in pi.items()}, "def": {p: float(beta[P + i]) for p, i in pi.items()},
            "mu": float(beta[2 * P]), "home": float(beta[2 * P + 1]), "b2b": float(beta[2 * P + 2]), "t34": float(beta[2 * P + 3]),
            "mins": mins, "last_team": last_team}


def onoff_values(BG, day, S=SET):
    """Each player's on/off per 48 minutes: team margin with him on the floor minus with him off,
    minutes- and recency-weighted, shrunk toward 0 by 400 minutes of average play."""
    acc = {}
    for r in BG:
        if r["day"] >= day: continue
        w = 0.5 ** ((day - r["day"]).days / S["onoff_half_life"])
        if w < 0.03: continue
        for side in ("home", "away"):
            t = r["box"][r[side]]; Lg = sum(p[1] for p in t["p"]) / 5 or 48
            margin = (r["hs"] - r["as"]) * (1 if side == "home" else -1)
            for pid, m, pm, st in t["p"]:
                if m < 4 or Lg - m < 4: continue
                oo = pm / m * 48 - (margin - pm) / (Lg - m) * 48
                a = acc.setdefault(pid, [0.0, 0.0]); a[0] += w * m * oo; a[1] += w * m
    return {p: a / (b + S["onoff_prior_min"]) for p, (a, b) in acc.items()}


def usual_minutes(BG, day, H=20):
    """team -> {player: recency-weighted minutes per team game, 0 for games he missed} over the last 60 days"""
    tg, pm_ = {}, {}
    for r in BG:
        if r["day"] >= day or (day - r["day"]).days > 60: continue
        w = 0.5 ** ((day - r["day"]).days / H)
        for tid, t in r["box"].items():
            tg[tid] = tg.get(tid, 0) + w
            d = pm_.setdefault(tid, {})
            for pid, m, _, _ in t["p"]: d[pid] = d.get(pid, 0) + w * m
    return {t: {p: v / tg[t] for p, v in d.items()} for t, d in pm_.items()}


def injuries():
    from espn import get
    d = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries")
    out = {}
    for t in d.get("injuries") or []:
        for i in t.get("injuries") or []:
            href = next((l["href"] for l in (i.get("athlete") or {}).get("links") or [] if "/id/" in l.get("href", "")), "")
            pid = href.split("/id/")[1].split("/")[0] if "/id/" in href else None
            if pid: out[pid] = i.get("status")
    return out


def lineups(PM, day, inj, names, V=None, U=None, force=None):
    """Each team's expected players tonight with minutes share, the lineup's offense/defense rating and
    its on/off adjustment vs the team's usual minutes. force = {player_id: 0 or 1} overrides the injury report."""
    out = {}
    V, U, force = V or {}, U or {}, force or {}
    for pid, (tid, last) in PM["last_team"].items():
        if (day - last).days > 15 or pid not in PM["off"]: continue
        st = inj.get(pid)
        if pid in force: f = float(force[pid])
        elif st == "Out": f = 0.0
        elif st and st != "Active": f = 0.5
        else: f = 1.0
        out.setdefault(tid, []).append({"id": pid, "name": names.get(pid), "min": round(PM["mins"].get(pid, 0), 1), "status": st, "f": f})
    res = {}
    for tid, pl in out.items():
        tot = sum(p["min"] * p["f"] for p in pl) or 1
        off = sum(5 * p["min"] * p["f"] / tot * PM["off"][p["id"]] for p in pl)
        de = sum(5 * p["min"] * p["f"] / tot * PM["def"][p["id"]] for p in pl)
        tonight = {p["id"]: 240 * p["min"] * p["f"] / tot for p in pl}
        base = U.get(tid, {})
        adj = sum(V.get(k, 0) * (tonight.get(k, 0) - base.get(k, 0)) / 48 for k in set(base) | set(tonight))
        pl.sort(key=lambda p: -p["min"])
        res[tid] = {"p_off": off, "p_def": de, "lineup_adj": adj,
                    "players": [{k: v for k, v in p.items() if k != "f"} for p in pl if p["min"] >= 5]}
    return res


def project(R, away, home, neutral=False, b2b_away=0, b2b_home=0, t34_away=0, t34_home=0):
    """R = ratings.json content. Returns home spread (negative = home favoured), total and scores."""
    A, H = R["teams"][away], R["teams"][home]
    nh = 0 if neutral else 1
    own = H["own"] - A["own"]
    have_bpi = H.get("bpi") is not None and A.get("bpi") is not None
    edges = R["hca"] * nh + R["b2b"] * (b2b_away - b2b_home)
    t_margin = own + edges
    ph = R["mu"] + H["off"] - A["def"] + R["home_pts"] * nh + R["b2b_pts"] * b2b_home
    pa = R["mu"] + A["off"] - H["def"] + R["b2b_pts"] * b2b_away
    t_total = ph + pa + R["level_adj"] + R["total_bias"]
    if H.get("p_off") is not None and A.get("p_off") is not None:      # player ratings with tonight's lineups
        P = R["player"]
        qh = P["mu"] + H["p_off"] - A["p_def"] + P["home"] * nh + P["b2b"] * b2b_home + P["t34"] * t34_home
        qa = P["mu"] + A["p_off"] - H["p_def"] + P["b2b"] * b2b_away + P["t34"] * t34_away
        wp = R["w_player"]
        o_margin = wp * (qh - qa) + (1 - wp) * t_margin
        total = wp * (qh + qa + P["level_adj"] + R["p_total_bias"]) + (1 - wp) * t_total
    else:
        o_margin, total = t_margin, t_total
    margin = R["w_own"] * o_margin + R["w_bpi"] * ((H["bpi"] - A["bpi"]) + edges) if have_bpi else o_margin
    margin += R.get("w_lineup", 0) * ((H.get("lineup_adj") or 0) - (A.get("lineup_adj") or 0))   # who is in or out tonight
    return {"home_spread": -margin, "total": total, "home_score": (total + margin) / 2, "away_score": (total - margin) / 2}


def main():
    today = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    G = games()
    m = fit(G, today + dt.timedelta(days=1))
    try:
        B = bpi()
    except Exception as e:
        print("BPI not available:", e, file=sys.stderr); B = {}
    if os.path.exists(OUT) and len(B) < 25:          # keep yesterday's BPI if ESPN fails today
        old = {t["id"]: t for t in json.load(open(OUT))["teams"]}
        B = {k: {"bpi": v.get("bpi")} for k, v in old.items() if v.get("bpi") is not None} or B
    names = json.load(open(os.path.join(ROOT, "docs", "data", "nba", "teams.json")))["teams"]
    BG = box_games()
    played = last_played(G)
    PM = fit_players(BG, today + dt.timedelta(days=1), played)
    try:
        inj = injuries()
    except Exception as e:
        print("injury report not available:", e, file=sys.stderr); inj = {}
    pnames = json.load(open(os.path.join(ROOT, "data", "history", "nba_players.json")))
    V = onoff_values(BG, today + dt.timedelta(days=1)); U = usual_minutes(BG, today + dt.timedelta(days=1))
    regular = {p for p, m in PM["mins"].items() if m >= 20}
    top20 = set(sorted((p for p in V if p in regular), key=lambda p: -V[p])[:20])      # for tracking star absences
    LU = lineups(PM, today, inj, pnames, V, U)
    # game-time decisions: each Day-To-Day/Questionable player with 15+ minutes, team priced with all of them in / all out
    gtd = {}
    for tid, lu in LU.items():
        ids = [p["id"] for p in lu["players"] if p["status"] and p["status"] not in ("Out", "Active") and p["min"] >= 15]
        if ids:
            ins = lineups(PM, today, inj, pnames, V, U, {i: 1 for i in ids}).get(tid)
            outs = lineups(PM, today, inj, pnames, V, U, {i: 0 for i in ids}).get(tid)
            gtd[tid] = {"players": [pnames.get(i) for i in ids],
                        "in": {k: round(ins[k], 3) for k in ("p_off", "p_def", "lineup_adj")},
                        "out": {k: round(outs[k], 3) for k in ("p_off", "p_def", "lineup_adj")}}
    past = [r for r in G if r["day"] <= today]
    tot = np.array([r["hs"] + r["as"] for r in past], float); age = np.array([(today + dt.timedelta(days=1) - r["day"]).days for r in past], float)
    lv = lambda hl: float((0.5 ** (age / hl) * tot).sum() / (0.5 ** (age / hl)).sum())
    player = {k: round(PM[k], 3) for k in ("mu", "home", "b2b", "t34")}
    player["level_adj"] = round(lv(SET["level_half_life"]) - lv(SET["p_half_life"]), 3)
    rows = []
    for tid, r in m["teams"].items():
        b = (B.get(tid) or {}).get("bpi")
        lu = LU.get(tid) or {}
        rows.append({"id": tid, "name": names.get(tid, {}).get("name"), "own": round(r["own"], 2), "bpi": b,
                     "rating": round(SET["w_own"] * r["own"] + SET["w_bpi"] * b, 2) if b is not None else round(r["own"], 2),
                     "off": round(r["off"], 2), "def": round(r["def"], 2),
                     "p_off": round(lu["p_off"], 2) if lu else None, "p_def": round(lu["p_def"], 2) if lu else None,
                     "lineup_adj": round(lu["lineup_adj"], 2) if lu else 0, "gtd": gtd.get(tid),
                     "stars_out": [p["name"] for p in (lu.get("players") or []) if p["status"] == "Out" and p["id"] in top20],
                     "lineup": lu.get("players", [])})
    rows.sort(key=lambda r: -r["rating"])
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "date": today.isoformat(),
           **{k: round(v, 3) for k, v in m.items() if k != "teams"}, **SET, "bpi_teams": len(B), "player": player, "injured_listed": len(inj),
           "teams": [{k: v for k, v in r.items()} for r in rows]}
    out["teams_by_id"] = None
    del out["teams_by_id"]
    json.dump(out, open(OUT, "w"), indent=0)
    os.makedirs(os.path.join(ROOT, "data", "ratings", "nba"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "ratings", "nba", f"model_{today}.json"), "w"), separators=(",", ":"))
    print(f"NBA model {today}: {len(rows)} teams, BPI for {len(B)}, injury report {len(inj)} players, home court {m['hca']:.2f}")
    for r in rows[:5]: print("  ", {k: v for k, v in r.items() if k != "lineup"}, [p["name"] for p in r["lineup"][:5]])


def ratings_by_id():
    R = json.load(open(OUT))
    R["teams"] = {t["id"]: t for t in R["teams"]}
    return R


if __name__ == "__main__":
    main()
