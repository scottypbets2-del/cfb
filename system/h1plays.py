"""1st Half System Plays for college football (1 unit each).

Rule (the user's, Dec 21 2026):
  Spread: one team is 2+ games over .500 against the 1st-half spread this season and its opponent is 2+ games under
          -> bet the first team's 1st half.
  Total:  both teams are 2+ games to the 1st-half over this season (or both 2+ to the under) -> bet it.
If the Full Game System has the same play (same game, same side or same over/under), the 1st half play is dropped:
no alert, and it is not shown.
When: once, 5 hours before kickoff (records are known in advance; books post 1st-half lines on game day, so the alert
shows the current 1st-half line when there is one). Graded against the 1st-half closing line saved at kickoff
(BetOnline > BetUS > Pinnacle, same book for spread and total) and the 1st-half score.
Writes docs/data/h1plays.json (read by scottypbets.com/cfb/firsthalf/) and alerts by ntfy (NTFY_TOPIC_1H, else the
Full Game topic).
"""
import json, os, glob, datetime as dt, urllib.request
ROOT = os.path.join(os.path.dirname(__file__), "..")
GAP, WINDOW_MIN, UNITS = 2, 300, 1
NOW = dt.datetime.now(dt.timezone.utc)
ORDER = ("betonlineag", "betus", "pinnacle")
SPORTNAME = os.environ.get("SPORT", "cfb")
CBB = SPORTNAME == "cbb"                               # SPORT=cbb: the same rule for college basketball, but 3+ games (from Jan 2 2027)
NBA = SPORTNAME == "nba"                               # SPORT=nba: 3+ games over/under .500 (not 2), 60 minutes before tip
BB = CBB or NBA
if NBA:
    GAP, WINDOW_MIN = 3, 60
if CBB:
    GAP = 3                                            # Jan 2 2027 (the user's call): 3+ games over/under .500, same as the NBA; still 5 hours before tip
D = os.path.join(ROOT, "docs", "data", SPORTNAME) if BB else os.path.join(ROOT, "docs", "data")
OUT = os.path.join(D, "h1plays.json")
TEAMS = os.path.join(D, "teams")
NH1 = 1 if CBB else 2                                     # periods in a 1st half (college halves; NBA and football quarters)
TOPICS = (("NTFY_TOPIC_NBA1H", "NTFY_TOPIC_NBAFG") if NBA else ("NTFY_TOPIC_CBB1H", "NTFY_TOPIC_CBBFG") if CBB
          else ("NTFY_TOPIC_1H", "NTFY_TOPIC_FG", "NTFY_TOPIC"))
TAG = "basketball" if BB else "football"


def notify(p):
    topic = next((os.environ[t].strip() for t in TOPICS if os.environ.get(t, "").strip()), "")
    if not topic: return
    body = (f"{p['pick']} ({p['units']:g}u)\n{p['game']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": f"1st Half System - {p['units']:g} UNIT - {p['pick']}", "Priority": "high", "Tags": TAG})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def h1_records():
    """Each team's 1st-half ATS and 1st-half over/under record this season."""
    ats, ou = {}, {}
    for f in glob.glob(os.path.join(TEAMS, "*.json")):
        tid = os.path.basename(f)[:-5]; T = json.load(open(f))
        w = l = o = u = 0
        for g in (T["seasons"][0]["games"] if T.get("seasons") else []):
            ls = g.get("linescore") or {}
            if g.get("state") != "post" or len(ls.get("us", [])) < 2 * NH1 or len(ls.get("them", [])) < 2 * NH1: continue
            h = (g.get("lines") or {}).get("h1") or {}
            us, them = sum(ls["us"][:NH1]), sum(ls["them"][:NH1])
            if h.get("spread") is not None:
                m = us - them + h["spread"]; w += m > 0; l += m < 0
            if h.get("total") is not None:
                d = us + them - h["total"]; o += d > 0; u += d < 0
        ats[tid] = (w, l); ou[tid] = (o, u)
    return ats, ou


def current_h1_line(gid, away_name, home_name):
    """Latest saved pre-kickoff 1st-half line for this game (from the 2-minute loop's snapshots), if any."""
    for f in sorted(glob.glob(os.path.join(ROOT, "probe", "live_h1", "20*.json")))[-2:]:
        for g in json.load(open(f)).values():
            if g.get("sport") != "americanfootball_ncaaf" or not g["snaps"]: continue
            if not (away_name.split()[0] in g["away"] and home_name.split()[0] in g["home"]): continue
            for bk in ORDER:
                r = g["snaps"][-1]["books"].get(bk) or {}
                sp = (r.get("spread") or {}).get(g["away"], [None])[0]
                tot = (r.get("total") or {}).get("Over", [None])[0]
                if sp is not None or tot is not None:
                    return sp, tot
    return None, None


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {"plays": []}
    seen = {(p["id"], p["market"]) for p in store["plays"]}
    ats, ou = h1_records()
    # Full Game plays decide first (same 5-hour mark); wait until the projections are fresh so they have had their turn
    P = json.load(open(os.path.join(D, "schedule.json") if BB else os.path.join(ROOT, "docs", "data", "projections.json")))
    fresh = (NOW - dt.datetime.fromisoformat(P["updated"].replace("Z", "+00:00"))).total_seconds() < 75 * 60
    fgf = os.path.join(D, "fgplays.json")
    fg = {(p["id"], p["market"], p["side"]) for p in (json.load(open(fgf))["plays"] if os.path.exists(fgf) else [])}
    sched = {g["id"]: g for g in json.load(open(os.path.join(D, "schedule.json") if BB else os.path.join(ROOT, "docs", "data", "schedule_season.json"))).get("games", [])}
    new = []
    for g in sched.values():
        if g.get("state") != "pre": continue
        mins = (dt.datetime.fromisoformat(g["date"].replace("Z", "+00:00")) - NOW).total_seconds() / 60
        if not (0 < mins <= WINDOW_MIN) or not fresh: continue
        A, H = g["away"], g["home"]
        a, h = A["short"], H["short"]
        base = {"id": g["id"], "date": g["date"], "game": f"{a} vs {h}" if g.get("neutral") else f"{a} @ {h}",
                "away_id": A["id"], "home_id": H["id"], "posted": NOW.isoformat(timespec="minutes"), "status": "pending", "units": UNITS,
                "system": "1st Half System"}
        ra, rh = ats.get(A["id"], (0, 0)), ats.get(H["id"], (0, 0))
        side = "home" if (rh[0] - rh[1] >= GAP and ra[0] - ra[1] <= -GAP) else "away" if (ra[0] - ra[1] >= GAP and rh[0] - rh[1] <= -GAP) else None
        if side and (g["id"], "spread") not in seen:
            team = h if side == "home" else a
            new.append(dict(base, market="spread", side=side, team_id=(H if side == "home" else A)["id"], pick=f"{team} 1H",
                            why=[f"1st-half ATS this season: {a} {ra[0]}-{ra[1]}, {h} {rh[0]}-{rh[1]}",
                                 "Bet the 1st-half spread; graded at the 1st-half closing line"]))
        oa, oh = ou.get(A["id"], (0, 0)), ou.get(H["id"], (0, 0))
        tside = "over" if (oa[0] - oa[1] >= GAP and oh[0] - oh[1] >= GAP) else "under" if (oa[1] - oa[0] >= GAP and oh[1] - oh[0] >= GAP) else None
        if tside and (g["id"], "total") not in seen:
            new.append(dict(base, market="total", side=tside, pick=f"1H {tside.title()}",
                            why=[f"1st-half O/U this season: {a} {oa[0]}-{oa[1]}, {h} {oh[0]}-{oh[1]}",
                                 "Bet the 1st-half total; graded at the 1st-half closing line"]))
    # a 1st half play that matches a Full Game play (same game, same side / same over-under) is dropped entirely:
    # no alert, not saved, not shown on the page
    new = [p for p in new if (p["id"], p["market"], p["side"]) not in fg]
    store["plays"] = [p for p in store["plays"] if not (p["status"] == "pending" and (p["id"], p["market"], p["side"]) in fg)]
    for p in new:
        print("1H PLAY", p["pick"], p["game"]); notify(p)
    store["plays"] += new
    # grade: 1st-half closing line (saved at kickoff / halftime) and the 1st-half score
    closers = {}
    f = os.path.join(ROOT, "data", "lines", f"h1_live_{SPORTNAME}.json" if BB else "h1_live_cfb.json")
    if os.path.exists(f): closers = json.load(open(f))
    for p in store["plays"]:
        if p["status"] != "pending": continue
        tf = os.path.join(TEAMS, f"{p['away_id']}.json")
        if not os.path.exists(tf): continue
        T = json.load(open(tf))
        row = next((x for s in T["seasons"][:1] for x in s["games"] if x["id"] == p["id"]), None)
        if not row: continue
        ls = row.get("linescore") or {}
        if len(ls.get("us", [])) < NH1 or len(ls.get("them", [])) < NH1 or row.get("state") == "pre": continue
        if row.get("state") == "in" and len(ls["us"]) < NH1 + 1: continue  # 1st half not over yet
        au, hu = sum(ls["us"][:NH1]), sum(ls["them"][:NH1])               # away team's file: us = away
        c = closers.get(p["id"]) or {}
        h1 = (row.get("lines") or {}).get("h1") or {}
        if p["market"] == "spread":
            sp_away = (c.get("teams") or {}).get(p["away_id"], {}).get("h1_spread", h1.get("spread"))
            if sp_away is None: continue
            line = sp_away if p["side"] == "away" else -sp_away
            r = ((au - hu) if p["side"] == "away" else (hu - au)) + line
        else:
            line = c.get("h1_total", h1.get("total"))
            if line is None: continue
            r = (au + hu - line) * (1 if p["side"] == "over" else -1)
        p["line"] = line
        p["pick"] = (f"{p['pick'].split(' 1H')[0]} 1H {('+' if line > 0 else '') + format(line, 'g') if line else 'PK'}" if p["market"] == "spread"
                     else f"1H {p['side'].title()} {line:g}")
        p["status"] = "P" if r == 0 else ("W" if r > 0 else "L")
        p["result"] = 0 if r == 0 else (p["units"] if r > 0 else -1.1 * p["units"])
        p["final"] = f"Half {au}-{hu}"
    store["updated"] = NOW.isoformat(timespec="minutes")
    store["rules"] = {"record_gap": GAP, "window_min": WINDOW_MIN, "units": UNITS}
    json.dump(store, open(OUT, "w"), indent=1)
    print(f"{len(new)} new 1st half plays; {sum(p['status'] == 'pending' for p in store['plays'])} pending")


if __name__ == "__main__":
    main()
