"""NHL model: Poisson goals from team attack/defence (goals and shots on goal, 90-day half-life), home ice,
back-to-backs, and the starting goalie's save ability (saves above average per shot, shrunk).
Probable starters come from ESPN's pre-game summary; if none is posted, the team's most frequent recent starter.
Writes data/ratings/nhl/model_lines_<y>.json: {game_id: {ml_home, ml_away, p_home, total, p_over, pl_home, g_home, g_away}}.
Backtest 2023-24 to 2025-26 (4,092 games): moneyline log loss 0.671 vs closing market 0.664, so the model does not
beat closing lines yet. It is shown for reference only."""
import os, json, glob, math, collections, datetime as dt, urllib.request
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET = {"half_life": 90, "ridge": 50.0, "w_shots": 0.5, "g_half_life": 180, "g_prior_shots": 3000, "cal_a": 0.010, "cal_b": 1.331, "total_scale": 1.035}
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


class Model:
    def fit(self, G, day):
        S = SET
        tr = [r for r in G if r["day"] < day]
        teams = sorted({r["home"] for r in tr} | {r["away"] for r in tr})
        self.idx = {t: i for i, t in enumerate(teams)}; n = self.n = len(teams); idx = self.idx
        rows, w, srows, sw = [], [], [], []
        for r in tr:
            wt = 0.5 ** ((day - r["day"]).days / S["half_life"])
            if wt < 0.02:
                continue
            nh = 0 if r["neutral"] else 1
            h, a = idx[r["home"]], idx[r["away"]]
            b2h, b2a = r.get("b2b_home", 0), r.get("b2b_away", 0)
            rows += [(h, a, r["hg"], [nh, b2h]), (a, h, r["ag"], [0, b2a])]; w += [wt, wt]
            b = r["box"]
            if b and r["home"] in b and r["away"] in b:
                srows += [(h, a, b[r["home"]]["sog"], [nh, b2h]), (a, h, b[r["away"]]["sog"], [0, b2a])]; sw += [wt, wt]
        self.bg = poisson_fit(rows, n, np.array(w), S["ridge"])
        self.bs = poisson_fit(srows, n, np.array(sw), S["ridge"]) if srows else None
        sa = sv = 0.0
        acc = collections.defaultdict(lambda: [0.0, 0.0])
        self.starts = collections.defaultdict(list)      # team -> [(day, goalie)]
        for r in tr:
            b = r["box"]
            if not b:
                continue
            wt = 0.5 ** ((day - r["day"]).days / S["g_half_life"])
            for tid, t in b.items():
                gs = t.get("g") or []
                for gid, s_a, s_v, m in gs:
                    sa += wt * s_a; sv += wt * s_v
                    acc[gid][0] += wt * s_v; acc[gid][1] += wt * s_a
                if gs:
                    self.starts[tid].append((r["day"], max(gs, key=lambda x: x[3])[0]))
        self.lsv = sv / sa if sa else 0.90
        self.gsax = {g: (a - b * self.lsv) / (b + S["g_prior_shots"]) for g, (a, b) in acc.items()}
        self.gshots = {g: b for g, (a, b) in acc.items()}
        return self

    def usual_starter(self, tid, k=10):
        s = self.starts.get(tid, [])[-k:]
        return collections.Counter(g for _, g in s).most_common(1)[0][0] if s else None

    def lam(self, att, de, home, b2b):
        n, i = self.n, self.idx
        one = lambda b: math.exp(b[2 * n] + b[i[att]] - b[n + i[de]] + b[2 * n + 1] * home + b[2 * n + 2] * b2b)
        lg = one(self.bg)
        if self.bs is None:
            return lg, 30.0
        shots = one(self.bs)
        return (1 - SET["w_shots"]) * lg + SET["w_shots"] * shots * (1 - self.lsv), shots

    def predict(self, home, away, neutral, b2b_h, b2b_a, g_home, g_away):
        nh = 0 if neutral else 1
        lh, sh = self.lam(home, away, nh, b2b_h)
        la, sa = self.lam(away, home, 0, b2b_a)
        if g_away: lh = max(0.5, lh - self.gsax.get(g_away, 0) * sh)
        if g_home: la = max(0.5, la - self.gsax.get(g_home, 0) * sa)
        k = SET["total_scale"]          # backtest: totals ran 0.2 goals under the closing line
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
    M = Model().fit(G, today + dt.timedelta(days=1))
    N = names()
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
        gh = prob.get(h["id"]) or M.usual_starter(h["id"])
        ga = prob.get(a["id"]) or M.usual_starter(a["id"])
        b2h = 1 if (day - dt.timedelta(days=1)) in played[h["id"]] else 0
        b2a = 1 if (day - dt.timedelta(days=1)) in played[a["id"]] else 0
        lh, la = M.predict(h["id"], a["id"], bool(e.get("neutral")), b2h, b2a, gh, ga)
        tl = (mkt.get(e["id"]) or {}).get("total")
        s = summarize(lh, la, tl)
        s.update({"g_home": N.get(gh), "g_away": N.get(ga), "g_src": {"home": "espn" if h["id"] in prob else "usual",
                                                                "away": "espn" if a["id"] in prob else "usual"},
                  "xg_home": round(lh, 2), "xg_away": round(la, 2), "at": NOW.isoformat(timespec="minutes")})
        lines[e["id"]] = s; n += 1
    json.dump(lines, open(mp, "w"), separators=(",", ":"))
    top = sorted(M.gsax.items(), key=lambda kv: -kv[1])
    print(f"nhl model: {n} games priced, league sv% {M.lsv:.3f}, goalies rated {len(M.gsax)}")
    for g, v in top[:5]:
        print("  top goalie", N.get(g), f"{v * 100:+.2f} saves/100 shots")


if __name__ == "__main__":
    main()
