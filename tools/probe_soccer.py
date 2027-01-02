"""Probe soccer data, part 2: ESPN feeds (short date ranges) and which football-data.co.uk files carry xG."""
import json, urllib.request
UA = {"User-Agent": "Mozilla/5.0"}
def get(u, raw=False, t=40):
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t).read()
        return b.decode("utf-8", "replace") if raw else json.loads(b)
    except Exception as e:
        return {"_err": str(e)[:120]} if not raw else "ERR " + str(e)[:120]
L = {"eng.1": "Premier League", "fra.1": "Ligue 1", "ger.1": "Bundesliga", "ita.1": "Serie A", "ned.1": "Eredivisie", "esp.1": "La Liga",
     "uefa.champions": "Champions League", "uefa.europa": "Europa League", "uefa.europa.conf": "Conference League"}
B = "https://site.api.espn.com/apis/site/v2/sports/soccer"
for slug, name in L.items():
    out = []
    for rng in ("20201001-20201031", "20221001-20221031", "20251001-20251031", "20261201-20261231", "20270102-20270131"):
        d = get(f"{B}/{slug}/scoreboard?dates={rng}&limit=400")
        out.append(f"{rng[:6]}: {len(d.get('events') or [])}" + (" " + d["_err"] if "_err" in d else ""))
    print("E1", name, slug, " | ".join(out))
for slug in ("eng.1", "ned.1", "uefa.champions"):
    d = get(f"{B}/{slug}/scoreboard?dates=20261201-20261231&limit=400")
    ev = [e for e in d.get("events") or [] if e["status"]["type"]["completed"]]
    if not ev: print("E2", slug, "no completed events", str(d)[:200]); continue
    e = ev[-1]; c = e["competitions"][0]
    print("E2", slug, e["id"], e["date"], e["name"], [(x["homeAway"], x["team"]["id"], x["team"]["displayName"], x.get("score")) for x in c["competitors"]],
          "| status", e["status"]["type"]["name"], "| venue", (c.get("venue") or {}).get("fullName"), "| neutral", c.get("neutralSite"))
    print("E2 scoreboard stats", [(s.get("name"), s.get("displayValue")) for s in c["competitors"][0].get("statistics") or []][:25])
    s = get(f"{B}/{slug}/summary?event={e['id']}")
    print("E3 summary keys", list(s))
    for t in (s.get("boxscore") or {}).get("teams") or []:
        print("E3 team stats", t["team"]["displayName"], [(x.get("name"), x.get("displayValue")) for x in t.get("statistics") or []])
    ros = s.get("rosters") or []
    if ros:
        r0 = (ros[0].get("roster") or [{}])[0]
        print("E3 roster", len(ros[0].get("roster") or []), "players; fields", list(r0.keys()), "| starter", r0.get("starter"), "| stats", [(x.get("name"), x.get("displayValue")) for x in r0.get("stats") or []][:14])
    txt = json.dumps(s)
    print("E3 mentions", {k: txt.count(k) for k in ("expectedGoals", "xG", "fieldPosition", "shotsOnTarget", "lineup", "formation")}, "| keyEvents", len(s.get("keyEvents") or []), "| commentary", len(s.get("commentary") or []))
    ke = [k for k in s.get("keyEvents") or [] if "goal" in json.dumps(k.get("type", {})).lower()]
    if ke: print("E3 goal event", json.dumps(ke[0])[:500])
d = get(f"{B}/eng.1/scoreboard?dates=20270102-20270105&limit=50")
pre = [e for e in d.get("events") or [] if e["status"]["type"]["state"] == "pre"]
if pre:
    s = get(f"{B}/eng.1/summary?event={pre[0]['id']}")
    print("E5 pre-match", pre[0]["name"], pre[0]["date"], "keys", list(s), "| rosters", [len(r.get("roster") or []) for r in s.get("rosters") or []], "| odds", json.dumps(s.get("odds") or s.get("pickcenter") or [])[:300])
print("=== football-data.co.uk columns by season")
for code in ("E0", "F1", "D1", "I1", "N1", "SP1"):
    out = []
    for season in ("1920", "2223", "2526", "2627"):
        t = get(f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv", raw=True)
        lines = t.strip().split("\n"); h = lines[0].lstrip("\ufeff").split(",")
        out.append(f"{season}: {len(lines) - 1} rows xG={'HxG' in h} shots={'HS' in h} PinnClose={'PSCH' in h} AvgClose={'AvgCH' in h} OUclose={'AvgC>2.5' in h} AHclose={'AHCh' in h}")
    print("F2", code, " | ".join(out))
