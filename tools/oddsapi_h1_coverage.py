"""How many upcoming CFB and CBB games have 1st-half spread/total right now, and from which books. ~2 credits per game."""
import json, os, urllib.request, urllib.error, datetime as dt, collections
KEY = os.environ["THEODDSAPI_KEY"].strip()
B = "https://api.the-odds-api.com/v4"
def get(p):
    try:
        with urllib.request.urlopen(f"{B}{p}{'&' if '?' in p else '?'}apiKey={KEY}", timeout=60) as r:
            return json.load(r), r.headers.get("x-requests-remaining")
    except urllib.error.HTTPError as e: return {"err": e.code, "body": e.read().decode()[:200]}, None
now = dt.datetime.now(dt.timezone.utc)
res = {}
for sport, hours in [("americanfootball_ncaaf", 24 * 9), ("basketball_ncaab", 30)]:
    evs, _ = get(f"/sports/{sport}/events")
    evs = [e for e in evs if now < dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) < now + dt.timedelta(hours=hours)]
    rows = []; books = collections.Counter(); left = None
    for e in evs:
        d, left = get(f"/sports/{sport}/events/{e['id']}/odds?regions=us,us2,eu&markets=spreads_h1,totals_h1&oddsFormat=american")
        bk = {b["key"]: sorted(m["key"] for m in b["markets"]) for b in (d.get("bookmakers") or [])} if isinstance(d, dict) else {}
        for k in bk: books[k] += 1
        rows.append({"game": f'{e["away_team"]} @ {e["home_team"]}', "start": e["commence_time"], "books": bk})
    res[sport] = {"games": len(rows), "with_h1": sum(1 for r in rows if r["books"]),
                  "with_pinnacle": sum(1 for r in rows if "pinnacle" in r["books"]),
                  "with_betonline": sum(1 for r in rows if "betonlineag" in r["books"]),
                  "books": dict(books.most_common()), "rows": rows, "credits_left": left}
    print(sport, res[sport]["games"], res[sport]["with_h1"], left)
json.dump(res, open("probe/oddsapi_h1_coverage.json", "w"), indent=1)
