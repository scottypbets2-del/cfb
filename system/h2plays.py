"""2nd Half System Plays for college football.

Every run (every 5 minutes during games):
  1. Builds the system table: the user's table through 2021 plus every finished game since 2022
     that has 1st- and 2nd-half closing lines (pushes left out).
  2. Builds each team's 2nd-half ATS record for the current season from finished games.
  3. Looks at ESPN's live scoreboard. When a game reaches halftime, it pairs the halftime score with
     the 1st-half closing line saved before kickoff (probe/live_h1) and applies the rules:
       Rule 1 (1 unit): the table row for the 1st-half cover margin (spread) or the Over/Under margin
                        (total) is +8 units or more -> bet the side that row favours.
       Rule 2 (1 unit): the 1st-half cover team is +2 or better 2H ATS this season and its opponent
                        is -2 or worse -> bet the cover team's 2nd half.
       Both on the same side -> 2 units. Rules on opposite sides -> no play.
  4. Saves plays to docs/data/plays.json (read by scottypbets.com/cfb/plays/) and sends a phone
     alert through ntfy when NTFY_TOPIC is set.
  5. Grades earlier plays once the game is final and its 2nd-half closing line is on the site.
"""
import json, os, sys, glob, datetime as dt, urllib.request, collections
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
from espn import get, BASE
import build as b

TH = 8.0
GAP = 2
SPORTNAME = os.environ.get("SPORT", "cfb")
CBB = SPORTNAME == "cbb"                                # SPORT=cbb runs the same system for college basketball
NBA = SPORTNAME == "nba"                                # SPORT=nba: the same system for the NBA (halves = 2 quarters)
if NBA:
    H1_ORDER = ("betonlineag", "betus", "pinnacle", "bovada")
    SPORT_KEY, TABLE, TEAMS = "basketball_nba", "h2_table_nba_pre2022.json", os.path.join(ROOT, "docs", "data", "nba", "teams")
    PLAYS, H1_FILE, NH1 = os.path.join(ROOT, "docs", "data", "nba", "plays.json"), "h1_live_nba.json", 2
    TOPIC_ENV, TAG = "NTFY_TOPIC_NBA2H", "basketball"
elif CBB:
    H1_ORDER = ("betonlineag", "betus", "pinnacle", "bovada")
    SPORT_KEY, TABLE, TEAMS = "basketball_ncaab", "h2_table_cbb_pre2022.json", os.path.join(ROOT, "docs", "data", "cbb", "teams")
    PLAYS, H1_FILE, NH1 = os.path.join(ROOT, "docs", "data", "cbb", "plays.json"), "h1_live_cbb.json", 1
    TOPIC_ENV, TAG = "NTFY_TOPIC_CBB2H", "basketball"
else:
    H1_ORDER = ("betonlineag", "betus", "pinnacle")     # 1st-half closers for the 2nd Half System: BetOnline, BetUS, Pinnacle
    SPORT_KEY, TABLE, TEAMS = "americanfootball_ncaaf", "h2_table_through2021.json", os.path.join(ROOT, "docs", "data", "teams")
    PLAYS, H1_FILE, NH1 = os.path.join(ROOT, "docs", "data", "plays.json"), "h1_live_cfb.json", 2
    TOPIC_ENV, TAG = "NTFY_TOPIC", "football"
NOW = dt.datetime.now(dt.timezone.utc)
ET = lambda t: t - dt.timedelta(hours=5)


def row(m):
    return min(abs(m), 40.0)


def units(w, l):
    return w - l * 1.1 if w >= l else l - w * 1.1


# ---------- finished games from the site data ----------
def site_games():
    G = {}
    for f in glob.glob(os.path.join(TEAMS, "*.json")):
        tid = os.path.basename(f)[:-5]
        T = json.load(open(f))
        for s in T["seasons"]:
            for g in s["games"]:
                G.setdefault(g["id"], {"season": s["season"], "sides": {}})["sides"][tid] = g
    return G


def graded(g):
    """From one side's game row: (1H margin a, 2H margin a, 1H pts, 2H pts) or None."""
    ls = g.get("linescore") or {}
    if g.get("state") != "post" or not g.get("score") or len(ls.get("us", [])) < 2 * NH1 or len(ls.get("them", [])) < 2 * NH1:
        return None
    h1a, h1b = sum(ls["us"][:NH1]), sum(ls["them"][:NH1])
    fa, fb = g["score"]
    return h1a, h1b, fa - h1a, fb - h1b


def estimated_ids():
    """Games whose 2nd-half line was estimated by hand (no real closer anywhere): left out of the table and records."""
    f = os.path.join(ROOT, "data", "lines", f"manual_{SPORTNAME}.json")
    d = json.load(open(f)) if os.path.exists(f) else {}
    if not isinstance(d, dict): return set()                # CFB's manual file is a list of lines, with no estimates
    return {k for k, v in d.items() if isinstance(v, dict) and "h2" in (v.get("estimated") or [])}


def build_table(G):
    est = estimated_ids()
    t = json.load(open(os.path.join(ROOT, "data", "system", TABLE)))
    tab = {k: collections.defaultdict(lambda: [0, 0], {float(m): list(v) for m, v in t[k].items()}) for k in ("sp", "O", "U")}
    rec = collections.defaultdict(lambda: [0, 0])
    ourec = collections.defaultdict(lambda: [0, 0])      # 2nd-half over/under record this season [overs, unders]
    cur = max((v["season"] for v in G.values()), default=None)
    for gid, v in G.items():
        tid, g = next(iter(v["sides"].items()))
        r = graded(g)
        if not r or gid in est: continue
        h1a, h1b, h2a, h2b = r
        L = g.get("lines") or {}
        h1, h2 = L.get("h1") or {}, L.get("h2") or {}
        if h2.get("spread") is not None:
            m2 = (h2a - h2b) + h2["spread"]
            if m2 and v["season"] == cur:
                rec[tid][0 if m2 > 0 else 1] += 1
                rec[g["opp"]["id"]][1 if m2 > 0 else 0] += 1
            if h1.get("spread") is not None:
                m1 = (h1a - h1b) + h1["spread"]
                if m1 and m2:
                    cov_won = (m2 > 0) if m1 > 0 else (m2 < 0)
                    tab["sp"][row(m1)][0 if cov_won else 1] += 1
        if h1.get("total") is not None and h2.get("total") is not None:
            d1 = h1a + h1b - h1["total"]; d2 = h2a + h2b - h2["total"]
            if d1 and d2:
                tab["O" if d1 > 0 else "U"][row(d1)][0 if d2 > 0 else 1] += 1
            if d2 and v["season"] == cur:
                ourec[tid][0 if d2 > 0 else 1] += 1
                ourec[g["opp"]["id"]][0 if d2 > 0 else 1] += 1
    return tab, rec, cur, ourec


# ---------- 1st-half closing lines saved before kickoff ----------
def h1_closers():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "probe", "live_h1", "20*.json")))[-3:]:
        for g in json.load(open(f)).values():
            if g.get("sport") != SPORT_KEY: continue
            pre = [s for s in g["snaps"] if s["mins_to_ko"] >= -1]
            for s in reversed(pre):
                for bk in H1_ORDER:                                        # same book for spread and total
                    r = s["books"].get(bk) or {}
                    sp = (r.get("spread") or {}).get(g["away"], [None])[0]
                    tot = (r.get("total") or {}).get("Over", [None])[0]
                    if sp is not None or tot is not None:
                        out.append({"away": g["away"], "home": g["home"], "kickoff": g["kickoff"], "spread_away": sp, "total": tot, "book": bk})
                        break
                else:
                    continue
                break
    return out


def historical_closer(away, home, start):
    """Fallback when no 1st-half line was saved before kickoff: ask The Odds API for the 1st-half spread/total
    as they stood 2 minutes before kickoff (historical endpoint, about 20 credits). Same book order and same-book rule."""
    key = os.environ.get("THEODDSAPI_KEY", "").strip()
    if not key: return None
    B = "https://api.the-odds-api.com/v4"
    try:
        with urllib.request.urlopen(f"{B}/sports/{SPORT_KEY}/events?apiKey={key}", timeout=60) as r: evs = json.load(r)
    except Exception as e:
        print("events error", e); return None
    best = (0, None)
    for ev in evs:
        if abs((dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")) - start).total_seconds()) > 4 * 3600: continue
        sc = min(b.sim(ev["away_team"], away), b.sim(ev["home_team"], home))
        if sc > best[0]: best = (sc, ev)
    if best[0] < 0.72: return None
    ev = best[1]
    cache_f = os.path.join(ROOT, "probe", "live_h1", "historical_closers.json")
    cache = json.load(open(cache_f)) if os.path.exists(cache_f) else {}
    if ev["id"] in cache and (cache[ev["id"]] or {}).get("book", "betonlineag") == H1_ORDER[0]:
        return cache[ev["id"]]
    ko = min(dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")), start)
    when = (ko - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = (f"{B}/historical/sports/{SPORT_KEY}/events/{ev['id']}/odds?apiKey={key}&date={when}"
           f"&bookmakers={','.join(H1_ORDER)}&markets=spreads_h1,totals_h1&oddsFormat=american")
    try:
        with urllib.request.urlopen(url, timeout=60) as r: d = json.load(r).get("data") or {}
    except Exception as e:
        print("historical error", e); return None
    bk = {x["key"]: x for x in d.get("bookmakers") or []}
    for name in H1_ORDER:
        x = bk.get(name)
        if not x: continue
        m = {mm["key"]: mm for mm in x["markets"]}
        sp = next((o["point"] for o in (m.get("spreads_h1") or {}).get("outcomes", []) if o["name"] == ev["away_team"]), None)
        tot = next((o["point"] for o in (m.get("totals_h1") or {}).get("outcomes", []) if o["name"] == "Over"), None)
        if sp is not None or tot is not None:
            print("historical 1H closer", ev["away_team"], "@", ev["home_team"], name, sp, tot)
            cache[ev["id"]] = {"away": ev["away_team"], "home": ev["home_team"], "kickoff": ev["commence_time"], "spread_away": sp, "total": tot, "flip": False, "book": name}
            break
    else:
        cache[ev["id"]] = None
    os.makedirs(os.path.dirname(cache_f), exist_ok=True)
    json.dump(cache, open(cache_f, "w"), indent=1)
    return cache[ev["id"]]


def find_line(closers, away, home, start):
    best = (0, None)
    for c in closers:
        if abs((dt.datetime.fromisoformat(c["kickoff"].replace("Z", "+00:00")) - start).total_seconds()) > 4 * 3600: continue
        sc = min(b.sim(c["away"], away), b.sim(c["home"], home))
        sc2 = min(b.sim(c["away"], home), b.sim(c["home"], away))
        if sc >= sc2 and sc > best[0]: best = (sc, dict(c, flip=False))
        if sc2 > sc and sc2 > best[0]: best = (sc2, dict(c, flip=True))
    return best[1] if best[0] >= 0.72 else None


# ---------- live games at halftime ----------
def live_games():
    day = ET(NOW).strftime("%Y%m%d")
    out = {}
    urls = ([f"{BASE}/site/v2/sports/basketball/nba/scoreboard?dates={day}&limit=100"] if NBA else
            [f"{BASE}/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={day}&groups=50&limit=500"] if CBB else
            [f"{BASE}/site/v2/sports/football/college-football/scoreboard?dates={day}&groups={grp}&limit=400" for grp in (80, 81)])
    for url in urls:
        try:
            d = get(url, tries=2)
        except Exception as e:
            print("scoreboard error", e); continue
        for ev in d.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            st = comp.get("status") or ev.get("status") or {}
            cs = {}
            for c in comp.get("competitors") or []:
                t = c.get("team") or {}
                cs[c.get("homeAway")] = {"id": str(c.get("id") or t.get("id")), "name": t.get("displayName"), "short": t.get("shortDisplayName"),
                                         "loc": t.get("location"), "nick": t.get("name"), "abbr": t.get("abbreviation"),
                                         "ls": [int(x["value"]) for x in c.get("linescores") or [] if isinstance(x.get("value"), (int, float))]}
            if "home" in cs and "away" in cs:
                out[ev["id"]] = {"id": ev["id"], "date": ev.get("date"), "state": (st.get("type") or {}).get("state"),
                                 "name": (st.get("type") or {}).get("name"), "period": st.get("period") or 0,
                                 "completed": (st.get("type") or {}).get("completed"), "away": cs["away"], "home": cs["home"]}
    return out


def notify(p):
    topic = os.environ.get(TOPIC_ENV, "").strip()
    if not topic: return
    body = (f"{p['pick']} ({p['units']}u)\n{p['game']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": f"{'System 3' if p['units'] > 1 else ('System 2' if p['rules'][0] == 'Team records' else 'System 1')} - {p['units']} UNIT{'S' if p['units'] > 1 else ''} - {p['pick']}", "Priority": "high", "Tags": TAG})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def main():
    if os.environ.get("NTFY_TEST"):
        notify({"pick": "Test alert", "units": 1, "rules": ["Table"], "game": ("NBA " if NBA else "College Basketball " if CBB else "") + "2nd Half System Plays",
                "why": ["If you can read this, phone alerts are working."]})
        print("test alert sent")
    store = json.load(open(PLAYS)) if os.path.exists(PLAYS) else {"plays": []}
    seen = {(p["id"], p["market"]) for p in store["plays"]}
    G = site_games()
    tab, rec, season, ourec = build_table(G)
    closers = h1_closers()
    h1_f = os.path.join(ROOT, "data", "lines", H1_FILE)      # feeds the 1st-half lines on the team pages
    h1_saved = json.load(open(h1_f)) if os.path.exists(h1_f) else {}
    h1_before = json.dumps(h1_saved, sort_keys=True)
    new = []
    for e in live_games().values():
        if e["completed"]: continue
        if CBB:      # basketball: halftime, or the 2nd half has started
            if not (e["name"] == "STATUS_HALFTIME" or e["period"] == 2): continue
        else:
            if e["period"] < 2: continue
            if not (e["name"] == "STATUS_HALFTIME" or e["period"] == 3): continue
        a, h = e["away"], e["home"]
        if len(a["ls"]) < NH1 or len(h["ls"]) < NH1: continue
        if any((e["id"], m) in seen for m in ("2H spread", "2H total")) and all((e["id"], m) in seen for m in ("2H spread", "2H total")): continue
        start = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
        ln = find_line(closers, {"id": a["id"], "name": a["name"], "short": a["short"], "loc": a["loc"], "nick": a["nick"], "abbr": a["abbr"]},
                       {"id": h["id"], "name": h["name"], "short": h["short"], "loc": h["loc"], "nick": h["nick"], "abbr": h["abbr"]}, start)
        if not ln:
            ln = historical_closer({"id": a["id"], "name": a["name"], "short": a["short"], "loc": a["loc"], "nick": a["nick"], "abbr": a["abbr"]},
                                   {"id": h["id"], "name": h["name"], "short": h["short"], "loc": h["loc"], "nick": h["nick"], "abbr": h["abbr"]}, start)
        if not ln: print("no 1H line:", a["name"], "@", h["name"]); continue
        h1a, h1h = sum(a["ls"][:NH1]), sum(h["ls"][:NH1])
        sp_away = ln["spread_away"] if not ln["flip"] else (-ln["spread_away"] if ln["spread_away"] is not None else None)
        h1_saved[e["id"]] = {"status": "ok", "book": ln.get("book"), "h1_total": ln["total"],
                             "teams": {a["id"]: {"h1_spread": sp_away}, h["id"]: {"h1_spread": None if sp_away is None else -sp_away}}}
        game = f'{a["short"]} @ {h["short"]}'
        base = {"id": e["id"], "date": e["date"], "game": game, "away_id": a["id"], "home_id": h["id"],
                "half": f'{a["short"]} {h1a}, {h["short"]} {h1h}', "posted": NOW.isoformat(timespec="minutes"),
                "late": e["period"] >= (2 if CBB else 3) and e["name"] != "STATUS_HALFTIME", "status": "pending"}
        # ----- 2H spread -----
        if sp_away is not None and (e["id"], "2H spread") not in seen:
            m1 = (h1a - h1h) + sp_away
            if m1:
                cov, oth = (a, h) if m1 > 0 else (h, a)
                w, l = tab["sp"][row(m1)]
                r1 = ("cov" if w >= l else "oth") if units(w, l) >= TH else None
                rc, ro = rec[cov["id"]], rec[oth["id"]]
                r2 = "cov" if (rc[0] - rc[1] >= GAP and ro[0] - ro[1] <= -GAP) else None
                if (r1 or r2) and not (r1 and r2 and r1 != r2):
                    side = r1 or r2
                    team = cov if side == "cov" else oth
                    n = 2 if (r1 and r2) else 1
                    why = [f'1H: {cov["short"]} covered by {abs(m1):g} ({base["half"]}, {a["short"]} {sp_away:+g})']
                    if r1: why.append(f'Table "Cover by {row(m1):g}{"+" if row(m1) == 40 else ""}": {w}-{l}, {units(w, l):+.1f}u → {"ride" if side == "cov" else "fade"}')
                    why.append(f'2H ATS: {cov["short"]} {rc[0]}-{rc[1]}, {oth["short"]} {ro[0]}-{ro[1]}')
                    new.append(dict(base, market="2H spread", team_id=team["id"], pick=f'{team["short"]} 2H', units=n,
                                    rules=[x for x, y in (("Table", r1), ("Team records", r2)) if y], why=why))
        # ----- 2H total -----
        if ln["total"] is not None and (e["id"], "2H total") not in seen:
            d1 = h1a + h1h - ln["total"]
            if d1:
                k = "O" if d1 > 0 else "U"
                w, l = tab[k][row(d1)]
                r1 = ("over" if w >= l else "under") if units(w, l) >= TH else None
                # System 2 for totals: both teams' 2nd-half O/U records agree (+2 or better the same way)
                oa, oh = ourec[a["id"]], ourec[h["id"]]
                da, dh = oa[0] - oa[1], oh[0] - oh[1]
                r2 = "over" if (da >= GAP and dh >= GAP) else ("under" if (da <= -GAP and dh <= -GAP) else None)
                if (r1 or r2) and not (r1 and r2 and r1 != r2):
                    side = r1 or r2
                    n = 2 if (r1 and r2) else 1
                    why = [f'1H: {"Over" if d1 > 0 else "Under"} by {abs(d1):g} ({h1a + h1h} pts vs {ln["total"]:g})']
                    if r1: why.append(f'Table "{"Over" if d1 > 0 else "Under"} by {row(d1):g}{"+" if row(d1) == 40 else ""}": O {w:g} - U {l:g}, {units(w, l):+.1f}u')
                    why.append(f'2H O/U: {a["short"]} {oa[0]}-{oa[1]}, {h["short"]} {oh[0]}-{oh[1]}')
                    new.append(dict(base, market="2H total", pick=f'2H {"Over" if side == "over" else "Under"}', side=side,
                                    units=n, rules=[x for x, y in (("Table", r1), ("Team records", r2)) if y], why=why))
    if json.dumps(h1_saved, sort_keys=True) != h1_before:
        json.dump(h1_saved, open(h1_f, "w"), indent=1)
    for p in new:
        print("PLAY", p["pick"], p["units"], p["game"]); notify(p)
    store["plays"] += new
    # ----- grade finished plays with the 2nd-half closing line -----
    for p in store["plays"]:
        if p["status"] != "pending": continue
        v = G.get(p["id"])
        if not v: continue
        if p["market"] == "2H spread":
            tid = p["team_id"]
            g, sign = (v["sides"][tid], 1) if tid in v["sides"] else (next(iter(v["sides"].values())), -1)
        else:
            g, sign = next(iter(v["sides"].values())), 1
        r = graded(g)
        h2 = (g.get("lines") or {}).get("h2") or {}
        if not r: continue
        h1a, h1b, h2a, h2b = r
        if p["market"] == "2H spread" and h2.get("spread") is not None:
            m2 = sign * ((h2a - h2b) + h2["spread"])          # the picked team's 2H cover margin
            p["h2_line"] = sign * h2["spread"]
            p["status"] = "P" if m2 == 0 else ("W" if m2 > 0 else "L")
        elif p["market"] == "2H total" and h2.get("total") is not None:
            d2 = h2a + h2b - h2["total"]; p["h2_line"] = h2["total"]
            p["status"] = "P" if d2 == 0 else ("W" if (d2 > 0) == (p["side"] == "over") else "L")
        if p["status"] != "pending":
            ga = v["sides"].get(p["away_id"])
            p["final"] = f'{ga["score"][0]}-{ga["score"][1]}' if ga else None
        if p["status"] != "pending":
            p["result"] = 0 if p["status"] == "P" else (p["units"] if p["status"] == "W" else -1.1 * p["units"])
    store["updated"] = NOW.isoformat(timespec="minutes")
    store["season"] = season
    os.makedirs(os.path.dirname(PLAYS), exist_ok=True)
    json.dump(store, open(PLAYS, "w"), indent=1)
    print(f"{len(new)} new plays; {sum(p['status'] == 'pending' for p in store['plays'])} pending")


if __name__ == "__main__":
    main()
