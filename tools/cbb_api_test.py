"""5-game test: does The Odds API history have BetOnline / BetUS college basketball full-game and 1st-half lines?

Day: 2026-11-17 (DonBest BetOnline closers saved for comparison).
1. Historical events list (1 credit).
2. Market list for every event that day (1 credit each) -> 1st-half coverage by book.
3. Full odds for 5 games just before tip (50 credits each): h2h, spreads, totals, spreads_h1, totals_h1.
Writes probe/cbb_api_test.json.
"""
import json, os, sys, datetime as dt, urllib.request, urllib.parse, urllib.error

KEY = os.environ["THEODDSAPI_KEY"].strip()
BASE = "https://api.the-odds-api.com/v4"
SPORT = "basketball_ncaab"
BOOKS = "betonlineag,betus"
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-11-17"
NEXT = (dt.date.fromisoformat(DAY) + dt.timedelta(days=1)).isoformat()
MAXEV = int(sys.argv[2]) if len(sys.argv) > 2 else 60      # events whose market list is checked (1 credit each)
PICK = ["Hofstra", "Liberty", "Central Michigan", "Rider", "Duke"] if DAY == "2026-11-17" else None
left = None


def get(path, **p):
    global left
    p["apiKey"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(p)}"
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            left = r.headers.get("x-requests-remaining")
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:300]}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


out = {}
ev = get(f"/historical/sports/{SPORT}/events", date=f"{DAY}T14:00:00Z")
events = [e for e in (ev.get("data") or []) if e["commence_time"].startswith((DAY, NEXT + "T0"))]
print("events listed:", len(events), "credits left:", left)
if not events:
    print(ev); sys.exit(1)

cov = {"betonlineag": {"h1": 0, "fg": 0}, "betus": {"h1": 0, "fg": 0}}
markets = {}
for e in events[:MAXEV]:
    t = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) - dt.timedelta(minutes=5)
    m = get(f"/historical/sports/{SPORT}/events/{e['id']}/markets", date=iso(t), bookmakers=BOOKS)
    if "error" in m:
        print("markets error", m); break
    bks = {b["key"]: [x["key"] for x in b.get("markets", [])] for b in (m.get("data") or {}).get("bookmakers", [])}
    markets[f"{e['away_team']} @ {e['home_team']}"] = bks
    for b, ks in bks.items():
        if b in cov:
            cov[b]["fg"] += "spreads" in ks
            cov[b]["h1"] += "spreads_h1" in ks
print("market lists:", len(markets), "coverage:", cov, "credits left:", left)
out["events"] = len(events); out["coverage"] = cov; out["markets"] = markets

games = []
if PICK is None:     # first 5 games whose market list had BetOnline spreads
    keys = [k for k, v in markets.items() if "spreads" in v.get("betonlineag", [])][:5]
    PICK = [k.split(" @ ")[1] for k in keys]
for name in PICK:
    e = next((x for x in events if name in x["home_team"] or name in x["away_team"]), None)
    if not e:
        print("not found:", name); continue
    t = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) - dt.timedelta(minutes=2)
    o = get(f"/historical/sports/{SPORT}/events/{e['id']}/odds", date=iso(t), bookmakers=BOOKS,
            markets="h2h,spreads,totals,spreads_h1,totals_h1", oddsFormat="american")
    d = o.get("data") or {}
    row = {"game": f"{e['away_team']} @ {e['home_team']}", "tip": e["commence_time"], "snapshot": o.get("timestamp"), "books": {}}
    for b in d.get("bookmakers", []):
        r = {}
        for mk in b.get("markets", []):
            r[mk["key"]] = [(x["name"], x.get("point"), x["price"]) for x in mk["outcomes"]]
        row["books"][b["key"]] = r
    if "error" in o:
        row["error"] = o
    games.append(row)
    print(json.dumps(row, ensure_ascii=False))
out["games"] = games
out["credits_left"] = left
os.makedirs("probe", exist_ok=True)
json.dump(out, open(f"probe/cbb_api_test_{DAY}.json", "w"), indent=1, ensure_ascii=False)
print("credits left:", left)
