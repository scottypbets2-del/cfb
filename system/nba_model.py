"""NBA prediction model ("My Model" for the NBA).

Two parts, blended for the spread:
  1. Our own ratings from every NBA game since 2022-23 (data/history/nba_*.json):
     - margin rating: ridge regression of home margin on team strength, home court and back-to-backs,
       each game weighted by recency (half-life 60 days, so last season fades out over the summer).
     - points ratings: each team's offense and defense in points, same weighting, for the total.
       League scoring level from the last ~week (half-life 7 days), minus a 0.8-point bias found in the backtest.
  2. ESPN's NBA Basketball Power Index (BPI): expected margin vs an average team on a neutral court.
     It includes player availability, which pure results can't see.

Spread (home):  -( 0.5 * (own_h - own_a) + 0.5 * (bpi_h - bpi_a) + home court + back-to-back effect )
Total:          own points model only.

Backtest of part 1 on 2023-24 to 2025-26 (ratings from games before each day only): margin MAE 11.2 vs the
closing line's 10.8, total MAE 14.8 vs 14.3. BPI has no history to backtest, so its 50% weight is a judgement.

Writes docs/data/nba/ratings.json (team ratings + settings) and data/ratings/nba/model_<date>.json.
Usage: python system/nba_model.py
"""
import json, os, sys, glob, datetime as dt
import numpy as np
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))

SET = {"half_life": 60, "ridge": 1.0, "level_half_life": 7, "total_bias": -0.8, "w_own": 0.5, "w_bpi": 0.5}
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


def project(R, away, home, neutral=False, b2b_away=0, b2b_home=0):
    """R = ratings.json content. Returns home spread (negative = home favoured), total and scores."""
    A, H = R["teams"][away], R["teams"][home]
    nh = 0 if neutral else 1
    own = H["own"] - A["own"]
    have_bpi = H.get("bpi") is not None and A.get("bpi") is not None
    team = R["w_own"] * own + R["w_bpi"] * (H["bpi"] - A["bpi"]) if have_bpi else own
    margin = team + R["hca"] * nh + R["b2b"] * (b2b_away - b2b_home)
    ph = R["mu"] + H["off"] - A["def"] + R["home_pts"] * nh + R["b2b_pts"] * b2b_home
    pa = R["mu"] + A["off"] - H["def"] + R["b2b_pts"] * b2b_away
    total = ph + pa + R["level_adj"] + R["total_bias"]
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
    rows = []
    for tid, r in m["teams"].items():
        b = (B.get(tid) or {}).get("bpi")
        rows.append({"id": tid, "name": names.get(tid, {}).get("name"), "own": round(r["own"], 2), "bpi": b,
                     "rating": round(SET["w_own"] * r["own"] + SET["w_bpi"] * b, 2) if b is not None else round(r["own"], 2),
                     "off": round(r["off"], 2), "def": round(r["def"], 2)})
    rows.sort(key=lambda r: -r["rating"])
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "date": today.isoformat(),
           **{k: round(v, 3) for k, v in m.items() if k != "teams"}, **SET, "bpi_teams": len(B),
           "teams": [{k: v for k, v in r.items()} for r in rows]}
    out["teams_by_id"] = None
    del out["teams_by_id"]
    json.dump(out, open(OUT, "w"), indent=0)
    os.makedirs(os.path.join(ROOT, "data", "ratings", "nba"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "ratings", "nba", f"model_{today}.json"), "w"), separators=(",", ":"))
    print(f"NBA model {today}: {len(rows)} teams, BPI for {len(B)}, home court {m['hca']:.2f}, back-to-back {m['b2b']:.2f}")
    for r in rows[:5]: print("  ", r)


def ratings_by_id():
    R = json.load(open(OUT))
    R["teams"] = {t["id"]: t for t in R["teams"]}
    return R


if __name__ == "__main__":
    main()
