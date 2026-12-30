"""Schedule feeds: docs/data/schedule_season.json (every FBS/FCS game of the season, for /cfb/schedule/, grouped by
week with the postseason as "Bowls") and docs/data/schedule.json (the few days around today, for the homepage).
Finished games carry their closing spread/total from the site data; upcoming games carry the current market
line from docs/data/projections.json. Today's games get live status and scores from ESPN's scoreboard."""
import json, os, sys, glob, datetime as dt
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
from espn import get, BASE

NOW = dt.datetime.now(dt.timezone.utc)


def season_now():
    d = (NOW - dt.timedelta(hours=5)).date()
    return d.year if d.month >= 7 else d.year - 1


def live_overlay():
    out = {}
    day = (NOW - dt.timedelta(hours=5)).strftime("%Y%m%d")
    for grp in (80, 81):
        try:
            d = get(f"{BASE}/site/v2/sports/football/college-football/scoreboard?dates={day}&groups={grp}&limit=400", tries=2)
        except Exception as e:
            print("scoreboard error", e); continue
        for ev in d.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            st = ((comp.get("status") or ev.get("status") or {}).get("type") or {})
            sc = {str(c.get("id")): c.get("score") for c in comp.get("competitors") or []}
            out[ev["id"]] = {"state": st.get("state"), "completed": st.get("completed"), "detail": st.get("shortDetail") or st.get("detail"), "scores": sc}
    return out


def main():
    season = season_now()
    ev = json.load(open(os.path.join(ROOT, "data", "history", f"cfb_{season}.json")))
    lines = {}                      # game id -> {team id: closing spread from that team's side, "total": ...}
    for f in glob.glob(os.path.join(ROOT, "docs", "data", "teams", "*.json")):
        T = json.load(open(f)); tid = os.path.basename(f)[:-5]
        for s in T["seasons"][:1]:
            for g in s["games"]:
                L = g.get("lines") or {}
                d = lines.setdefault(g["id"], {})
                if (L.get("spread") or {}).get("close") is not None: d[tid] = L["spread"]["close"]
                if (L.get("total") or {}).get("close") is not None: d["total"] = L["total"]["close"]
    proj = {}; proj_updated = None
    p = os.path.join(ROOT, "docs", "data", "projections.json")
    if os.path.exists(p):
        P = json.load(open(p))
        proj = {g["id"]: g for g in P.get("games", [])}
        proj_updated = P.get("updated")
    # the model's number for each game, kept as of its last projection before kickoff
    mpath = os.path.join(ROOT, "data", "ratings", f"model_lines_{season}.json")
    mlines = json.load(open(mpath)) if os.path.exists(mpath) else {}
    for gid, pg in proj.items():
        m = pg.get("model") or {}
        if proj_updated and pg["date"].replace("Z", "+00:00") <= proj_updated.replace("Z", "+00:00"):
            continue                                  # projection made after kickoff: keep the pre-kickoff numbers
        if m.get("home_spread") is not None:
            mlines[gid] = {"home_spread": m["home_spread"], "total": m.get("total"), "at": proj_updated,
                           "market": pg.get("market")}
    json.dump(mlines, open(mpath, "w"), indent=0)
    live = live_overlay()
    games = []
    for e in ev:
        if not e.get("date") or len(e["comps"]) != 2: continue
        a, h = (e["comps"] if e["comps"][0]["ha"] == "away" else e["comps"][::-1])
        lv = live.get(e["id"], {})
        side = lambda c: {"id": c["id"], "short": c.get("short"), "rank": c.get("rank"),
                          "score": lv.get("scores", {}).get(c["id"], c.get("score")), "winner": c.get("winner")}
        g = {"id": e["id"], "date": e["date"], "wk": "Bowls" if e.get("stype") == 3 else f'Week {e.get("week")}', "neutral": e.get("neutral"), "note": e.get("note"), "tv": e.get("tv"),
             "state": lv.get("state") or ("post" if e.get("completed") else e.get("state")), "completed": lv.get("completed", e.get("completed")),
             "detail": lv.get("detail") or e.get("detail"), "away": side(a), "home": side(h)}
        d = lines.get(e["id"]) or {}
        hs = d.get(h["id"], -d[a["id"]] if a["id"] in d else None)
        ln = {"home_spread": hs, "total": d.get("total")}
        if g["state"] == "pre" and e["id"] in proj and proj[e["id"]].get("market"):
            ln = proj[e["id"]]["market"]
        if ln.get("home_spread") is None and ln.get("total") is None and (mlines.get(e["id"]) or {}).get("market"):
            ln = mlines[e["id"]]["market"]          # until the closing line arrives, show the last market line before kickoff
        if e["id"] in mlines:
            mm = mlines[e["id"]]
            g["model"] = {"home_spread": round(mm["home_spread"], 1), "total": None if mm.get("total") is None else round(mm["total"], 1)}
        if ln.get("home_spread") is not None or ln.get("total") is not None:
            g["line"] = {"home_spread": ln.get("home_spread"), "total": ln.get("total")}
        games.append(g)
    games.sort(key=lambda g: g["date"])
    up = NOW.isoformat(timespec="minutes")
    json.dump({"updated": up, "season": season, "games": games},
              open(os.path.join(ROOT, "docs", "data", "schedule_season.json"), "w"), separators=(",", ":"))
    lo, hi = (NOW - dt.timedelta(days=3)).isoformat(), (NOW + dt.timedelta(days=3)).isoformat()      # homepage: a few days around today
    near = [g for g in games if lo <= g["date"].replace("Z", "+00:00") <= hi]
    json.dump({"updated": up, "season": season, "games": near},
              open(os.path.join(ROOT, "docs", "data", "schedule.json"), "w"), separators=(",", ":"))
    print(len(games), "games in the schedule feed;", sum("line" in g for g in games), "with lines")


if __name__ == "__main__":
    main()
