"""NHL: standings, every game since 2022-23 with period scores, and team pages.

Writes:
  data/history/nhl_<espn year>.json      every game of a season (2027 = the 2026-27 season; no preseason)
  docs/data/nhl/standings.json           East/West conference tables, each with its divisions
  docs/data/nhl/teams.json               one line per team
  docs/data/nhl/teams/<id>.json          each team's seasons, games, period scores and lines

Past seasons are fetched once and kept. For the current season, days already saved are kept,
and the last 3 days plus every day still to come are fetched again.
Lines come later from data/lines/excel_nhl_<espn year>.json (same format as football and college basketball).

Usage: python scraper/nhl.py [espn_year ...]
"""
import json, os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from espn import get, logo_of, wl, pct
from cbb import compact, et_day, team_game
import build
build.ALIAS.update({"montreal canadiens": "montréal canadiens", "st louis blues": "st. louis blues", "utah hockey club": "utah mammoth"})

ROOT = os.path.join(os.path.dirname(__file__), "..")
HIST = os.path.join(ROOT, "data", "history")
LINES = os.path.join(ROOT, "data", "lines")
OUT = os.path.join(ROOT, "docs", "data", "nhl")
API = "https://site.api.espn.com/apis"
SPORT = "hockey/nhl"
FIRST = 2023          # the 2022-23 season


def current_year(today=None):
    today = today or dt.date.today()
    return today.year + 1 if today.month >= 8 else today.year


def days(year):
    d, end = dt.date(year - 1, 10, 1), dt.date(year, 6, 30)
    while d <= end:
        yield d
        d += dt.timedelta(days=1)


def history(year, cur):
    path = os.path.join(HIST, f"nhl_{year}.json")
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
            js = get(f"{API}/site/v2/sports/{SPORT}/scoreboard?dates={d:%Y%m%d}&limit=100", tries=3)
        except Exception as e:
            print(f"  {ds}: {e}", file=sys.stderr); fails += 1; continue
        for gid in [g for g, x in games.items() if x["date"] and et_day(x["date"]) == ds]:
            games.pop(gid)
        for ev in js.get("events") or []:
            e = compact(ev)
            if e["stype"] == 1 or et_day(e["date"]) != ds:      # no preseason
                continue
            games[e["id"]] = e
        if d < dt.date.today() - dt.timedelta(days=3):
            done.add(ds)
        time.sleep(0.15)
    out = sorted(games.values(), key=lambda g: g["date"] or "")
    complete = year < cur and fails == 0
    os.makedirs(HIST, exist_ok=True)
    json.dump({"complete": complete, "days": sorted(done), "games": out}, open(path, "w"), separators=(",", ":"))
    print(f"{year}: {len(out)} games, {sum(g['completed'] for g in out)} final, {fails} failed days")
    return out


def entry_row(e):
    t = e["team"]
    by = {s.get("type"): s for s in e.get("stats", [])}
    val = lambda k: (by.get(k) or {}).get("displayValue")
    num = lambda k: (by.get(k) or {}).get("value")
    summ = lambda k: (by.get(k) or {}).get("summary") or val(k)
    row = {
        "id": t["id"], "name": t.get("displayName"), "short": t.get("shortDisplayName") or t.get("location"),
        "abbr": t.get("abbreviation"), "logo": logo_of(t),
        "overall": summ("total") or "0-0-0", "pts": num("points"), "gp": num("gamesplayed"), "row": num("rotwins"),
        "seed": num("playoffseed"), "home": summ("home"), "away": summ("road"), "div": summ("vsdiv"),
        "l10": summ("lasttengames"), "streak": val("streak"),
        "gf": num("pointsfor"), "ga": num("pointsagainst"), "diff": val("pointdifferential"),
        "so": f'{int(num("shootoutwins") or 0)}-{int(num("shootoutlosses") or 0)}',
    }
    for k in ("pts", "gp", "row", "seed", "gf", "ga"):
        if isinstance(row[k], float): row[k] = int(row[k])
    row["pct"] = round(row["pts"] / (2 * row["gp"]), 3) if row.get("gp") else 0.0
    return row


def standings():
    d = get(f"{API}/v2/sports/{SPORT}/standings")
    dv = get(f"{API}/v2/sports/{SPORT}/standings?level=3")
    division = {}
    for c in dv.get("children") or []:
        for x in c.get("children") or []:
            for e in (x.get("standings") or {}).get("entries") or []:
                division[e["team"]["id"]] = x.get("name")
    tables = []
    for c in d.get("children") or []:
        rows = [entry_row(e) for e in (c.get("standings") or {}).get("entries") or []]
        if not rows:
            continue
        for r in rows:
            r["division"] = division.get(r["id"])
        rows.sort(key=lambda r: (-(r["pts"] or 0), r["gp"] or 0, -(r["row"] or 0)))
        tables.append({"id": c.get("id"), "name": c.get("name"), "abbr": c.get("abbreviation"), "teams": rows})
    season = (d.get("season") or {}).get("year") if isinstance(d.get("season"), dict) else None
    season = season or next(((c.get("standings") or {}).get("season") for c in d.get("children") or []), None)
    return tables, season


def load_lines(year, games):
    """Excel lines matched to ESPN games: {event_id: {team_id: lines}}. Also writes a match report."""
    p = os.path.join(LINES, f"excel_nhl_{year}.json")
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
               "unmatched": unmatched}, open(os.path.join(LINES, f"match_report_nhl_{year}.json"), "w"), indent=1)
    print(f"{year} lines: Excel {len(excel)}, matched {len(matched)}, unmatched {len(unmatched)}, score differences {len(bad)}")
    return out


def main():
    os.makedirs(os.path.join(OUT, "teams"), exist_ok=True)
    cur = current_year()
    years = [int(x) for x in sys.argv[1:]] or list(range(FIRST, cur + 1))

    tables, season = standings()
    if not tables:
        sys.exit("No standings came back from ESPN; keeping the previous data.")
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    yr = season or cur
    label = f"{yr - 1}-{str(yr)[2:]}"
    json.dump({"updated": now, "season": label, "conferences": tables},
              open(os.path.join(OUT, "standings.json"), "w"), separators=(",", ":"))
    index = {r["id"]: {"name": r["name"], "short": r["short"], "abbr": r["abbr"], "logo": r["logo"],
                       "conf": t["name"], "conf_id": t["id"], "division": r.get("division"), "level": "NHL", "standing": r}
             for t in tables for r in t["teams"]}
    # former franchises still in the history (Arizona Coyotes, moved to Utah in 2024): own page, no standings row
    FORMER = {"24"}
    for y in range(FIRST, cur + 1):
        hp = os.path.join(HIST, f"nhl_{y}.json")
        if not os.path.exists(hp): continue
        for e in json.load(open(hp))["games"]:
            for c in e["comps"]:
                if c["id"] in FORMER and c["id"] not in index:
                    index[c["id"]] = {"name": c["name"], "short": c["short"], "abbr": c["abbr"], "logo": c.get("logo"),
                                      "conf": None, "conf_id": None, "division": None, "level": "NHL (former)",
                                      "standing": {"overall": None}}
    nba = set(index)

    per_team = {tid: {} for tid in index}
    for y in sorted(set(years) | set(range(FIRST, cur + 1))):
        hp = os.path.join(HIST, f"nhl_{y}.json")
        games = history(y, cur) if y in years else (json.load(open(hp))["games"] if os.path.exists(hp) else [])
        lines = load_lines(y, games)
        ap = os.path.join(LINES, f"oddsapi_nhl_{y}.json")
        api = json.load(open(ap)) if os.path.exists(ap) else {}
        lp = os.path.join(LINES, "h1_live_nhl.json")
        if os.path.exists(lp):
            live = json.load(open(lp))
            api = {**api, **{k: v for k, v in live.items() if k not in api}}
        dp = os.path.join(LINES, "donbest_nhl.json")
        db = json.load(open(dp)) if os.path.exists(dp) else {}
        mp = os.path.join(LINES, "manual_nhl.json")                 # lines Scotty gives by hand fill first
        if os.path.exists(mp):
            for gid, m in json.load(open(mp)).items():         # merge field by field (keeps DonBest's other lines)
                e = db.setdefault(gid, {"status": "ok", "teams": {}})
                for tid, v in (m.get("teams") or {}).items():
                    e.setdefault("teams", {}).setdefault(tid, {}).update(v)
                e.update({k: v for k, v in m.items() if k not in ("teams", "status", "note")})
        for e in games:
            if len(e["comps"]) != 2:
                continue
            a, b = e["comps"]
            if a["id"] not in nba or b["id"] not in nba:          # All-Star and exhibition games
                continue
            for me, op in ((a, b), (b, a)):
                if me["id"] in per_team:
                    g = team_game(e, me, op, nba, lines, api, db)
                    g["opp"]["rank"] = None
                    per_team[me["id"]].setdefault(y, []).append(g)

    meta = {}
    try:
        tj = get(f"{API}/site/v2/sports/{SPORT}/teams")
        for x in tj["sports"][0]["leagues"][0]["teams"]:
            meta[x["team"]["id"]] = x["team"]
    except Exception as e:
        print("team colors skipped:", e, file=sys.stderr)

    for tid, info in index.items():
        m = meta.get(tid, {})
        seasons = [{"season": y - 1, "games": sorted(g, key=lambda x: x["date"] or "")}
                   for y, g in sorted(per_team[tid].items(), reverse=True)]
        st = info["standing"]
        summary = (info['division'] if " Division" in (info.get('division') or "") else f"{info['division']} Division") if info.get("division") else ("Former franchise" if tid in FORMER else None)
        team = {"id": tid, **{k: info[k] for k in ("name", "short", "abbr", "logo", "conf", "conf_id", "division", "level")},
                "color": m.get("color"), "standing_summary": summary, "standing": st,
                "updated": now, "seasons": seasons}
        json.dump(team, open(os.path.join(OUT, "teams", f"{tid}.json"), "w"), separators=(",", ":"))

    json.dump({"updated": now, "teams": {k: {x: v[x] for x in ("name", "short", "abbr", "logo", "conf", "division")}
                                         for k, v in index.items()}},
              open(os.path.join(OUT, "teams.json"), "w"), separators=(",", ":"))
    print(f"Done. {len(tables)} conferences, {len(index)} teams.")


if __name__ == "__main__":
    main()
