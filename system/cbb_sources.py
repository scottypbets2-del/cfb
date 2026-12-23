"""Collect the five college basketball rating sources and save one snapshot per day:
data/ratings/cbb/sources_<YYYY-MM-DD>.json  {espn_id: {kp_net, kp_o, kp_d, kp_t, tv_net, tv_o, tv_d, tv_t,
                                                       em_net, em_o, em_d, em_t, bpi, own}}

  KenPom     kenpom.com front page (NetRtg, ORtg, DRtg, AdjT)
  Torvik     data/ratings/cbb/torvik/latest.json, sent each morning from the user's laptop (Torvik blocks cloud servers)
  EvanMiya   evanmiya.com/team-ratings (all teams are in the page data)
  ESPN BPI   ESPN power index feed
  Own        our score-based rating from this season's results, used in Massey's slot (Massey can't be read)

A source that fails keeps its last good values and is flagged stale in the snapshot's "stale" list."""
import json, os, re, sys, glob, html, difflib, datetime as dt, urllib.request
import statistics as st

ROOT = os.path.join(os.path.dirname(__file__), "..")
DIR = os.path.join(ROOT, "data", "ratings", "cbb")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
NOW = dt.datetime.now(dt.timezone.utc)
TODAY = (NOW - dt.timedelta(hours=5)).date()
NM = json.load(open(os.path.join(DIR, "name_map.json")))


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "ignore")


def norm(s):
    s = html.unescape(s or "").lower().replace("&", "and").replace("'", "").replace("’", "").replace(".", "")
    s = re.sub(r"\bstate\b", "st", s); s = re.sub(r"\bsaint\b", "st", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def matcher(src):
    """provider name -> ESPN id, from the workbook's Source Name Map, then close-name matching."""
    exact = {norm(v[src]): k for k, v in NM.items() if v.get(src)}
    master = {norm(v["master"]): k for k, v in NM.items()}
    names = list(exact) + list(master)
    def find(n):
        n = norm(n)
        if n in exact: return exact[n]
        if n in master: return master[n]
        c = difflib.get_close_matches(n, names, n=1, cutoff=0.88)
        return (exact.get(c[0]) or master.get(c[0])) if c else None
    return find


def kenpom():
    h = get("https://kenpom.com/")
    f = matcher("kenpom"); out = {}; miss = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        c = [re.sub(r"<[^>]+>", " ", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
        if len(c) < 11 or not c[0].isdigit():
            continue
        name = re.sub(r"\s+\d+$", "", re.sub(r"\s+", " ", c[1])).strip()      # drop tournament seed
        tid = f(name)
        if not tid: miss.append(name); continue
        out[tid] = {"kp_net": float(c[4]), "kp_o": float(c[5]), "kp_d": float(c[7]), "kp_t": float(c[9])}
    return out, miss


def evanmiya():
    h = get("https://evanmiya.com/team-ratings").replace('\\"', '"')
    f = matcher("evanmiya"); out = {}; miss = []
    for m in re.finditer(r'\{"rank":\d+,"team":"([^"]+)","conf":"[^"]*","obpr":([-\d.eE]+),"dbpr":([-\d.eE]+),"bpr":([-\d.eE]+)', h):
        t = re.search(r'"tempo":([\d.]+)', h[m.end():m.end() + 3000])
        name = m.group(1).replace("\\u0026", "&").replace("\u0026", "&")
        tid = f(name)
        if not tid: miss.append(name); continue
        out[tid] = {"em_net": float(m.group(4)), "em_o": float(m.group(2)), "em_d": float(m.group(3)),
                    "em_t": float(t.group(1)) if t else None}
    return out, miss


def bpi():
    d = json.loads(get("https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/mens-college-basketball/powerindex?region=us&lang=en&limit=400"))
    names = (d.get("categories") or [{}])[0].get("names") or []
    out = {}
    for t in d.get("teams", []):
        tid = str(t["team"]["id"])
        vals = (t.get("categories") or [{}])[0].get("values") or []
        v = dict(zip(names, vals))
        if tid in NM and v.get("bpi") is not None:
            out[tid] = {"bpi": float(v["bpi"])}
    return out, []


def torvik():
    p = os.path.join(DIR, "torvik", "latest.json")
    rows = json.load(open(p))
    f = matcher("torvik"); out = {}; miss = []
    for r in rows:
        name, o, d, t = (r[0], r[1], r[2], r[3]) if len(r) == 4 else (r[1], r[4], r[6], r[-1])   # compact or full Torvik rows
        tid = f(name)
        if not tid: miss.append(name); continue
        out[tid] = {"tv_net": o - d, "tv_o": o, "tv_d": d, "tv_t": t}
    import subprocess          # age = when the laptop last sent it (git commit time; file times reset on checkout)
    try:
        ts = int(subprocess.run(["git", "log", "-1", "--format=%ct", "--", p], capture_output=True, text=True, cwd=ROOT).stdout.strip())
    except ValueError:
        ts = int(os.path.getmtime(p))
    age = (NOW - dt.datetime.fromtimestamp(ts, dt.timezone.utc)).days
    return out, miss, age


def own(season_year):
    """Score-based team rating (points better than average per game, ridge-shrunk), Massey's slot."""
    games = []
    for y in (season_year,):
        p = os.path.join(ROOT, "data", "history", f"cbb_{y}.json")
        games += [e for e in json.load(open(p))["games"] if e["completed"] and len(e["comps"]) == 2
                  and all(c["id"] in NM for c in e["comps"]) and all(c["score"] is not None for c in e["comps"])]
    prior = {}
    pp = os.path.join(ROOT, "data", "history", f"cbb_{season_year - 1}.json")
    if os.path.exists(pp):          # last season's rating, regressed halfway, as the starting point
        prev, _ = solve([e for e in json.load(open(pp))["games"] if e["completed"] and len(e["comps"]) == 2
                         and all(c["id"] in NM for c in e["comps"]) and all(c["score"] is not None for c in e["comps"])], {})
        prior = {k: v * 0.5 for k, v in prev.items()}
    r, n = solve(games, prior)
    return {k: {"own": v} for k, v in r.items()}, n


def solve(games, prior, hca=3.0, w_prior=4.0, it=60):
    R = {k: prior.get(k, 0.0) for k in NM}
    rows = []
    for e in games:
        a, h = (e["comps"] if e["comps"][0]["ha"] == "away" else e["comps"][::-1])
        hv = 0 if e["neutral"] else hca
        m = max(-30, min(30, h["score"] - a["score"]))      # cap blowouts
        rows.append((h["id"], a["id"], m - hv))
    by = {k: [] for k in NM}
    for h, a, m in rows:
        by[h].append((a, m)); by[a].append((h, -m))
    for _ in range(it):
        for k in NM:
            s = sum(m + R[o] for o, m in by[k])
            R[k] = (s + w_prior * prior.get(k, 0.0)) / (len(by[k]) + w_prior)
        mean = st.fmean(R.values())
        R = {k: v - mean for k, v in R.items()}
    return R, len(games)


def main():
    os.makedirs(DIR, exist_ok=True)
    prev = sorted(glob.glob(os.path.join(DIR, "sources_*.json")))
    last = json.load(open(prev[-1])) if prev else {"teams": {}}
    snap = {k: {} for k in NM}
    stale, notes = [], {}
    for name, fn in (("kenpom", kenpom), ("evanmiya", evanmiya), ("bpi", bpi)):
        try:
            data, miss = fn()
            if len(data) < 300:
                raise ValueError(f"only {len(data)} teams")
            for k, v in data.items(): snap[k].update(v)
            notes[name] = {"teams": len(data), "unmatched": miss[:20]}
        except Exception as e:
            stale.append(name); notes[name] = {"error": str(e)[:200]}
    try:
        data, miss, age = torvik()
        for k, v in data.items(): snap[k].update(v)
        notes["torvik"] = {"teams": len(data), "unmatched": miss[:20], "days_old": age}
        if age >= 2: stale.append("torvik")
    except Exception as e:
        stale.append("torvik"); notes["torvik"] = {"error": str(e)[:200]}
    y = TODAY.year + 1 if TODAY.month >= 7 else TODAY.year
    data, n = own(y)
    for k, v in data.items(): snap[k].update(v)
    notes["own"] = {"teams": len(data), "games": n}
    # anything missing today keeps its last good value
    keys = {"kenpom": "kp_", "evanmiya": "em_", "bpi": "bpi", "torvik": "tv_"}
    for k in NM:
        for src, pre in keys.items():
            if not any(x.startswith(pre) for x in snap[k]):
                for x, v in (last["teams"].get(k) or {}).items():
                    if x.startswith(pre): snap[k][x] = v
    out = {"date": TODAY.isoformat(), "updated": NOW.isoformat(timespec="minutes"), "stale": stale, "notes": notes, "teams": snap}
    json.dump(out, open(os.path.join(DIR, f"sources_{TODAY.isoformat()}.json"), "w"), separators=(",", ":"))
    print("sources:", {k: v.get("teams", v.get("error")) for k, v in notes.items()}, "stale:", stale)
    for k, v in notes.items():
        if v.get("unmatched"): print(" unmatched", k, v["unmatched"])


if __name__ == "__main__":
    main()
