"""Combine ESPN games (all seasons) with the betting lines and write each team's seasons.

Inputs:
  docs/data/teams/<id>.json        current-season team files written by espn.py
  data/history/cfb_<season>.json   every game of each season, with quarter scores (history.py)
  data/lines/excel_cfb_<season>.json   lines typed into the daily Excel sheets
Output:
  docs/data/teams/<id>.json gets "seasons": [{season, games}, ...] (newest first)
  data/lines/match_report_<season>.json  Excel games that could not be matched
"""
import json, os, re, glob, difflib, datetime as dt
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..")
TEAMS = os.path.join(ROOT, "docs", "data", "teams")
HIST = os.path.join(ROOT, "data", "history")
LINES = os.path.join(ROOT, "data", "lines")

# Excel spellings that are not close to any ESPN name
ALIAS = {
    "central florida": "ucf", "miami ohio": "miami oh", "miami fl": "miami", "miami florida": "miami",
    "southern cal": "usc", "southern california": "usc", "louisiana state": "lsu", "brigham young": "byu",
    "texas christian": "tcu", "southern methodist": "smu", "connecticut": "uconn", "massachusetts": "umass",
    "nevada las vegas": "unlv", "texas el paso": "utep", "texas san antonio": "utsa", "alabama birmingham": "uab",
    "louisiana lafayette": "louisiana", "ul lafayette": "louisiana", "louisiana monroe": "ul monroe",
    "ulm": "ul monroe", "florida international": "fiu", "fla international": "fiu", "florida atlantic": "fau",
    "middle tennessee state": "middle tennessee", "mtsu": "middle tennessee", "ole miss": "ole miss",
    "mississippi": "ole miss", "north carolina state": "nc state", "pittsburgh": "pitt", "appalachian state": "app st", "appalachian st": "app st",
    "tennessee martin": "ut martin", "texas a&m commerce": "east texas a and m", "texas a and m commerce": "east texas a and m",
    "houston baptist": "houston christian", "hawaii": "hawai i", "san jose state": "san jose st",
    "southern miss": "southern mississippi", "kent": "kent st", "sam houston state": "sam houston",
    "army west point": "army", "east tennessee state": "east tennessee st", "etsu": "east tennessee st",
}


def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace("’", "")
    s = re.sub(r"[().,\-/]", " ", s)
    s = re.sub(r"\bstate\b", "st", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def aliases(c):
    out = {norm(x) for x in (c.get("loc"), c.get("short"), c.get("abbr"), c.get("name")) if x}
    if c.get("name") and c.get("nick"):
        out.add(norm(c["name"].replace(c["nick"], "")))
    return {a for a in out if a}


_cache = {}


def sim(excel_name, c):
    key = (excel_name, c["id"], c.get("name"))
    if key in _cache:
        return _cache[key]
    n0 = norm(excel_name)
    names = {n0, norm(ALIAS.get(n0, ALIAS.get(excel_name.lower().strip(), n0)))}
    best = 0.0
    for a in aliases(c):
        for n in names:
            best = 1.0 if n == a else max(best, difflib.SequenceMatcher(None, n, a).ratio())
            if best == 1.0: break
        if best == 1.0: break
    _cache[key] = best
    return best


def et_date(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (t - dt.timedelta(hours=5)).date()


def match(excel, events):
    """Return {(event_id): (excel_game, flipped)} and the list of unmatched Excel games."""
    by_day = defaultdict(list)
    for e in events:
        if e.get("date") and len(e["comps"]) == 2:
            by_day[et_date(e["date"])].append(e)
    post = [e for e in events if e.get("stype") == 3 and len(e["comps"]) == 2]
    cands = []
    for i, g in enumerate(excel):
        if g["date"]:
            d = dt.date.fromisoformat(g["date"])
            pool = [(e, 0.0) for e in by_day[d]] + [(e, 0.08) for k in (-1, 1) for e in by_day[d + dt.timedelta(days=k)]]
            # bowl tabs are sometimes dated before the games on them
            pool += [(e, 0.15) for e in post if 2 <= (et_date(e["date"]) - d).days <= 16]
        else:                      # undated tab (2022 "Bowls"): any postseason game
            pool = [(e, 0.0) for e in post]
        for e, pen in pool:
            c0, c1 = e["comps"]
            a0, h1 = sim(g["away"], c0), sim(g["home"], c1)
            a1, h0 = sim(g["away"], c1), sim(g["home"], c0)
            if min(a0, h1) >= min(a1, h0):
                lo, sc, flip = min(a0, h1), a0 + h1, False
            else:
                lo, sc, flip = min(a1, h0), a1 + h0, True
            if lo >= 0.72:
                cands.append((sc - pen, i, e["id"], flip))
    cands.sort(reverse=True)
    used_g, used_e, out = set(), set(), {}
    for sc, i, eid, flip in cands:
        if i in used_g or eid in used_e:
            continue
        used_g.add(i); used_e.add(eid)
        out[eid] = (excel[i], flip)
    unmatched = [g for i, g in enumerate(excel) if i not in used_g]
    return out, unmatched


def score_mismatches(matched, events):
    ev = {e["id"]: e for e in events}
    bad = []
    for eid, (g, flip) in matched.items():
        e = ev[eid]
        if not e["completed"] or not g.get("score_f") or None in g["score_f"]:
            continue
        a, h = (e["comps"][1], e["comps"][0]) if flip else (e["comps"][0], e["comps"][1])
        if [a["score"], h["score"]] != [int(x) for x in g["score_f"]] and sum(g["score_f"]) > 0:
            bad.append({"date": g["date"], "excel": f'{g["away"]} {g["score_f"][0]:.0f} @ {g["home"]} {g["score_f"][1]:.0f}',
                        "espn": f'{a["name"]} {a["score"]} vs {h["name"]} {h["score"]}'})
    return bad


def apply_fixes(excel, season):
    path = os.path.join(LINES, "corrections_cfb.json")
    fixes = [f for f in (json.load(open(path)) if os.path.exists(path) else []) if f["season"] == season]
    for g in excel:
        for f in fixes:
            if g["tab"] == f["tab"] and g["away"] == f["away"] and g["home"] == f["home"]:
                g["away"] = f.get("new_away", g["away"]); g["home"] = f.get("new_home", g["home"])
    return excel


FIELDS = ("open_spread", "close_spread", "open_total", "close_total", "ml",
          "h1_spread", "h1_total", "h2_spread", "h2_total")


def apply_manual(excel, season):
    """Lines typed in by hand (data/lines/manual_cfb.json). Spreads are the AWAY team's number;
    ml is [away, home]. They fill or replace the Excel values for that game, or add the game."""
    path = os.path.join(LINES, "manual_cfb.json")
    rows = [m for m in (json.load(open(path)) if os.path.exists(path) else []) if m["season"] == season]
    for m in rows:
        g = next((x for x in excel if x["date"] == m["date"]
                  and norm(x["away"]) == norm(m["away"]) and norm(x["home"]) == norm(m["home"])), None)
        if g is None:
            g = {"date": m["date"], "tab": "manual", "time": None, "away": m["away"], "home": m["home"],
                 "site": None, "score_1h": None, "score_2h": None, "score_f": None, **{f: None for f in FIELDS}}
            excel.append(g)
        for f in FIELDS:
            if f in m and m[f] is not None:
                v = m[f]
                g[f] = [v, -v] if f.endswith("_spread") else v
    return excel


def dedupe(excel):
    """The same game typed twice on one tab counts once."""
    seen, out = set(), []
    for g in excel:
        k = (g["tab"], g["away"], g["home"])
        if k not in seen:
            seen.add(k); out.append(g)
    return out


def fill_gaps(L, f, tid):
    """Fill blanks in one team's lines from data/lines/oddsapi_cfb.json (never replaces a line)."""
    if not f or f.get("status") != "ok":
        return L
    L = L or {}
    me = (f.get("teams") or {}).get(tid, {})
    def put(group, key, val):
        if val is None:
            return
        d = L.setdefault(group, {})
        if d.get(key) is None:
            d[key] = val
    put("spread", "close", me.get("spread"))
    put("total", "close", f.get("total"))
    put("ml", "close", me.get("ml"))
    put("h1", "spread", me.get("h1_spread"))
    put("h1", "total", f.get("h1_total"))
    put("h2", "spread", me.get("h2_spread"))
    put("h2", "total", f.get("h2_total"))
    return L or None


def lines_for(g, side):
    """Lines from one team's point of view. side 0 = Excel away row, 1 = home row."""
    pick = lambda p: p[side] if p else None
    L = {}
    sp = {"open": pick(g["open_spread"]), "close": pick(g["close_spread"])}
    tt = {"open": g["open_total"], "close": g["close_total"]}
    if any(v is not None for v in sp.values()): L["spread"] = sp
    if any(v is not None for v in tt.values()): L["total"] = tt
    if g["ml"] and pick(g["ml"]) is not None: L["ml"] = {"close": pick(g["ml"])}
    for k in ("h1", "h2"):
        s, t = pick(g[f"{k}_spread"]), g[f"{k}_total"]
        if s is not None or t is not None:
            L[k] = {"spread": s, "total": t}
    return L or None


def game_from_event(e, me, op):
    ha = "neutral" if e["neutral"] else me["ha"]
    g = {
        "id": e["id"], "date": e["date"], "timed": True, "week": None if e.get("stype") == 3 else e.get("week"),
        "season_type": "post" if e.get("stype") == 3 else "reg", "ha": ha,
        "opp": {"id": op["id"], "name": op["name"], "short": op["short"] or op["loc"], "abbr": op["abbr"],
                "logo": op["logo"], "rank": op.get("rank")},
        "state": e["state"], "detail": e["detail"], "note": e["note"], "tv": e.get("tv"),
        "venue": e["venue"], "conf_game": e["conf_game"],
    }
    if e["state"] in ("in", "post"):
        g["score"] = [me["score"], op["score"]]
    if e["completed"] and g.get("score") and None not in g["score"]:
        a, b = g["score"]
        g["result"] = "W" if a > b else "L" if b > a else "T"
    return g


def main():
    team_files = {os.path.basename(p)[:-5]: p for p in glob.glob(os.path.join(TEAMS, "*.json"))}
    teams = {tid: json.load(open(p)) for tid, p in team_files.items()}
    hist_files = sorted(glob.glob(os.path.join(HIST, "cfb_*.json")))
    if not hist_files:
        print("No history yet; nothing to build."); return
    cur = max(int(re.search(r"cfb_(\d{4})", p)[1]) for p in hist_files)

    per_team = defaultdict(dict)       # tid -> season -> [games]
    fp = os.path.join(LINES, "oddsapi_cfb.json")
    FILL = json.load(open(fp)) if os.path.exists(fp) else {}
    dp = os.path.join(LINES, "donbest_cfb.json")          # DonBest Line History (BetOnline, BetUS)
    FILL_DB = json.load(open(dp)) if os.path.exists(dp) else {}
    hp = os.path.join(LINES, "h1_live_cfb.json")          # 1st-half closers saved by the 2nd Half System (BetOnline, BetUS, Pinnacle)
    FILL_H1 = json.load(open(hp)) if os.path.exists(hp) else {}
    summary = []
    for p in hist_files:
        season = int(re.search(r"cfb_(\d{4})", p)[1])
        events = json.load(open(p))
        xl_path = os.path.join(LINES, f"excel_cfb_{season}.json")
        excel = json.load(open(xl_path)) if os.path.exists(xl_path) else []
        # hand fixes for rows whose team names were typed wrong (checked against ESPN's scores)
        excel = apply_manual(dedupe(apply_fixes(excel, season)), season)
        matched, unmatched = match(excel, events) if excel else ({}, [])
        bad = score_mismatches(matched, events)
        json.dump({"season": season, "excel_games": len(excel), "matched": len(matched),
                   "score_mismatches": bad, "unmatched": unmatched}, open(os.path.join(LINES, f"match_report_{season}.json"), "w"), indent=1)
        summary.append(f"{season}: {len(events)} ESPN games, Excel {len(excel)}, matched {len(matched)}, unmatched {len(unmatched)}, score mismatches {len(bad)}")

        cur_games = {}
        if season == cur:   # current season: keep espn.py's rows (future games, TV) and add to them
            for tid, T in teams.items():
                for g in T.get("games") or []:
                    cur_games[(tid, g["id"])] = g
        for e in events:
            if len(e["comps"]) != 2:
                continue
            m = matched.get(e["id"])
            for k in (0, 1):
                me, op = e["comps"][k], e["comps"][1 - k]
                tid = me["id"]
                if tid not in teams:
                    continue
                g = cur_games.pop((tid, e["id"]), None) or game_from_event(e, me, op)
                if not e["completed"] and e["state"] == "post":
                    # canceled / postponed: ESPN shows 0-0; keep it out of every record
                    g.pop("score", None); g.pop("result", None); g.pop("lines", None)
                    g["detail"] = e["detail"] or "Canceled"
                    per_team[tid].setdefault(season, []).append(g)
                    continue
                if len(me["ls"]) >= 4 and len(op["ls"]) >= 4:
                    g["linescore"] = {"us": me["ls"], "them": op["ls"]}
                if m:
                    xg, flip = m
                    # not flipped: Excel away row = comps[0], home row = comps[1]
                    side = (1 - k) if flip else k
                    L = lines_for(xg, side)
                    if L: g["lines"] = L
                for src in (FILL_DB, FILL_H1, FILL):
                    if e["id"] in src:
                        L = fill_gaps(g.get("lines"), src[e["id"]], tid)
                        if L: g["lines"] = L
                per_team[tid].setdefault(season, []).append(g)
        if season == cur:   # anything espn.py had that the scoreboard did not (e.g. far-future games)
            for (tid, gid), g in cur_games.items():
                per_team[tid].setdefault(season, []).append(g)

    for tid, T in teams.items():
        seasons = per_team.get(tid, {})
        if cur not in seasons:
            seasons[cur] = T.get("games") or []
        T["seasons"] = [{"season": s, "games": sorted(gs, key=lambda g: g.get("date") or "")}
                        for s, gs in sorted(seasons.items(), reverse=True)]
        T.pop("games", None)
        with open(team_files[tid], "w") as f:
            json.dump(T, f, separators=(",", ":"))
    print("\n".join(summary))


if __name__ == "__main__":
    main()
