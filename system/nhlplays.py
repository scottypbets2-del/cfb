"""NHL System Plays (Dec 28 2026).

  Rest Edge (1 unit, moneyline): one team is on the 2nd night of a back-to-back and the other did not play yesterday
      -> bet the rested team's moneyline.
      Backtest 2022-23 to Dec 2026 at closing prices: 707-490, +46.9u (+3.9% per bet).
  Backup Goalies Over (1 unit, total): both teams start a goalie who is not their most frequent starter over their
      last 10 games, and neither team is on a back-to-back -> bet the over.
      Backtest: 347-274, +45.6u (+7.3%) at -110.
When: posted 60 minutes before puck drop with the current market price/line; Backup Goalies Over needs ESPN's probable
starters for both teams, so if they are not out yet it is tried again each cycle until puck drop. At 15 minutes the
goalies are checked again: CONFIRMED if both backups still start, PULLED if not.
Graded on the final score (overtime and shootout included) at the posted price; totals at -110.
Writes docs/data/nhl/plays.json (read by scottypbets.com/nhl/system/) and alerts by ntfy (NTFY_TOPIC_NHL)."""
import os, sys, json, glob, collections, datetime as dt, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
WINDOW_MIN, CHECK_MIN = 60, 15
NOW = dt.datetime.fromisoformat(os.environ["FAKE_NOW"]) if os.environ.get("FAKE_NOW") else dt.datetime.now(dt.timezone.utc)
OUT = os.path.join(ROOT, "docs", "data", "nhl", "plays.json")
SYS_REST, SYS_BACKUP = "Rest Edge", "Backup Goalies Over"


def et_day(t):
    return (t - dt.timedelta(hours=5)).date()


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def espn_year():
    d = NOW - dt.timedelta(hours=5)
    return d.year + 1 if d.month >= 8 else d.year


def notify(p, title=None):
    topic = os.environ.get("NTFY_TOPIC_NHL", "").strip()
    if not topic: return
    body = (f"{p['pick']} ({p['units']:g}u)\n{p['game']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": title or f"{p['system']} - {p['units']:g} UNIT - {p['pick']}",
                                          "Priority": "high", "Tags": "ice_hockey"})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def ml(v):
    return ("+" if v > 0 else "") + str(v)


def team_history(y):
    """team -> sorted list of (et_day, game_id) for every game this season and last (scheduled ones included)."""
    H = collections.defaultdict(list)
    for yy in (y - 1, y):
        p = os.path.join(ROOT, "data", "history", f"nhl_{yy}.json")
        if not os.path.exists(p): continue
        for e in json.load(open(p))["games"]:
            if not e.get("date") or e.get("stype") not in (2, 3) or len(e["comps"]) != 2: continue
            for c in e["comps"]:
                H[c["id"]].append((et_day(ts(e["date"])), e["id"], bool(e.get("completed"))))
    for t in H: H[t].sort()
    return H


def usual_starters(y, H):
    """team -> its most frequent starter (most minutes) over its last 10 finished games with a box score."""
    box = {}
    for yy in (y - 1, y):
        p = os.path.join(ROOT, "data", "history", f"nhl_box_{yy}.json")
        if os.path.exists(p): box.update(json.load(open(p)))
    U = {}
    for t, L in H.items():
        st = []
        for d, gid, done in L:
            g = ((box.get(gid) or {}).get(t) or {}).get("g") or []
            if done and g and d < et_day(NOW):
                st.append(max(g, key=lambda x: x[3])[0])
        last = st[-10:]
        if len(last) >= 5:
            U[t] = collections.Counter(last).most_common(1)[0][0]
    return U


def played_yesterday(H, t, day):
    return any(d == day - dt.timedelta(days=1) for d, _, _ in H.get(t, []))


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {"plays": []}
    if os.environ.get("NTFY_TEST") == "1":
        notify({"system": "NHL System", "units": 1, "pick": "Test alert", "game": "NHL System Plays",
                "why": ["If you can read this, NHL alerts work."]}); print("nhl test sent"); return
    y = espn_year()
    S = json.load(open(os.path.join(ROOT, "docs", "data", "nhl", "schedule.json")))
    H = team_history(y)
    U = usual_starters(y, H)
    names = json.load(open(os.path.join(ROOT, "data", "history", "nhl_players.json"))) if os.path.exists(os.path.join(ROOT, "data", "history", "nhl_players.json")) else {}
    import nhl_model
    seen = {(p["id"], p["system"]) for p in store["plays"]}
    new, gcache = [], {}

    def goalies(gid):
        if gid not in gcache: gcache[gid] = nhl_model.espn_goalies(gid)
        return gcache[gid]

    for g in S.get("games", []):
        if g.get("state") != "pre": continue
        t0 = ts(g["date"]); mins = (t0 - NOW).total_seconds() / 60
        if not (0 < mins <= WINDOW_MIN): continue
        a, h = g["away"], g["home"]; L = g.get("line") or {}
        day = et_day(t0)
        game = f"{a['short']} @ {h['short']}"
        base = {"id": g["id"], "date": g["date"], "game": game, "away": a["short"], "home": h["short"], "away_id": a["id"],
                "home_id": h["id"], "posted": NOW.isoformat(timespec="minutes"), "status": "pending", "units": 1}
        ba, bh = played_yesterday(H, a["id"], day), played_yesterday(H, h["id"], day)
        # ---- Rest Edge ----
        if (g["id"], SYS_REST) not in seen and ba != bh and L.get("ml_home") is not None and L.get("ml_away") is not None:
            side = "home" if ba else "away"
            team, tired = (h, a) if side == "home" else (a, h)
            price = L["ml_home"] if side == "home" else L["ml_away"]
            new.append(dict(base, system=SYS_REST, market="moneyline", side=side, team_id=team["id"], price=price,
                            pick=f"{team['short']} ML {ml(price)}", check="n/a",
                            why=[f"{tired['short']} on the 2nd night of a back-to-back; {team['short']} did not play yesterday"]))
        # ---- Backup Goalies Over ----
        if (g["id"], SYS_BACKUP) not in seen and not ba and not bh and L.get("total") is not None:
            G = goalies(g["id"])
            gh, ga = G.get(h["id"]), G.get(a["id"])
            uh, ua = U.get(h["id"]), U.get(a["id"])
            if gh and ga and uh and ua and gh != uh and ga != ua:
                nm = lambda x: names.get(x) or x
                new.append(dict(base, system=SYS_BACKUP, market="total", side="over", line=L["total"],
                                pick=f"Over {L['total']:g}", check="confirmed" if mins <= CHECK_MIN else None,
                                goalies={"away": nm(ga), "home": nm(gh)},
                                why=[f"{a['short']}: {nm(ga)} starts (usual starter {nm(ua)})",
                                     f"{h['short']}: {nm(gh)} starts (usual starter {nm(uh)})",
                                     "Neither team played yesterday"]))
    # ---- 15-minute goalie check ----
    sched = {g["id"]: g for g in S.get("games", [])}
    for p in store["plays"]:
        if p["system"] != SYS_BACKUP or p["status"] != "pending" or p.get("check"): continue
        g = sched.get(p["id"])
        if not g: continue
        mins = (ts(g["date"]) - NOW).total_seconds() / 60
        if mins > CHECK_MIN: continue
        G = goalies(p["id"])
        gh, ga = G.get(p["home_id"]), G.get(p["away_id"])
        uh, ua = U.get(p["home_id"]), U.get(p["away_id"])
        if gh and ga and gh != uh and ga != ua:
            p["check"] = "confirmed"; notify(p, f"CONFIRMED - {p['pick']} ({p['units']:g}u)")
        else:
            p["check"] = "pulled"; p["status"] = "pulled"; p["result"] = 0
            p["check_note"] = "A usual starter is now in net" if (gh and ga) else "Starting goalies not confirmed"
            notify(dict(p, why=[p["check_note"]]), f"PULLED - {p['pick']}")
        print("CHECK", p["check"], p["pick"], p["game"])
    for p in new:
        print("NHL PLAY", p["system"], p["pick"], p["game"]); notify(p)
    store["plays"] += new
    # ---- grade ----
    for p in store["plays"]:
        if p["status"] != "pending": continue
        g = sched.get(p["id"])
        if not g or g.get("state") != "post" or not g.get("completed"): continue
        try: sa, sh = int(g["away"]["score"]), int(g["home"]["score"])
        except (TypeError, ValueError): continue
        if p["market"] == "moneyline":
            won = (sh > sa) if p["side"] == "home" else (sa > sh)
            pr = p["price"]
            p["status"] = "W" if won else "L"
            p["result"] = round(p["units"] * (pr / 100 if pr > 0 else 100 / -pr), 2) if won else -p["units"]
        else:
            d = sa + sh - p["line"]
            p["status"] = "P" if d == 0 else ("W" if d > 0 else "L")
            p["result"] = 0 if d == 0 else (p["units"] if d > 0 else -1.1 * p["units"])
        p["final"] = f"{sa}-{sh}"
    store["updated"] = NOW.isoformat(timespec="minutes")
    store["season"] = y
    store["rules"] = {"window_min": WINDOW_MIN, "check_min": CHECK_MIN}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(store, open(OUT, "w"), indent=1)
    print(f"{len(new)} new NHL plays; {sum(p['status'] == 'pending' for p in store['plays'])} pending")


if __name__ == "__main__":
    main()
