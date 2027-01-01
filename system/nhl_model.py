"""NHL model (v2, Jan 2027): team attack/defence on EXPECTED GOALS from NHL play-by-play (shot location, angle, type,
rebounds, strength; 90-day half-life), home ice, back-to-backs, and the starting goalie's goals saved above expected
(share of expected goals prevented, shrunk). xG coefficients are fit on 2022-23 and 2023-24 shots.
Probable starters come from ESPN's pre-game summary; if none is posted, the team's most frequent recent starter.
Writes data/ratings/nhl/model_lines_<y>.json: {game_id: {ml_home, ml_away, p_home, total, p_over, pl_home, g_home, g_away}}.
Backtest 2024-25 to Dec 2026 (3,400 games): log loss 0.6718 vs closing market 0.6665; betting 3%+ edges at the
close went -0.5% per bet (v1: -5.3%). Shown for reference only."""
import os, json, glob, math, collections, datetime as dt, urllib.request
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET = {"half_life": 90, "ridge": 50.0, "g_half_life": 240, "g_prior_xg": 40.0, "cal_a": -0.0117, "cal_b": 1.0971, "total_scale": 1.056,
       "xg_train": [2023, 2024]}
NOW = dt.datetime.now(dt.timezone.utc)


def et_day(s):
    return (dt.datetime.fromisoformat(s.replace("Z", "+00:00")) - dt.timedelta(hours=5)).date()


def espn_year():
    d = NOW - dt.timedelta(hours=5)
    return d.year + 1 if d.month >= 8 else d.year


def games():
    teams = set(json.load(open(os.path.join(ROOT, "docs", "data", "nhl", "teams.json")))["teams"])
    G = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "history", "nhl_20*.json"))):
        y = int(f[-9:-5])
        bp = os.path.join(ROOT, "data", "history", f"nhl_box_{y}.json")
        box = json.load(open(bp)) if os.path.exists(bp) else {}
        for e in json.load(open(f))["games"]:
            if not e.get("completed") or e.get("stype") not in (2, 3) or len(e["comps"]) != 2:
                continue
            c = {x["ha"]: x for x in e["comps"]}
            h, a = c.get("home"), c.get("away")
            if not h or not a or h["id"] not in teams or a["id"] not in teams:
                continue
            lh, la = h.get("ls") or [], a.get("ls") or []
            so = len(lh) >= 5 and len(la) >= 5
            try:
                hg, ag = (sum(lh[:4]), sum(la[:4])) if so else (int(h["score"]), int(a["score"]))
            except (TypeError, ValueError):
                continue
            G.append(dict(id=e["id"], day=et_day(e["date"]), home=h["id"], away=a["id"], neutral=bool(e.get("neutral")),
                          hg=hg, ag=ag, box=box.get(e["id"])))
    G.sort(key=lambda r: r["day"])
    return G


def last_played(G):
    p = collections.defaultdict(set)
    for r in G:
        p[r["home"]].add(r["day"]); p[r["away"]].add(r["day"])
    return p


def poisson_fit(rows, n, w, lam, iters=12):
    k = 2 * n + 3
    X = np.zeros((len(rows), k)); y = np.array([r[2] for r in rows], float)
    for i, (a, d, g, f) in enumerate(rows):
        X[i, a] = 1; X[i, n + d] = -1; X[i, 2 * n] = 1; X[i, 2 * n + 1] = f[0]; X[i, 2 * n + 2] = f[1]
    beta = np.zeros(k); beta[2 * n] = math.log(max(y.mean(), 0.1))
    reg = np.full(k, lam); reg[2 * n:] = 1e-6
    for _ in range(iters):
        eta = X @ beta; mu = np.exp(eta); W = w * mu
        beta = np.linalg.solve(X.T @ (X * W[:, None]) + np.diag(reg), X.T @ (W * (eta + (y - mu) / mu)))
    return beta


# ---------------- expected goals from play-by-play ----------------
XG_TYPES = ['wrist', 'snap', 'slap', 'backhand', 'tip-in', 'deflected', 'wrap-around', 'poke']


def norm_name(n):
    import unicodedata
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode()
    return "".join(c for c in n.lower() if c.isalpha())


def load_pbp():
    P = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "history", "nhl_pbp_20*.json"))):
        y = int(f[-9:-5])
        for k, v in json.load(open(f)).items():
            v["year"] = y; P[k] = v
    return P


def shot_rows(g):
    """unblocked attempts: (features, goal, home_shot, opp_goalie_in_net, goalie_id)"""
    prev, out = {}, []
    for per, sec, hs, ev, x, y, zone, typ, sit, gid, shooter in g["s"]:
        t = per * 1200 + sec
        if ev == "B":
            prev[hs] = None; continue
        if x is None or y is None: continue
        nx = 89 if ((x >= 0) == (zone != "D")) else -89
        dx, dy = abs(nx - x), y
        dist = math.hypot(dx, dy); ang = math.degrees(math.atan2(abs(dy), max(dx, 0.1)))
        p = prev.get(hs); reb = 1 if (p is not None and t - p <= 3) else 0
        prev[hs] = t
        if sit and len(sit) == 4:
            ag, ask, hsk, hg = (int(c) for c in sit)
            own, opp, og = (hsk, ask, ag) if hs else (ask, hsk, hg)
        else:
            own, opp, og = 5, 5, 1
        f = [1, math.log(dist + 1), dist / 100, ang / 90, (ang / 90) ** 2, reb, reb * ang / 90, 1 if own > opp else 0,
             1 if own < opp else 0, 1 if og == 0 else 0, 1 if zone == "O" else 0] + [1 if typ == T else 0 for T in XG_TYPES]
        out.append((f, 1 if ev == "G" else 0, hs, og, gid))
    return out


def xg_coef(P):
    cp = os.path.join(ROOT, "data", "ratings", "nhl", "xg_coef.json")
    if os.path.exists(cp): return np.array(json.load(open(cp))["coef"])
    X, Y = [], []
    for g in P.values():
        if g["year"] in SET["xg_train"]:
            for f, goal, *_ in shot_rows(g): X.append(f); Y.append(goal)
    X = np.array(X, float); Y = np.array(Y, float)
    b = np.zeros(X.shape[1]); b[0] = -2.5; R = np.eye(len(b)) * 2.0; R[0, 0] = 0
    for _ in range(40):
        q = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30))); W = q * (1 - q)
        b += np.clip(np.linalg.solve(X.T @ (X * W[:, None]) + R, X.T @ (Y - q) - R @ b), -1, 1)
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    json.dump({"coef": list(b), "trained_on": SET["xg_train"], "attempts": len(Y)}, open(cp, "w"))
    return b


def game_xg(P, b):
    """ESPN game id -> {"h": xG for, "a": xG for, "goalies": {nhl goalie id: [xg faced, goals allowed, attempts, is_home]}} (no empty net)"""
    S = {}
    for k, g in P.items():
        xh = xa = 0.0; gl = {}
        for f, goal, hs, og, gid in shot_rows(g):
            if og == 0: continue
            v = 1 / (1 + math.exp(-max(-30, min(30, float(np.dot(b, f))))))
            if hs: xh += v
            else: xa += v
            if gid:
                G = gl.setdefault(str(gid), [0.0, 0, 0, 1 - hs]); G[0] += v; G[1] += goal; G[2] += 1
        S[k] = {"h": xh, "a": xa, "goalies": gl}
    return S


class Model:
    def fit(self, G, day, S):
        """G: ESPN games; S: game_xg(); day: fit on games before it."""
        tr = [r for r in G if r["day"] < day and r["id"] in S]
        teams = sorted({r["home"] for r in tr} | {r["away"] for r in tr})
        self.idx = {t: i for i, t in enumerate(teams)}; n = self.n = len(teams); idx = self.idx
        rows, w = [], []
        for r in tr:
            wt = 0.5 ** ((day - r["day"]).days / SET["half_life"])
            if wt < 0.02: continue
            s = S[r["id"]]; nh = 0 if r["neutral"] else 1
            h, a = idx[r["home"]], idx[r["away"]]
            rows += [(h, a, s["h"], [nh, r.get("b2b_home", 0)]), (a, h, s["a"], [0, r.get("b2b_away", 0)])]; w += [wt, wt]
        self.bx = poisson_fit(rows, n, np.array(w), SET["ridge"])
        acc = collections.defaultdict(lambda: [0.0, 0.0])
        self.starts = collections.defaultdict(list)       # ESPN team -> [(day, NHL goalie id)]
        for r in tr:
            wt = 0.5 ** ((day - r["day"]).days / SET["g_half_life"])
            gl = S[r["id"]]["goalies"]
            for gid, v in gl.items():
                acc[gid][0] += wt * v[0]; acc[gid][1] += wt * v[1]
            for side, flag in ((r["home"], 1), (r["away"], 0)):
                c = [(v[2], gid) for gid, v in gl.items() if v[3] == flag]
                if c: self.starts[side].append((r["day"], max(c)[1]))
        self.gq = {g: (x - ga) / (x + SET["g_prior_xg"]) for g, (x, ga) in acc.items()}
        return self

    def usual_starter(self, tid, k=10):
        s = self.starts.get(tid, [])[-k:]
        return collections.Counter(g for _, g in s).most_common(1)[0][0] if s else None

    def lam(self, att, de, home, b2b):
        n, i, b = self.n, self.idx, self.bx
        return math.exp(b[2 * n] + b[i[att]] - b[n + i[de]] + b[2 * n + 1] * home + b[2 * n + 2] * b2b)

    def predict(self, home, away, neutral, b2b_h, b2b_a, g_home, g_away):
        nh = 0 if neutral else 1
        lh = self.lam(home, away, nh, b2b_h) * (1 - self.gq.get(g_away, 0) if g_away else 1)
        la = self.lam(away, home, 0, b2b_a) * (1 - self.gq.get(g_home, 0) if g_home else 1)
        k = SET["total_scale"]          # backtest: totals ran under the closing line without it
        return lh * k, la * k


def dist(lh, la, m=13):
    rh, ra = lh * 60 / 62.5, la * 60 / 62.5
    ph = [math.exp(-rh) * rh ** k / math.factorial(k) for k in range(m)]
    pa = [math.exp(-ra) * ra ** k / math.factorial(k) for k in range(m)]
    return ph, pa


def summarize(lh, la, total_line=None):
    ph, pa = dist(lh, la); m = len(ph)
    win = sum(ph[i] * pa[j] for i in range(m) for j in range(m) if i > j)
    tie = sum(ph[i] * pa[i] for i in range(m))
    p = win + tie * lh / (lh + la)
    x = SET["cal_a"] + SET["cal_b"] * math.log(p / (1 - p))           # calibrated on 2023-24
    p = 1 / (1 + math.exp(-x))
    pl = sum(ph[i] * pa[j] for i in range(m) for j in range(m) if i - j >= 2)   # home wins by 2+ (regulation basis)
    out = {"p_home": round(p, 4), "ml_home": fair(p), "ml_away": fair(1 - p), "total": round(lh + la, 2), "pl_home": round(pl, 4)}
    if total_line is not None:
        po = sum(ph[i] * pa[j] for i in range(m) for j in range(m) if i + j + (1 if i == j else 0) > total_line)
        out["p_over"] = round(po, 4)
    return out


def fair(p):
    p = min(max(p, 0.01), 0.99)
    return round(-100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def espn_goalies(gid):
    """Probable starters from ESPN's pre-game summary: {team_id: athlete_id}."""
    u = f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={gid}"
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20))
    except Exception as e:
        print("goalies", gid, e); return {}
    out = {}
    G = d.get("goalies")
    items = G if isinstance(G, list) else list((G or {}).values()) if isinstance(G, dict) else []
    for it in items:
        if not isinstance(it, dict):
            continue
        tid = str(it.get("teamId") or (it.get("team") or {}).get("id") or "")
        aths = it.get("athletes") or []
        if tid and aths:
            a = aths[0].get("athlete", aths[0])
            if a.get("id"):
                out[tid] = str(a["id"])
    return out


def names():
    p = os.path.join(ROOT, "data", "history", "nhl_players.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def main():
    y = espn_year()
    G = games()
    played = last_played(G)
    for r in G:
        for s in ("home", "away"):
            r["b2b_" + s] = 1 if (r["day"] - dt.timedelta(days=1)) in played[r[s]] else 0
    today = (NOW - dt.timedelta(hours=5)).date()
    P = load_pbp()
    S = game_xg(P, xg_coef(P))
    M = Model().fit(G, today + dt.timedelta(days=1), S)
    N = names()
    NG = json.load(open(os.path.join(ROOT, "data", "history", "nhl_pbp_goalies.json")))
    by_name = {norm_name(v): k for k, v in NG.items()}
    to_nhl = lambda espn_id: by_name.get(norm_name(N.get(espn_id)))
    mkt = {}
    mp_ = os.path.join(ROOT, "data", "lines", "nhl_market.json")
    if os.path.exists(mp_):
        mkt = json.load(open(mp_))
    mp = os.path.join(ROOT, "data", "ratings", "nhl", f"model_lines_{y}.json")
    os.makedirs(os.path.dirname(mp), exist_ok=True)
    lines = json.load(open(mp)) if os.path.exists(mp) else {}
    sched = json.load(open(os.path.join(ROOT, "data", "history", f"nhl_{y}.json")))["games"]
    n = 0
    for e in sched:
        if e.get("completed") or not e.get("date") or len(e["comps"]) != 2:
            continue
        t0 = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
        if t0 <= NOW or et_day(e["date"]) > today + dt.timedelta(days=1):
            continue
        c = {x["ha"]: x for x in e["comps"]}
        h, a = c.get("home"), c.get("away")
        if not h or not a or h["id"] not in M.idx or a["id"] not in M.idx:
            continue
        day = et_day(e["date"])
        prob = espn_goalies(e["id"]) if day == today else {}
        gh = to_nhl(prob.get(h["id"])) or M.usual_starter(h["id"])
        ga = to_nhl(prob.get(a["id"])) or M.usual_starter(a["id"])
        b2h = 1 if (day - dt.timedelta(days=1)) in played[h["id"]] else 0
        b2a = 1 if (day - dt.timedelta(days=1)) in played[a["id"]] else 0
        lh, la = M.predict(h["id"], a["id"], bool(e.get("neutral")), b2h, b2a, gh, ga)
        tl = (mkt.get(e["id"]) or {}).get("total")
        s = summarize(lh, la, tl)
        s.update({"g_home": NG.get(gh), "g_away": NG.get(ga), "version": 2, "g_src": {"home": "espn" if to_nhl(prob.get(h["id"])) else "usual",
                                                                "away": "espn" if to_nhl(prob.get(a["id"])) else "usual"},
                  "xg_home": round(lh, 2), "xg_away": round(la, 2), "at": NOW.isoformat(timespec="minutes")})
        lines[e["id"]] = s; n += 1
    json.dump(lines, open(mp, "w"), separators=(",", ":"))
    top = sorted(M.gq.items(), key=lambda kv: -kv[1])
    print(f"nhl model v2: {n} games priced, {len(S)} games with xG, goalies rated {len(M.gq)}")
    for g, v in top[:5]:
        print("  top goalie", NG.get(g), f"{v * 100:+.1f}% of expected goals prevented")


if __name__ == "__main__":
    main()
