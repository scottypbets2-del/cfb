"""Full Game System Plays for college football.

Rules (the user's, Dec 21 2026), each for the spread and the total separately:
  Prediction Model System 1 (1 unit):   model differs from the market by 5.0-9.9 points -> bet the side the model likes.
  Prediction Model System 2 (1.5 units): model differs from the market by 10.0+ points.
  System Plays 1 (1 unit): spread - one team is 2+ games over .500 ATS this season and the other 2+ games under -> bet the
                           first team. Total - both teams 2+ games to the over (or both to the under) this season -> bet it.
  Master Play (2 units):   System Plays 1 and a model difference of 5+ on the same side.
  If System Plays 1 and the model point to opposite sides, there is no play.
When: once, when the game is 5 hours from kickoff, using the latest projections (market refreshed ~every 30 minutes,
BetOnline > BetUS > Pinnacle, same book for spread and total). Plays are graded against the line they were posted at.
Writes docs/data/fgplays.json (read by scottypbets.com/cfb/fullgame/) and alerts by ntfy (NTFY_TOPIC).
"""
import json, os, glob, datetime as dt, urllib.request
ROOT = os.path.join(os.path.dirname(__file__), "..")
PM1, PM2, GAP, WINDOW_MIN = 5.0, 10.0, 2, 300          # alert 5 hours before kickoff
NOW = dt.datetime.now(dt.timezone.utc)
SPORTNAME = os.environ.get("SPORT", "cfb")
CBB = SPORTNAME == "cbb"                               # SPORT=cbb: the same rules for college basketball
NBA = SPORTNAME == "nba"                               # SPORT=nba: the same rules, posted 60 min before tip, checked again at 15
CHECK_MIN = 15
if NBA:
    WINDOW_MIN = 60
    OUT = os.path.join(ROOT, "docs", "data", "nba", "fgplays.json")
    TEAMS = os.path.join(ROOT, "docs", "data", "nba", "teams")
    TOPICS, TAG = ("NTFY_TOPIC_NBAFG",), "basketball"
elif CBB:
    OUT = os.path.join(ROOT, "docs", "data", "cbb", "fgplays.json")
    TEAMS = os.path.join(ROOT, "docs", "data", "cbb", "teams")
    TOPICS, TAG = ("NTFY_TOPIC_CBBFG",), "basketball"
else:
    OUT = os.path.join(ROOT, "docs", "data", "fgplays.json")
    TEAMS = os.path.join(ROOT, "docs", "data", "teams")
    TOPICS, TAG = ("NTFY_TOPIC_FG", "NTFY_TOPIC"), "football"


def cbb_projections():
    """Basketball: model and market come from the homepage feed (docs/data/cbb|nba/schedule.json)."""
    S = json.load(open(os.path.join(ROOT, "docs", "data", SPORTNAME, "schedule.json")))
    games = []
    for g in S.get("games", []):
        m, k = g.get("model"), g.get("line") or {}
        if g.get("state") != "pre" or not m or k.get("home_spread") is None:
            continue
        games.append({"id": g["id"], "date": g["date"], "neutral": g["neutral"], "away": g["away"], "home": g["home"],
                      "model": m, "market": k, "edge_spread": k["home_spread"] - m["home_spread"],
                      "edge_total": (m["total"] - k["total"]) if k.get("total") is not None else None})
    return {"updated": S["updated"], "games": games}


def notify(p, title=None):
    # its own ntfy topic when NTFY_TOPIC_FG is set (secret NTFY_TOPIC_FGCFB); otherwise the 2nd Half System's topic
    topic = next((os.environ[t].strip() for t in TOPICS if os.environ.get(t, "").strip()), "")
    if not topic: return
    body = (f"{p['pick']} ({p['units']:g}u)\n{p['game']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": title or f"{p['system']} - {p['units']:g} UNIT{'S' if p['units'] != 1 else ''} - {p['pick']}",
                                          "Priority": "high", "Tags": TAG})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def fmt(x):
    return ("+" if x > 0 else "") + (f"{x:g}" if x != 0 else "PK")


def season_records():
    """Each team's full-game ATS and over/under record this season, from finished games with closing lines."""
    ats = {}; ou = {}
    for f in glob.glob(os.path.join(TEAMS, "*.json")):
        tid = os.path.basename(f)[:-5]; T = json.load(open(f))
        w = l = o = u = 0
        for g in (T["seasons"][0]["games"] if T.get("seasons") else []):
            if g.get("state") != "post" or not g.get("score") or g["score"][0] is None: continue
            L = g.get("lines") or {}
            sp = (L.get("spread") or {}).get("close"); tot = (L.get("total") or {}).get("close")
            us, them = g["score"]
            if sp is not None:
                m = us - them + sp
                w += m > 0; l += m < 0
            if tot is not None:
                d = us + them - tot
                o += d > 0; u += d < 0
        ats[tid] = (w, l); ou[tid] = (o, u)
    return ats, ou


def decide(edge, sp1_side, model_side):
    """-> (units, system name, side) or None"""
    pm = 1.5 if abs(edge) >= PM2 else 1.0 if abs(edge) >= PM1 else 0
    if sp1_side and pm and sp1_side != model_side:
        return None                                   # the systems disagree: no play
    if sp1_side and pm:
        return 2.0, "Master Play", sp1_side
    if pm:
        return pm, "Prediction Model System 2" if pm == 1.5 else "Prediction Model System 1", model_side
    if sp1_side:
        return 1.0, "System Plays 1", sp1_side
    return None


def decide_all(g, market, sp1, k):
    """NBA game-time decisions: the play must qualify, on the same side, with each questionable player in and out.
    Units = the smallest across the versions."""
    m = g["model"]
    edges = [k["home_spread"] - m["home_spread"]] if market == "spread" else [m["total"] - k["total"]]
    for alt in m.get("alt") or []:
        edges.append(k["home_spread"] - alt["home_spread"] if market == "spread" else alt["total"] - k["total"])
    res = []
    for e in edges:
        side = ("home" if e > 0 else "away") if market == "spread" else ("over" if e > 0 else "under")
        res.append(decide(e, sp1, side))
    if any(r is None for r in res) or len({r[2] for r in res}) != 1:
        return None
    u = min(r[0] for r in res)
    return next(r for r in res if r[0] == u)


def stars_out(g):
    """NBA: top-20 on/off players ruled out for either team tonight (tracked to judge star-absence plays)."""
    try:
        R = {t["id"]: t for t in json.load(open(os.path.join(ROOT, "docs", "data", "nba", "ratings.json")))["teams"]}
    except Exception:
        return []
    return (R.get(g["away"]["id"]) or {}).get("stars_out", []) + (R.get(g["home"]["id"]) or {}).get("stars_out", [])


def recheck(g, market):
    """NBA: inside the last 15 minutes, a posted play is evaluated again (the result decides confirm / pull)."""
    return NBA and 0 < g.get("_mins", 999) <= CHECK_MIN


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {"plays": []}
    seen = {(p["id"], p["market"]) for p in store["plays"]}
    P = cbb_projections() if (CBB or NBA) else json.load(open(os.path.join(ROOT, "docs", "data", "projections.json")))
    fresh = (NOW - dt.datetime.fromisoformat(P["updated"].replace("Z", "+00:00"))).total_seconds() < 75 * 60
    ats, ou = season_records()
    new = []
    for g in P.get("games", []):
        start = dt.datetime.fromisoformat(g["date"].replace("Z", "+00:00"))
        mins = (start - NOW).total_seconds() / 60
        if not (0 < mins <= WINDOW_MIN) or not fresh or not g.get("market"): continue
        g["_mins"] = mins
        m, k = g["model"], g["market"]
        a, h = g["away"]["short"], g["home"]["short"]
        base = {**({"stars_out": stars_out(g)} if NBA else {}), "id": g["id"], "date": g["date"], "game": f"{a} @ {h}" if not g["neutral"] else f"{a} vs {h}",
                "away_id": g["away"]["id"], "home_id": g["home"]["id"], "posted": NOW.isoformat(timespec="minutes"),
                "status": "pending", "units": 1, "model_spread_home": round(m["home_spread"], 1), "model_total": m.get("total")}
        es = g.get("edge_spread")
        ha, hh = ats.get(g["away"]["id"], (0, 0)), ats.get(g["home"]["id"], (0, 0))
        if es is not None and ((g["id"], "spread") not in seen or recheck(g, "spread")):
            sp1 = "home" if (hh[0] - hh[1] >= GAP and ha[0] - ha[1] <= -GAP) else "away" if (ha[0] - ha[1] >= GAP and hh[0] - hh[1] <= -GAP) else None
            d = decide_all(g, "spread", sp1, k) if NBA else decide(es, sp1, "home" if es > 0 else "away")
            if d:
                units, sysname, side = d
                home = side == "home"
                line = k["home_spread"] if home else -k["home_spread"]
                team = h if home else a
                mfav = h if m["home_spread"] < 0 else a
                why = [f"Model: {mfav} -{abs(m['home_spread']):.1f} · Market: " + (f"{h if k['home_spread'] < 0 else a} -{abs(k['home_spread']):g}" if k['home_spread'] else "PK") +
                       f" · Difference {abs(es):.1f}"]
                if sp1: why.append(f"ATS this season: {a} {ha[0]}-{ha[1]}, {h} {hh[0]}-{hh[1]}")
                if m.get("gtd"): why.append("Game-time decision: " + ", ".join(m["gtd"]) + " (play holds with or without)")
                new.append(dict(base, market="spread", side=side, team_id=g["home" if home else "away"]["id"], line=line,
                                pick=f"{team} {fmt(line)}", units=units, system=sysname, why=why))
        et = g.get("edge_total")
        oa, oh = ou.get(g["away"]["id"], (0, 0)), ou.get(g["home"]["id"], (0, 0))
        if et is not None and ((g["id"], "total") not in seen or recheck(g, "total")):
            sp1 = "over" if (oa[0] - oa[1] >= GAP and oh[0] - oh[1] >= GAP) else "under" if (oa[1] - oa[0] >= GAP and oh[1] - oh[0] >= GAP) else None
            d = decide_all(g, "total", sp1, k) if NBA else decide(et, sp1, "over" if et > 0 else "under")
            if d:
                units, sysname, side = d
                why = [f"Model total {m['total']:.1f} · Market {k['total']:g} · Difference {abs(et):.1f}"]
                if sp1: why.append(f"O/U this season: {a} {oa[0]}-{oa[1]}, {h} {oh[0]}-{oh[1]}")
                if m.get("gtd"): why.append("Game-time decision: " + ", ".join(m["gtd"]) + " (play holds with or without)")
                new.append(dict(base, market="total", side=side, line=k["total"], pick=f"{side.title()} {k['total']:g}",
                                units=units, system=sysname, why=why))
    # NBA: plays already posted get one more look 15 minutes before tip (late injury news)
    if NBA:
        ingame = {(p["id"], p["market"]): p for p in new}
        checked = {g["id"] for g in P.get("games", []) if 0 < g.get("_mins", 999) <= CHECK_MIN}
        for p in store["plays"]:
            if p["status"] != "pending" or p.get("check") or p["id"] not in checked: continue
            q = ingame.get((p["id"], p["market"]))
            if q and q["side"] == p["side"] and q["units"] >= 1:
                p["check"] = "confirmed"; p["check_note"] = q["why"][0]
                notify(p, f"CONFIRMED - {p['pick']} ({p['units']:g}u)")
            else:
                p["check"] = "pulled"; p["status"] = "pulled"; p["result"] = 0
                p["check_note"] = (q["why"][0] if q else "No longer fits the system at 15 minutes before tip")
                notify(dict(p, why=[p["check_note"]]), f"PULLED - {p['pick']}")
            print("CHECK", p["check"], p["pick"], p["game"])
        new = [p for p in new if (p["id"], p["market"]) not in seen]
    for p in new:
        print("FULL GAME PLAY", p["pick"], p["game"]); notify(p)
    store["plays"] += new
    # grade with final scores against the line each play was posted at
    sp = os.path.join(ROOT, "docs", "data", SPORTNAME, "schedule.json") if (CBB or NBA) else os.path.join(ROOT, "docs", "data", "schedule_season.json")
    sched = {g["id"]: g for g in json.load(open(sp)).get("games", [])}
    for p in store["plays"]:
        if p["status"] != "pending": continue
        g = sched.get(p["id"])
        if not g or g.get("state") != "post" or not g.get("completed"): continue
        sa, sh = g["away"]["score"], g["home"]["score"]
        try: sa, sh = float(sa), float(sh)
        except (TypeError, ValueError): continue
        if p["market"] == "spread":
            marg = (sh - sa) if p["side"] == "home" else (sa - sh)
            r = marg + p["line"]
        else:
            r = (sa + sh - p["line"]) * (1 if p["side"] == "over" else -1)
        p["status"] = "P" if r == 0 else ("W" if r > 0 else "L")
        p["result"] = 0 if r == 0 else (p["units"] if r > 0 else -1.1 * p["units"])
        p["final"] = f"{int(sa)}-{int(sh)}"
    store["updated"] = NOW.isoformat(timespec="minutes")
    store["rules"] = {"pm1": PM1, "pm2": PM2, "record_gap": GAP, "window_min": WINDOW_MIN, **({"check_min": CHECK_MIN} if NBA else {})}
    json.dump(store, open(OUT, "w"), indent=1)
    print(f"{len(new)} new full game plays; {sum(p['status'] == 'pending' for p in store['plays'])} pending")


if __name__ == "__main__":
    main()
