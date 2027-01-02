"""Probe soccer data: ESPN feeds, The Odds API coverage/history, football-data.co.uk, Understat."""
import json, os, urllib.request, urllib.error, re
UA = {"User-Agent": "Mozilla/5.0"}
def get(u, raw=False, t=40):
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t).read()
        return b.decode("utf-8", "replace") if raw else json.loads(b)
    except Exception as e:
        return {"_err": str(e)[:120]} if not raw else "ERR " + str(e)[:120]
L = {"eng.1": "Premier League", "fra.1": "Ligue 1", "ger.1": "Bundesliga", "ita.1": "Serie A", "ned.1": "Eredivisie", "esp.1": "La Liga",
     "uefa.champions": "Champions League", "uefa.europa": "Europa League", "uefa.europa.conf": "Conference League"}
print("=== ESPN")
for slug, name in L.items():
    out = []
    for rng in ("20220801-20230630", "20250801-20260630", "20260801-20270102"):
        d = get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={rng}&limit=1000")
        ev = d.get("events") or []
        out.append(f"{rng[:4]}: {len(ev)}" + (" " + d["_err"] if "_err" in d else ""))
    print("E1", name, slug, " | ".join(out))
d = get("https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261220-20261231&limit=50")
ev = [e for e in d.get("events") or [] if e["status"]["type"]["completed"]]
if ev:
    e = ev[0]; c = e["competitions"][0]
    print("E2 event", e["id"], e["date"], e["name"], [(x["homeAway"], x["team"]["id"], x["team"]["displayName"], x.get("score")) for x in c["competitors"]])
    print("E2 scoreboard stat names", [s.get("name") for s in c["competitors"][0].get("statistics") or []])
    s = get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/summary?event={e['id']}")
    print("E3 summary keys", list(s))
    for t in (s.get("boxscore") or {}).get("teams") or []:
        print("E3 team stats", t["team"]["displayName"], [(x.get("name"), x.get("displayValue")) for x in t.get("statistics") or []])
    print("E3 rosters", [(len(r.get("roster") or []), list((r.get("roster") or [{}])[0].keys())[:12]) for r in s.get("rosters") or []])
    ke = s.get("keyEvents") or []
    print("E3 keyEvents", len(ke), json.dumps(ke[:2])[:600])
    cm = s.get("commentary") or []
    print("E3 commentary", len(cm), json.dumps(cm[:1])[:300])
    print("E3 odds/pickcenter", json.dumps(s.get("pickcenter") or s.get("odds") or [])[:300])
    txt = json.dumps(s)
    print("E3 mentions", {k: txt.count(k) for k in ("expectedGoals", "xG", "fieldPositionX", "coordinate", "shotsOnTarget")})
st = get("https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings")
try:
    en = st["children"][0]["standings"]["entries"][0]
    print("E4 standings", en["team"]["displayName"], [(x["name"], x.get("displayValue")) for x in en["stats"]][:14])
except Exception as ex: print("E4 standings err", ex, str(st)[:200])

print("=== The Odds API")
K = os.environ.get("THEODDSAPI_KEY", "").strip(); B = "https://api.the-odds-api.com/v4"
sp = get(f"{B}/sports?all=true&apiKey={K}")
keys = {x["key"]: (x["title"], x["active"]) for x in sp if isinstance(x, dict) and x.get("group") == "Soccer"} if isinstance(sp, list) else {}
want = ["soccer_epl", "soccer_france_ligue_one", "soccer_germany_bundesliga", "soccer_italy_serie_a", "soccer_netherlands_eredivisie",
        "soccer_spain_la_liga", "soccer_uefa_champs_league", "soccer_uefa_europa_league", "soccer_uefa_europa_conference_league"]
print("O1 soccer sports listed:", len(keys)); print("O1", {k: keys.get(k) for k in want})
def hist(k, date, markets="h2h,totals,spreads"):
    u = f"{B}/historical/sports/{k}/odds?apiKey={K}&date={date}&regions=eu,us&markets={markets}&oddsFormat=decimal"
    try:
        r = urllib.request.urlopen(u, timeout=60); d = json.load(r); left = r.headers.get("x-requests-remaining"); used = r.headers.get("x-requests-last")
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code} {e.read()[:100]}"
    ev = d.get("data") or []
    bk = sorted({b["key"] for e in ev for b in e["bookmakers"]})
    mk = sorted({m["key"] for e in ev for b in e["bookmakers"] for m in b["markets"]})
    return f"events {len(ev)} | books {len(bk)} pinnacle={'pinnacle' in bk} betonline={'betonlineag' in bk} | markets {mk} | cost {used} left {left}"
for k in want:
    for date in ("2020-10-24T10:00:00Z", "2023-02-18T10:00:00Z"):
        print("O2", k, date[:10], hist(k, date))
ev = get(f"{B}/sports/soccer_epl/events?apiKey={K}")
if isinstance(ev, list) and ev:
    e = ev[0]
    o = get(f"{B}/sports/soccer_epl/events/{e['id']}/odds?apiKey={K}&regions=eu,us&markets=h2h,totals,spreads,btts,alternate_totals,h2h_h1,totals_h1&oddsFormat=decimal")
    print("O3 next EPL", e["home_team"], "v", e["away_team"], e["commence_time"], "markets", sorted({m["key"] for b in (o.get("bookmakers") or []) for m in b["markets"]}),
          "books", sorted({b["key"] for b in o.get("bookmakers") or []})[:25])
    pin = next((b for b in o.get("bookmakers") or [] if b["key"] == "pinnacle"), None)
    if pin: print("O3 pinnacle", json.dumps(pin["markets"])[:700])

print("=== football-data.co.uk (free CSVs: results, shots, closing odds)")
for code, season in (("E0", "2526"), ("F1", "2223"), ("D1", "2526"), ("I1", "2526"), ("N1", "2526"), ("SP1", "2526"), ("E0", "2627")):
    t = get(f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv", raw=True)
    lines = t.strip().split("\n")
    print("F1", code, season, "rows", len(lines) - 1, "| cols", lines[0][:420] if lines else "")
    if code == "E0" and season == "2627": print("F1 last row", lines[-1][:300])

print("=== Understat (xG)")
t = get("https://understat.com/league/EPL/2026", raw=True)
print("U1 page", len(t), t[:80].replace("\n", " "), "| datesData" , "datesData" in t, "| teamsData", "teamsData" in t)
for u in ("https://understat.com/getLeagueData/EPL/2026", "https://understat.com/main/getLeagueData/EPL/2026"):
    t2 = get(u, raw=True); print("U2", u[-28:], len(t2), t2[:200].replace("\n", " "))
m = re.search(r"datesData\s*=\s*JSON\.parse\('(.*?)'\)", t)
if m:
    d = json.loads(m.group(1).encode().decode("unicode_escape"))
    print("U3 matches", len(d), json.dumps(d[0])[:400])
