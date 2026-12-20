"""Save every FBS and FCS game of a season from ESPN's scoreboard, with quarter scores.

Writes data/history/cfb_<season>.json. Finished past seasons are fetched once and
kept; the current season is fetched again on every run.

Usage: python scraper/history.py [season ...]   (default: 2022 through the current season)
"""
import json, os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from espn import get, logo_of, score_of, BASE

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "history")
FIRST = 2022


def current_season(today=None):
    today = today or dt.date.today()
    return today.year if today.month >= 7 else today.year - 1


def compact(ev):
    comp = (ev.get("competitions") or [{}])[0]
    st = (comp.get("status") or ev.get("status") or {}).get("type") or {}
    cs = []
    for c in comp.get("competitors") or []:
        t = c.get("team") or {}
        rank = (c.get("curatedRank") or {}).get("current")
        cs.append({
            "id": str(c.get("id") or t.get("id")),
            "ha": c.get("homeAway"),
            "score": score_of(c),
            "winner": c.get("winner"),
            "ls": [int(x["value"]) if isinstance(x.get("value"), (int, float)) else None
                   for x in c.get("linescores") or []],
            "rank": rank if rank and rank <= 25 else None,
            "loc": t.get("location"), "name": t.get("displayName"), "short": t.get("shortDisplayName"),
            "abbr": t.get("abbreviation"), "nick": t.get("name"), "logo": t.get("logo") or logo_of(t),
        })
    return {
        "id": ev.get("id"), "date": ev.get("date"),
        "season": (ev.get("season") or {}).get("year"), "stype": (ev.get("season") or {}).get("type"),
        "week": (ev.get("week") or {}).get("number"),
        "neutral": bool(comp.get("neutralSite")), "conf_game": bool(comp.get("conferenceCompetition")),
        "venue": (comp.get("venue") or {}).get("fullName"),
        "note": next((n.get("headline") for n in comp.get("notes") or [] if n.get("headline")), None),
        "tv": next((", ".join(b.get("names") or []) for b in comp.get("broadcasts") or [] if b.get("names")), None),
        "state": st.get("state"), "completed": bool(st.get("completed")),
        "detail": st.get("shortDetail") or st.get("detail"),
        "comps": cs,
    }


def fetch(season):
    events = {}
    weeks = [(2, w) for w in range(1, 18)] + [(3, 1)]      # regular season weeks, then all of the postseason
    for stype, week in weeks:
        for gid in (80, 81):
            url = (f"{BASE}/site/v2/sports/football/college-football/scoreboard"
                   f"?dates={season}&seasontype={stype}&week={week}&groups={gid}&limit=400")
            try:
                d = get(url, tries=2)
            except Exception as ex:
                print(f"  skipped {url}: {ex}", file=sys.stderr); continue
            for ev in d.get("events") or []:
                e = compact(ev)
                if e["season"] in (season, None):
                    events[e["id"]] = e
            time.sleep(0.3)
    return sorted(events.values(), key=lambda e: e["date"] or "")


def main():
    os.makedirs(OUT, exist_ok=True)
    cur = current_season()
    seasons = [int(x) for x in sys.argv[1:]] or list(range(FIRST, cur + 1))
    for s in seasons:
        path = os.path.join(OUT, f"cfb_{s}.json")
        if s < cur and os.path.exists(path):
            print(f"{s}: kept ({path})"); continue
        ev = fetch(s)
        done = sum(1 for e in ev if e["completed"])
        with_q = sum(1 for e in ev if e["completed"] and all(len(c["ls"]) >= 4 for c in e["comps"]))
        print(f"{s}: {len(ev)} games, {done} final, {with_q} with quarter scores")
        if not ev:
            print(f"{s}: nothing came back; keeping the old file"); continue
        with open(path, "w") as f:
            json.dump(ev, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
