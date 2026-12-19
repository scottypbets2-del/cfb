"""Collect college football standings and team schedules from ESPN's public JSON feeds.

Writes:
  docs/data/standings.json   every FBS and FCS conference table
  docs/data/teams.json       one line per team (for lookups)
  docs/data/teams/<id>.json  each team's record and full schedule/results
"""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

BASE = "https://site.api.espn.com/apis"
LEVELS = [("FBS", 80), ("FCS", 81)]
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "data")
UA = {"User-Agent": "Mozilla/5.0 (ScottyPBets standings updater)", "Accept": "application/json"}


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if i == tries - 1:
                raise
            print(f"  retry {i + 1} for {url}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))


def wl(s):
    """'8-4' or '8-4-1' -> (wins, losses, ties)"""
    try:
        p = [int(x) for x in (s or "").split("-")]
        return (p + [0, 0, 0])[:3]
    except ValueError:
        return [0, 0, 0]


def pct(s):
    w, l, t = wl(s)
    g = w + l + t
    return round((w + t / 2) / g, 3) if g else 0.0


def logo_of(team):
    logos = team.get("logos") or []
    for lg in logos:
        if "default" in (lg.get("rel") or []):
            return lg.get("href")
    return logos[0]["href"] if logos else team.get("logo")


def entry_row(e):
    t = e["team"]
    by_type = {}
    for s in e.get("stats", []):
        by_type[s.get("type")] = s
    val = lambda k: (by_type.get(k) or {}).get("displayValue")
    num = lambda k: (by_type.get(k) or {}).get("value")
    summ = lambda k: (by_type.get(k) or {}).get("summary") or val(k)
    row = {
        "id": t["id"],
        "name": t.get("displayName"),
        "short": t.get("shortDisplayName") or t.get("location"),
        "abbr": t.get("abbreviation"),
        "logo": logo_of(t),
        "conf": summ("vsconf") or "0-0",
        "conf_pf": num("vsconf_pointsfor"),
        "conf_pa": num("vsconf_pointsagainst"),
        "overall": summ("total") or "0-0",
        "pf": num("pointsfor"),
        "pa": num("pointsagainst"),
        "home": summ("homerecord"),
        "away": summ("awayrecord"),
        "streak": val("streak"),
        "ap": summ("vsaprankedteams"),
        "usa": summ("vsusarankedteams"),
    }
    row["conf_pct"] = pct(row["conf"])
    row["pct"] = pct(row["overall"])
    for k in ("conf_pf", "conf_pa", "pf", "pa"):
        if isinstance(row[k], float):
            row[k] = int(row[k])
    return row


def tables(node, level, parent=None):
    """Walk the standings tree; every node holding entries becomes a table."""
    out = []
    entries = (node.get("standings") or {}).get("entries")
    if entries:
        rows = [entry_row(e) for e in entries]
        rows.sort(key=lambda r: (-r["conf_pct"], -r["pct"], -wl(r["overall"])[0], r["short"] or ""))
        out.append({
            "id": node.get("id"),
            "name": node.get("name"),
            "abbr": node.get("abbreviation") or node.get("shortName"),
            "parent": parent,
            "level": level,
            "teams": rows,
        })
    for ch in node.get("children") or []:
        out += tables(ch, level, parent=node.get("name") if node.get("isConference") else parent)
    return out


def score_of(c):
    s = c.get("score")
    if isinstance(s, dict):
        v = s.get("value")
        return int(v) if v is not None else None
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def game_row(ev, team_id):
    comp = (ev.get("competitions") or [{}])[0]
    cs = comp.get("competitors") or []
    me = next((c for c in cs if str(c.get("id")) == str(team_id)), None)
    op = next((c for c in cs if str(c.get("id")) != str(team_id)), None)
    if not me or not op:
        return None
    st = (comp.get("status") or ev.get("status") or {}).get("type") or {}
    ot = op.get("team") or {}
    rank = (op.get("curatedRank") or {}).get("current")
    ha = "neutral" if comp.get("neutralSite") else me.get("homeAway")
    g = {
        "id": ev.get("id"),
        "date": ev.get("date"),
        "timed": ev.get("timeValid", True),
        "week": (ev.get("week") or {}).get("text") or (ev.get("week") or {}).get("number"),
        "season_type": (ev.get("seasonType") or {}).get("abbreviation"),
        "ha": ha,
        "opp": {
            "id": ot.get("id"),
            "name": ot.get("displayName") or ot.get("location"),
            "short": ot.get("shortDisplayName") or ot.get("location"),
            "abbr": ot.get("abbreviation"),
            "logo": logo_of(ot),
            "rank": rank if rank and rank <= 25 else None,
        },
        "state": st.get("state"),
        "detail": st.get("shortDetail") or st.get("detail"),
        "note": next((n.get("headline") for n in comp.get("notes") or [] if n.get("headline")), None),
        "tv": next((((b.get("media") or {}).get("shortName")) for b in comp.get("broadcasts") or []), None),
        "venue": (comp.get("venue") or {}).get("fullName"),
        "conf_game": comp.get("conferenceCompetition"),
    }
    if st.get("state") in ("in", "post"):
        g["score"] = [score_of(me), score_of(op)]
    if st.get("completed"):
        if me.get("winner") is True:
            g["result"] = "W"
        elif op.get("winner") is True:
            g["result"] = "L"
        elif g.get("score") and None not in g["score"]:
            a, b = g["score"]
            g["result"] = "W" if a > b else "L" if b > a else "T"
    return g


def main():
    os.makedirs(os.path.join(OUT, "teams"), exist_ok=True)
    all_tables, season = [], None
    for level, gid in LEVELS:
        print(f"Standings: {level}")
        d = get(f"{BASE}/v2/sports/football/college-football/standings?group={gid}")
        tbls = tables(d, level)
        season = season or next(((c.get("standings") or {}).get("season") for c in d.get("children") or []
                                 if (c.get("standings") or {}).get("season")), None)
        all_tables += tbls
        time.sleep(1)

    if not all_tables:
        sys.exit("No standings came back from ESPN; keeping the previous data.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(os.path.join(OUT, "standings.json"), "w") as f:
        json.dump({"updated": now, "season": season, "conferences": all_tables}, f, separators=(",", ":"))

    index = {}
    for t in all_tables:
        conf_name = t["parent"] or t["name"]
        for r in t["teams"]:
            index[r["id"]] = {"name": r["name"], "short": r["short"], "abbr": r["abbr"], "logo": r["logo"],
                              "conf": conf_name, "conf_id": t["id"], "level": t["level"], "standing": r}

    print(f"Schedules for {len(index)} teams")
    failures = 0
    for n, (tid, info) in enumerate(sorted(index.items())):
        games, meta = {}, {}
        for stype in (2, 3):
            try:
                d = get(f"{BASE}/site/v2/sports/football/college-football/teams/{tid}/schedule?seasontype={stype}")
            except Exception as e:
                print(f"  {info['short']}: schedule type {stype} failed: {e}", file=sys.stderr)
                failures += 1
                continue
            meta = meta or d.get("team") or {}
            for ev in d.get("events") or []:
                g = game_row(ev, tid)
                if g:
                    opp = index.get(str(g["opp"]["id"]))
                    g["conf_game"] = bool(g["season_type"] == "reg" and opp and opp["conf"] == info["conf"]
                                          and info["conf"] not in ("FBS Independents", "FCS Independents"))
                    games[g["id"]] = g
            time.sleep(0.25)
        team = {
            "id": tid,
            **{k: info[k] for k in ("name", "short", "abbr", "logo", "conf", "conf_id", "level")},
            "color": meta.get("color"),
            "standing_summary": meta.get("standingSummary"),
            "standing": info["standing"],
            "games": sorted(games.values(), key=lambda g: g["date"] or ""),
            "updated": now,
        }
        with open(os.path.join(OUT, "teams", f"{tid}.json"), "w") as f:
            json.dump(team, f, separators=(",", ":"))
        if n % 25 == 0:
            print(f"  {n}/{len(index)}")

    with open(os.path.join(OUT, "teams.json"), "w") as f:
        json.dump({"updated": now, "teams": {k: {x: v[x] for x in ("name", "short", "abbr", "logo", "conf", "level")}
                                             for k, v in index.items()}}, f, separators=(",", ":"))
    print(f"Done. {len(all_tables)} conference tables, {len(index)} teams, {failures} failed schedule requests.")


if __name__ == "__main__":
    main()
