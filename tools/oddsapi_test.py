"""One-off test of The Odds API history for half lines.

Question: are BetOnline / BetUS 2nd-half lines in the history captured AT HALFTIME
(the real 2H line we want), or only the pre-game 2H line?

For a few past college football and basketball games it pulls:
  - the pre-game snapshot (kickoff - 5 min): full game + 1H + 2H markets
  - several snapshots during the game around halftime: 2H markets only
and writes what each book had at each moment to probe/oddsapi_test.json
plus a readable probe/oddsapi_test.md.

Budget: roughly 2,000-3,000 credits. Empty responses are free.
"""
import json, os, sys, time, datetime as dt, urllib.request, urllib.parse, urllib.error

KEY = os.environ.get("THEODDSAPI_KEY", "").strip()
BASE = "https://api.the-odds-api.com/v4"
BOOKS = ["betonlineag", "betus"]          # the two books we care about
OUT = "probe"

# (sport, date, how many games, halftime offsets in minutes after kickoff)
PLAN = [
    ("americanfootball_ncaaf", "2023-11-18", 3, [85, 95, 105, 115]),
    ("americanfootball_ncaaf", "2024-11-16", 3, [85, 95, 105, 115]),
    ("americanfootball_ncaaf", "2025-11-22", 3, [85, 95, 105, 115]),
    ("basketball_ncaab",       "2025-02-15", 3, [50, 58, 66, 74]),
]
PRE_MARKETS = "h2h,spreads,totals,spreads_h1,totals_h1,spreads_h2,totals_h2"
HALF_MARKETS = "spreads_h2,totals_h2"

log = []
remaining = None


def get(path, **params):
    global remaining
    params["apiKey"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                remaining = r.headers.get("x-requests-remaining", remaining)
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf8", "replace")[:300]
            if e.code == 429:
                time.sleep(5 * (attempt + 1)); continue
            if e.code in (404, 422):
                return {"error": e.code, "body": body}
            raise SystemExit(f"HTTP {e.code} on {path}: {body}")
    return {"error": "retries"}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def books_view(event):
    """{book: {market: [[name, point, price], ...], 'last_update': ...}} for our books only."""
    out = {}
    for b in (event or {}).get("bookmakers", []):
        if b["key"] not in BOOKS:
            continue
        mk = {}
        for m in b.get("markets", []):
            mk[m["key"]] = {
                "last_update": m.get("last_update"),
                "outcomes": [[o.get("name"), o.get("point"), o.get("price")] for o in m.get("outcomes", [])],
            }
        out[b["key"]] = mk
    return out


def main():
    if not KEY:
        sys.exit("THEODDSAPI_KEY secret is missing")
    os.makedirs(OUT, exist_ok=True)
    results = []
    for sport, day, n, offsets in PLAN:
        start = dt.datetime.fromisoformat(day + "T15:00:00+00:00")   # 10 AM ET
        ev = get(f"/historical/sports/{sport}/events", date=iso(start),
                 commenceTimeFrom=iso(start), commenceTimeTo=iso(start + dt.timedelta(hours=14)))
        events = ev.get("data", []) if isinstance(ev, dict) else []
        print(f"{sport} {day}: {len(events)} events listed")
        picked = 0
        for e in events:
            if picked >= n:
                break
            ko = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
            g = {"sport": sport, "date": day, "game": f'{e["away_team"]} at {e["home_team"]}',
                 "kickoff": e["commence_time"], "snapshots": []}
            pre = get(f"/historical/sports/{sport}/events/{e['id']}/odds",
                      date=iso(ko - dt.timedelta(minutes=5)), regions="us",
                      markets=PRE_MARKETS, oddsFormat="american")
            pv = books_view(pre.get("data") if isinstance(pre, dict) else None)
            if not pv:
                continue      # neither of our books priced it; try the next game
            picked += 1
            g["snapshots"].append({"when": "pre-game", "at": pre.get("timestamp"), "books": pv})
            for off in offsets:
                r = get(f"/historical/sports/{sport}/events/{e['id']}/odds",
                        date=iso(ko + dt.timedelta(minutes=off)), regions="us",
                        markets=HALF_MARKETS, oddsFormat="american")
                g["snapshots"].append({"when": f"kickoff+{off}m", "at": r.get("timestamp"),
                                       "books": books_view(r.get("data") if isinstance(r, dict) else None)})
            results.append(g)
            print("  ", g["game"])
    with open(f"{OUT}/oddsapi_test.json", "w") as f:
        json.dump({"credits_remaining": remaining, "games": results}, f, indent=1)

    # readable summary
    lines = ["# The Odds API half-line test", "", f"Credits remaining after test: {remaining}", ""]
    for g in results:
        lines.append(f"## {g['game']} ({g['sport'].split('_')[-1]}, kickoff {g['kickoff']})")
        for s in g["snapshots"]:
            for b in BOOKS:
                mk = s["books"].get(b, {})
                parts = []
                for key in ("spreads", "totals", "spreads_h1", "totals_h1", "spreads_h2", "totals_h2"):
                    if key in mk:
                        o = mk[key]["outcomes"][0]
                        parts.append(f"{key}={o[1]} (upd {mk[key]['last_update']})")
                lines.append(f"- {s['when']} [{s['at']}] {b}: " + ("; ".join(parts) or "nothing"))
        lines.append("")
    with open(f"{OUT}/oddsapi_test.md", "w") as f:
        f.write("\n".join(lines))
    print("credits remaining:", remaining)


if __name__ == "__main__":
    main()
