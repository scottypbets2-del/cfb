"""College basketball (men's D-I): standings, every game since 2022-23 with half scores, and team pages.

Writes:
  data/history/cbb_<espn year>.json      every game of a season (2027 = the 2026-27 season)
  docs/data/cbb/standings.json           every D-I conference table
  docs/data/cbb/teams.json               one line per team
  docs/data/cbb/teams/<id>.json          each team's seasons, games, half scores and lines

Past seasons are fetched once and kept. For the current season, days that were already
saved are kept, and the last 3 days plus every day still to come are fetched again.
Lines come later from data/lines/excel_cbb_<espn year>.json (same format as football).

Usage: python scraper/cbb.py [espn_year ...]
"""
import json, os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from espn import get, logo_of, score_of, wl, pct

ROOT = os.path.join(os.path.dirname(__file__), "..")
HIST = os.path.join(ROOT, "data", "history")
LINES = os.path.join(ROOT, "data", "lines")
OUT = os.path.join(ROOT, "docs", "data", "cbb")
API = "https://site.api.espn.com/apis"
SPORT = "basketball/mens-college-basketball"
FIRST = 2023          # the 2022-23 season


def current_year(today=None):
    today = today or dt.date.today()
    return today.year + 1 if today.month >= 7 else today.year


def days(year):
    d, end = dt.date(year - 1, 11, 1), dt.date(year, 4, 12)
    while d <= end:
        yield d
        d += dt.timedelta(days=1)


def compact(ev):
    comp = (ev.get("competitions") or [{}])[0]
    st = (comp.get("status") or ev.get("status") or {}).get("type") or {}
    cs = []
    for c in comp.get("competitors") or []:
        t = c.get("team") or {}
        rank = (c.get("curatedRank") or {}).get("current")
        cs.append({
            "id": str(c.get("id") or t.get("id")), "ha": c.get("homeAway"), "score": score_of(c),
            "winner": c.get("winner"),
            "ls": [int(x["value"]) if isinstance(x.get("value"), (int, float)) else None for x in c.get("linescores") or []],
            "rank": rank if rank and rank <= 25 else None,
            "loc": t.get("location"), "name": t.get("displayName"), "short": t.get("shortDisplayName"),
            "abbr": t.get("abbreviation"), "nick": t.get("name"), "logo": t.get("logo") or logo_of(t),
        })
    return {
        "id": ev.get("id"), "date": ev.get("date"), "timed": ev.get("timeValid", True),
        "season": (ev.get("season") or {}).get("year"), "stype": (ev.get("season") or {}).get("type"),
        "neutral": bool(comp.get("neutralSite")), "conf_game": bool(comp.get("conferenceCompetition")),
        "venue": (comp.get("venue") or {}).get("fullName"),
        "note": next((n.get("headline") for n in comp.get("notes") or [] if n.get("headline")), None),
        "tv": next((((b.get("media") or {}).get("shortName")) for b in comp.get("broadcasts") or []
                    if (b.get("media") or {}).get("shortName")), None)
              or next((", ".join(b.get("names") or []) for b in comp.get("broadcasts") or [] if b.get("names")), None),
        "state": st.get("state"), "completed": bool(st.get("completed")),
        "detail": st.get("shortDetail") or st.get("detail"), "comps": cs,
    }


def history(year, cur):
    path = os.path.join(HIST, f"cbb_{year}.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    if year < cur and old.get("complete"):
        print(f"{year}: kept"); return old["games"]
    games = {g["id"]: g for g in old.get("games", [])}
    done = set(old.get("days", []))
    soon = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    fails = 0
    for d in days(year):
        ds = d.isoformat()
        if ds in done and (year < cur or ds < soon):
            continue
        try:
            js = get(f"{API}/site/v2/sports/{SPORT}/scoreboard?dates={d:%Y%m%d}&groups=50&limit=500", tries=3)
        except Exception as e:
            print(f"  {ds}: {e}", file=sys.stderr); fails += 1; continue
        for gid in [g for g, x in games.items() if x["date"] and et_day(x["date"]) == ds]:
            games.pop(gid)                       # drop that day's old copies (postponed / moved games)
        for ev in js.get("events") or []:
            e = compact(ev)
            if et_day(e["date"]) == ds:
                games[e["id"]] = e
        if d < dt.date.today() - dt.timedelta(days=3):
            done.add(ds)
        time.sleep(0.2)
    out = sorted(games.values(), key=lambda g: g["date"] or "")
    complete = year < cur and fails == 0
    os.makedirs(HIST, exist_ok=True)
    json.dump({"complete": complete, "days": sorted(done), "games": out}, open(path, "w"), separators=(",", ":"))
    print(f"{year}: {len(out)} games, {sum(g['completed'] for g in out)} final, {fails} failed days")
    return out


def et_day(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (t - dt.timedelta(hours=5)).date().isoformat()


def entry_row(e):
    t = e["team"]
    by = {s.get("type"): s for s in e.get("stats", [])}
    val = lambda k: (by.get(k) or {}).get("displayValue")
    num = lambda k: (by.get(k) or {}).get("value")
    summ = lambda k: (by.get(k) or {}).get("summary") or val(k)
    row = {
        "id": t["id"], "name": t.get("displayName"), "short": t.get("shortDisplayName") or t.get("location"),
        "abbr": t.get("abbreviation"), "logo": logo_of(t),
        "conf": summ("vsconf") or "0-0", "conf_pf": num("vsconf_pointsfor"), "conf_pa": num("vsconf_pointsagainst"),
        "overall": summ("total") or "0-0", "pf": num("pointsfor"), "pa": num("pointsagainst"),
        "home": summ("home"), "away": summ("road"), "streak": val("streak"),
        "ap": summ("vsaprankedteams"), "usa": summ("vsusarankedteams"),
    }
    row["conf_pct"], row["pct"] = pct(row["conf"]), pct(row["overall"])
    for k in ("conf_pf", "conf_pa", "pf", "pa"):
        if isinstance(row[k], float):
            row[k] = int(row[k])
    return row


def standings():
    d = get(f"{API}/v2/sports/{SPORT}/standings?group=50")
    tables = []
    for c in d.get("children") or []:
        rows = [entry_row(e) for e in (c.get("standings") or {}).get("entries") or []]
        if not rows:
            continue
        rows.sort(key=lambda r: (-r["conf_pct"], -wl(r["conf"])[0], -r["pct"], -wl(r["overall"])[0], r["short"] or ""))
        tables.append({"id": c.get("id"), "name": c.get("name"), "abbr": c.get("abbreviation") or c.get("shortName"),
                       "parent": None, "level": "D-I", "teams": rows})
    season = next(((c.get("standings") or {}).get("season") for c in d.get("children") or []), None)
    tables.sort(key=lambda t: t["name"])
    return tables, season


import build
build.ALIAS.update({
    "va commonwealth": "vcu", "coll of charleston": "charleston", "college of charleston": "charleston",
    "detroit": "detroit mercy", "nebraska omaha": "omaha", "illinois chicago": "uic", "iupui": "iu indy",
    "md baltimore co": "umbc", "umkc": "kansas city", "arkansas little rock": "little rock",
    "wisc green bay": "green bay", "ipfw": "purdue fw", "wisc milwaukee": "milwaukee", "hawaii": "hawaii",
})


def load_lines(year, games):
    """Excel lines matched to ESPN games: {event_id: {team_id: lines}}. Also writes a match report."""
    p = os.path.join(LINES, f"excel_cbb_{year}.json")
    if not os.path.exists(p):
        return {}
    excel = build.dedupe(json.load(open(p)))
    ev = [e for e in games if len(e["comps"]) == 2]
    matched, unmatched = build.match(excel, ev)
    bad = build.score_mismatches(matched, ev)
    by_id = {e["id"]: e for e in ev}
    out = {}
    for eid, (xg, flip) in matched.items():
        e = by_id[eid]
        for k in (0, 1):
            side = (1 - k) if flip else k
            L = build.lines_for(xg, side)
            if L:
                out.setdefault(eid, {})[e["comps"][k]["id"]] = L
    json.dump({"season": year, "excel_games": len(excel), "matched": len(matched), "score_mismatches": bad,
               "unmatched": unmatched}, open(os.path.join(LINES, f"match_report_cbb_{year}.json"), "w"), indent=1)
    print(f"{year} lines: Excel {len(excel)}, matched {len(matched)}, unmatched {len(unmatched)}, score differences {len(bad)}")
    return out


def team_game(e, me, op, d1, lines, api=None, db=None):
    st_post = e["stype"] == 3
    final = e["completed"] and me["score"] is not None and op["score"] is not None
    g = {
        "id": e["id"], "date": e["date"], "timed": e.get("timed", True),
        "week": None, "season_type": "post" if st_post else "reg",
        "ha": "neutral" if e["neutral"] else me["ha"],
        "opp": {"id": op["id"], "name": op["name"], "short": op["short"] or op["loc"], "abbr": op["abbr"],
                "logo": op["logo"], "rank": op["rank"], "d1": op["id"] in d1},
        "state": e["state"], "detail": e["detail"], "note": e["note"], "tv": e["tv"], "venue": e["venue"],
        "conf_game": e["conf_game"],
    }
    if e["state"] == "post" and not e["completed"]:      # canceled / postponed
        g["detail"] = e["detail"] or "Canceled"
        return g
    if e["state"] in ("in", "post"):
        g["score"] = [me["score"], op["score"]]
    if final:
        g["result"] = "W" if me["score"] > op["score"] else "L" if me["score"] < op["score"] else "T"
    if len(me["ls"]) >= 2 and len(op["ls"]) >= 2:
        g["linescore"] = {"us": me["ls"], "them": op["ls"]}
    L = (lines.get(e["id"]) or {}).get(me["id"])
    if db and e["id"] in db:                          # DonBest closers (BetOnline, BetUS) fill blanks first
        L = build.fill_gaps(L, db[e["id"]], me["id"])
    if api and e["id"] in api:                        # The Odds API fills only what is still blank
        L = build.fill_gaps(L, api[e["id"]], me["id"])
    if L:
        g["lines"] = L
    return g


def main():
    os.makedirs(os.path.join(OUT, "teams"), exist_ok=True)
    cur = current_year()
    years = [int(x) for x in sys.argv[1:]] or list(range(FIRST, cur + 1))

    tables, season = standings()
    if not tables:
        sys.exit("No standings came back from ESPN; keeping the previous data.")
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    label = f"{(season or cur) - 1}-{str(season or cur)[2:]}"
    json.dump({"updated": now, "season": label, "conferences": tables},
              open(os.path.join(OUT, "standings.json"), "w"), separators=(",", ":"))
    index = {r["id"]: {"name": r["name"], "short": r["short"], "abbr": r["abbr"], "logo": r["logo"],
                       "conf": t["name"], "conf_id": t["id"], "level": "D-I", "standing": r}
             for t in tables for r in t["teams"]}
    d1 = set(index)

    per_team = {tid: {} for tid in index}
    dp = os.path.join(LINES, "donbest_cbb.json")
    db = json.load(open(dp)) if os.path.exists(dp) else {}
    for y in sorted(set(years) | set(range(FIRST, cur + 1))):
        games = history(y, cur) if y in years else (json.load(open(os.path.join(HIST, f"cbb_{y}.json")))["games"]
                                                   if os.path.exists(os.path.join(HIST, f"cbb_{y}.json")) else [])
        lines = load_lines(y, games)
        ap = os.path.join(LINES, f"oddsapi_cbb_{y}.json")
        api = json.load(open(ap)) if os.path.exists(ap) else {}
        lp = os.path.join(LINES, "h1_live_cbb.json")                   # live 1st-half closers (BetOnline, BetUS, Bovada)
        if os.path.exists(lp):
            live = json.load(open(lp))
            api = {**api, **{k: v for k, v in live.items() if k not in api}}
        for e in games:
            if len(e["comps"]) != 2:
                continue
            a, b = e["comps"]
            for me, op in ((a, b), (b, a)):
                if me["id"] in per_team:
                    per_team[me["id"]].setdefault(y, []).append(team_game(e, me, op, d1, lines, api, db))

    meta = {}
    try:
        tj = get(f"{API}/site/v2/sports/{SPORT}/teams?groups=50&limit=500")
        for x in tj["sports"][0]["leagues"][0]["teams"]:
            meta[x["team"]["id"]] = x["team"]
    except Exception as e:
        print("team colors skipped:", e, file=sys.stderr)

    for tid, info in index.items():
        m = meta.get(tid, {})
        seasons = [{"season": y - 1, "games": sorted(g, key=lambda x: x["date"] or "")}
                   for y, g in sorted(per_team[tid].items(), reverse=True)]
        team = {"id": tid, **{k: info[k] for k in ("name", "short", "abbr", "logo", "conf", "conf_id", "level")},
                "color": m.get("color"), "standing_summary": None, "standing": info["standing"],
                "updated": now, "seasons": seasons}
        json.dump(team, open(os.path.join(OUT, "teams", f"{tid}.json"), "w"), separators=(",", ":"))

    json.dump({"updated": now, "teams": {k: {x: v[x] for x in ("name", "short", "abbr", "logo", "conf", "level")}
                                         for k, v in index.items()}},
              open(os.path.join(OUT, "teams.json"), "w"), separators=(",", ":"))
    print(f"Done. {len(tables)} conferences, {len(index)} teams.")


if __name__ == "__main__":
    main()
