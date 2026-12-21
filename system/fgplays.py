"""Full Game System Plays for college football.

Rules (from the user's model settings, Nov 18 2026 workbook):
  Spread play (1 unit): model spread differs from the market spread by 3+ points -> bet the side the model likes.
  Total play  (1 unit): model total differs from the market total by 4+ points  -> bet over/under.
When: once, in the last 60 minutes before kickoff, using the latest projections (market refreshed ~every 30 minutes,
BetOnline > BetUS > Pinnacle, same book for spread and total). Plays are graded against the line they were posted at.
Writes docs/data/fgplays.json (read by scottypbets.com/cfb/fullgame/) and alerts by ntfy (NTFY_TOPIC).
"""
import json, os, glob, datetime as dt, urllib.request
ROOT = os.path.join(os.path.dirname(__file__), "..")
SPREAD_EDGE, TOTAL_EDGE, WINDOW_MIN = 3.0, 4.0, 60
OUT = os.path.join(ROOT, "docs", "data", "fgplays.json")
NOW = dt.datetime.now(dt.timezone.utc)


def notify(p):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic: return
    body = (f"{p['pick']} ({p['units']}u)\n{p['game']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": f"Full Game - {p['units']} UNIT{'S' if p['units'] > 1 else ''} - {p['pick']}",
                                          "Priority": "high", "Tags": "football"})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def fmt(x):
    return ("+" if x > 0 else "") + (f"{x:g}" if x != 0 else "PK")


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {"plays": []}
    seen = {(p["id"], p["market"]) for p in store["plays"]}
    P = json.load(open(os.path.join(ROOT, "docs", "data", "projections.json")))
    fresh = (NOW - dt.datetime.fromisoformat(P["updated"].replace("Z", "+00:00"))).total_seconds() < 75 * 60
    new = []
    for g in P.get("games", []):
        start = dt.datetime.fromisoformat(g["date"].replace("Z", "+00:00"))
        mins = (start - NOW).total_seconds() / 60
        if not (0 < mins <= WINDOW_MIN) or not fresh or not g.get("market"): continue
        m, k = g["model"], g["market"]
        a, h = g["away"]["short"], g["home"]["short"]
        base = {"id": g["id"], "date": g["date"], "game": f"{a} @ {h}" if not g["neutral"] else f"{a} vs {h}",
                "away_id": g["away"]["id"], "home_id": g["home"]["id"], "posted": NOW.isoformat(timespec="minutes"),
                "status": "pending", "units": 1, "model_spread_home": round(m["home_spread"], 1), "model_total": m.get("total")}
        es = g.get("edge_spread")
        if es is not None and abs(es) >= SPREAD_EDGE and (g["id"], "spread") not in seen:
            home = es > 0
            line = k["home_spread"] if home else -k["home_spread"]
            team = h if home else a
            mfav = h if m["home_spread"] < 0 else a
            new.append(dict(base, market="spread", side="home" if home else "away", team_id=g["home" if home else "away"]["id"],
                            line=line, pick=f"{team} {fmt(line)}",
                            why=[f"Model: {mfav} -{abs(m['home_spread']):.1f} · Market: " + (f"{h if k['home_spread'] < 0 else a} -{abs(k['home_spread']):g}" if k['home_spread'] else "PK"),
                                 f"Edge {abs(es):.1f} points toward {team}"]))
        et = g.get("edge_total")
        if et is not None and abs(et) >= TOTAL_EDGE and (g["id"], "total") not in seen:
            over = et > 0
            new.append(dict(base, market="total", side="over" if over else "under", line=k["total"],
                            pick=f"{'Over' if over else 'Under'} {k['total']:g}",
                            why=[f"Model total {m['total']:.1f} · Market {k['total']:g}", f"Edge {abs(et):.1f} points to the {'over' if over else 'under'}"]))
    for p in new:
        print("FULL GAME PLAY", p["pick"], p["game"]); notify(p)
    store["plays"] += new
    # grade with final scores against the line each play was posted at
    sched = {g["id"]: g for g in json.load(open(os.path.join(ROOT, "docs", "data", "schedule_season.json"))).get("games", [])}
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
    store["rules"] = {"spread_edge": SPREAD_EDGE, "total_edge": TOTAL_EDGE, "window_min": WINDOW_MIN}
    json.dump(store, open(OUT, "w"), indent=1)
    print(f"{len(new)} new full game plays; {sum(p['status'] == 'pending' for p in store['plays'])} pending")


if __name__ == "__main__":
    main()
