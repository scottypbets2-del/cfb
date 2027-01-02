"""Soccer matches from ESPN for the six leagues and the three UEFA club competitions, with team stats and every shot.

Writes data/history/soccer/<slug>_<calendar year>.json:
  {"matches": {espn_id: {"d": date, "st": status name, "n": neutral(0/1), "rd": round/leg note,
                         "h": {"id", "name", "abbr", "g": goals, "pen": shootout goals or null}, "a": {...},
                         "ts": {"h": {shots, sot, blk, poss, cor, pks, pkg, red}, "a": {...}},       # team stats (when ESPN has them)
                         "fm": [home formation, away formation], "xi": [[11 starter ids], [11 starter ids]],
                         "s": [[period, seconds, side(0 home / 1 away), type, x, y, goal_y, flags], ...]}}}
  shot type: G goal, S saved (on target), M off target, B blocked, W woodwork, P penalty scored, Q penalty not scored, O own goal
  flags: h header, l left foot, r right foot, k direct free kick, c from a corner, s set piece, b fast break, v very close range,
         x outside the box, 6 six-yard box, d difficult angle, g long range
  x, y: ESPN field position, 0-100 (x = 100 is the goal being attacked).
and the free closing-odds files from football-data.co.uk: data/lines/soccer/<code>_<season>.csv
Resumable. Usage: python tools/soccer_fetch.py [year ...]   (env SLUGS="eng.1 ned.1" to limit; MAXMIN minutes)
"""
import json, os, sys, time, re, urllib.request, datetime as dt
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "data", "history", "soccer"); LN = os.path.join(ROOT, "data", "lines", "soccer")
os.makedirs(OUT, exist_ok=True); os.makedirs(LN, exist_ok=True)
SLUGS = {"eng.1": "E0", "fra.1": "F1", "ger.1": "D1", "ita.1": "I1", "ned.1": "N1", "esp.1": "SP1",
         "uefa.champions": None, "uefa.europa": None, "uefa.europa.conf": None}
B = "https://site.api.espn.com/apis/site/v2/sports/soccer"
MAXMIN = float(os.environ.get("MAXMIN", "320")); T0 = time.time()
UA = {"User-Agent": "Mozilla/5.0"}
UNMAPPED = {}
TYPES = {"goal": "G", "goal---header": "G", "goal---free-kick": "G", "goal---volley": "G", "penalty---scored": "P", "penalty---saved": "Q",
         "penalty---missed": "Q", "shot-on-target": "S", "shot-off-target": "M", "shot-blocked": "B", "shot-hit-woodwork": "W", "own-goal": "O"}


def get(u, tries=4, raw=False):
    for k in range(tries):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()
            return b if raw else json.loads(b)
        except Exception as e:
            if k == tries - 1:
                print("  failed", u[-60:], str(e)[:60]); return None
            time.sleep(1.5 + 2 * k)


def flags(text, typ):
    t = (text or "").lower(); f = ""
    if "header" in t or typ == "goal---header": f += "h"
    if "left footed" in t: f += "l"
    if "right footed" in t: f += "r"
    if "direct free kick" in t or typ == "goal---free-kick": f += "k"
    if "following a corner" in t: f += "c"
    if "set piece" in t: f += "s"
    if "fast break" in t: f += "b"
    if "very close range" in t: f += "v"
    if "outside the box" in t: f += "x"
    if "six yard box" in t: f += "6"
    if "difficult angle" in t: f += "d"
    if "long range" in t or "35 yards" in t: f += "g"
    return f


def num(v):
    try: return float(v)
    except (TypeError, ValueError): return None


def summary(slug, eid, hname, aname):
    s = get(f"{B}/{slug}/summary?event={eid}")
    if not s: return None
    out = {}
    ts = {}
    for t in (s.get("boxscore") or {}).get("teams") or []:
        st = {x.get("name"): num(x.get("displayValue")) for x in t.get("statistics") or []}
        side = "h" if (t.get("homeAway") == "home" or (t.get("team") or {}).get("displayName") == hname) else "a"
        if st:
            ts[side] = {"shots": st.get("totalShots"), "sot": st.get("shotsOnTarget"), "blk": st.get("blockedShots"), "poss": st.get("possessionPct"),
                        "cor": st.get("wonCorners"), "pks": st.get("penaltyKickShots"), "pkg": st.get("penaltyKickGoals"), "red": st.get("redCards")}
    if ts: out["ts"] = ts
    ros = {r.get("homeAway"): r for r in s.get("rosters") or []}
    if ros.get("home") and ros.get("away"):
        out["fm"] = [ros["home"].get("formation"), ros["away"].get("formation")]
        out["xi"] = [[int(p["athlete"]["id"]) for p in (ros[k].get("roster") or []) if p.get("starter") and (p.get("athlete") or {}).get("id")] for k in ("home", "away")]
    shots = []
    for c in s.get("commentary") or []:
        p = c.get("play") or {}
        ty = (p.get("type") or {}).get("type")
        code = TYPES.get(ty)
        if not code:
            if ty and any(w in ty for w in ("goal", "shot", "penalty")): UNMAPPED[ty] = UNMAPPED.get(ty, 0) + 1
            continue
        tn = (p.get("team") or {}).get("displayName")
        side = 0 if tn == hname else 1 if tn == aname else None
        if side is None: continue
        rnd = lambda v: None if v is None else round(float(v), 3)
        shots.append([(p.get("period") or {}).get("number"), int((p.get("clock") or {}).get("value") or 0), side, code,
                      rnd(p.get("fieldPositionX")), rnd(p.get("fieldPositionY")), rnd(p.get("goalPositionY")), flags(p.get("text"), ty)])
    out["s"] = shots
    out["pbp"] = 1 if s.get("commentary") else 0
    return out


def events(slug, year):
    d = get(f"{B}/{slug}/scoreboard?dates={year}&limit=1000")
    out = {}
    for e in (d or {}).get("events") or []:
        c = e["competitions"][0]
        cs = {x["homeAway"]: x for x in c["competitors"]}
        if "home" not in cs or "away" not in cs: continue
        st = e["status"]["type"]
        side = lambda x: {"id": x["team"]["id"], "name": x["team"].get("displayName"), "abbr": x["team"].get("abbreviation"),
                          "g": int(x["score"]) if str(x.get("score", "")).isdigit() else None, "pen": x.get("shootoutScore")}
        out[e["id"]] = {"d": e["date"], "st": st.get("name"), "done": bool(st.get("completed")), "n": 1 if c.get("neutralSite") else 0,
                        "rd": ((c.get("notes") or [{}])[0].get("headline") if c.get("notes") else None) or (e.get("season") or {}).get("slug"),
                        "leg": (c.get("leg") or {}).get("value"), "h": side(cs["home"]), "a": side(cs["away"])}
    return out


def main():
    years = [int(x) for x in sys.argv[1:]] or list(range(2020, dt.date.today().year + 1))
    slugs = os.environ.get("SLUGS", "").split() or list(SLUGS)
    for slug in slugs:
        for y in years:
            if (time.time() - T0) / 60 > MAXMIN: print("time limit"); return
            f = os.path.join(OUT, f"{slug}_{y}.json")
            store = json.load(open(f))["matches"] if os.path.exists(f) else {}
            ev = events(slug, y)
            for k, v in ev.items():                       # refresh schedule / scores, keep downloaded detail
                old = store.get(k) or {}
                store[k] = {**{kk: old[kk] for kk in ("ts", "fm", "xi", "s", "pbp") if kk in old}, **v}
            recent = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).isoformat()
            todo = [k for k, v in store.items() if v.get("done") and ("s" not in v or v["d"] >= recent or os.environ.get("FORCE") == "1")]
            print(f"{slug} {y}: {len(store)} matches, {len(todo)} to fetch")
            with ThreadPoolExecutor(8) as ex:
                for i in range(0, len(todo), 80):
                    if (time.time() - T0) / 60 > MAXMIN: break
                    part = todo[i:i + 80]
                    for k, r in zip(part, ex.map(lambda k: summary(slug, k, store[k]["h"]["name"], store[k]["a"]["name"]), part)):
                        if r: store[k].update(r)
            json.dump({"slug": slug, "year": y, "matches": store}, open(f, "w"), separators=(",", ":"))
            n = sum(1 for v in store.values() if v.get("s")); print(f"  saved: {sum(1 for v in store.values() if 's' in v)} with detail, {n} with shots")
    print("unmapped shot-like play types:", UNMAPPED)
    if os.environ.get("SKIP_LINES") == "1": return
    # free closing odds (six leagues)
    this = dt.date.today(); s1 = this.year if this.month >= 7 else this.year - 1
    want = [f"{str(y)[2:]}{str(y + 1)[2:]}" for y in range(2019, s1 + 1)]
    for code in [c for s, c in SLUGS.items() if c and s in slugs]:
        for season in want:
            f = os.path.join(LN, f"{code}_{season}.csv")
            if os.path.exists(f) and season != want[-1]: continue
            b = get(f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv", raw=True)
            if b and b[:3] in (b"\xef\xbb\xbf", b"Div") or (b and b.startswith(b"Div")):
                open(f, "wb").write(b); print("odds file", code, season, len(b))


if __name__ == "__main__":
    main()
