"""College basketball: match parsed DonBest Line History rows to ESPN games; write data/lines/donbest_cbb.json.
Book order BetOnline > BetUS. Each half's spread and total come from the same book.
Usage: python tools/donbest_cbb_match.py donbest_cbb_parsed.json"""
import json, re, sys, datetime as dt, collections, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scraper"))
import build as b
import cbb   # adds the basketball team-name aliases
LG = os.environ.get("LEAGUE", "cbb")     # LEAGUE=nba: the same for the NBA
if LG == "nba":
    import nba  # adds the NBA aliases

rows = json.load(open(sys.argv[1]))
ORDER = ["BetOnline", "BetUS", "Heritage", "BetHorizon"]


def spread(s):
    m = re.match(r"^(pk|[+-]?)(\d*)(½)?", (s or "").strip())
    if not m: return None
    if m.group(1) == "pk": return 0.0
    if not m.group(2) and not m.group(3): return None
    v = (int(m.group(2)) if m.group(2) else 0) + (0.5 if m.group(3) else 0)
    return -v if m.group(1) == "-" else v


def total(s):
    m = re.match(r"^(\d+)(½)?", (s or "").strip())
    return int(m.group(1)) + (0.5 if m.group(2) else 0) if m else None


byday = collections.defaultdict(list)
for y in sorted({int(r["date"][:4]) + (1 if int(r["date"][5:7]) >= (8 if LG == "nba" else 7) else 0) for r in rows}):
    for e in json.load(open(f"data/history/{LG}_{y}.json"))["games"]:
        if e.get("date") and len(e["comps"]) == 2:
            byday[b.et_date(e["date"])].append(e)

matched, miss = {}, []
for r in rows:
    d = dt.date.fromisoformat(r["date"])
    best = (0, None, None)
    for e in byday[d] + byday[d + dt.timedelta(days=1)]:
        c0, c1 = e["comps"]
        for A, H in ((c0, c1), (c1, c0)):
            sc = min(b.sim(r["away"], A), b.sim(r["home"], H))
            if sc > best[0]: best = (sc, e, (A, H))
    if best[0] < 0.72:
        miss.append(f'{r["date"]} {r["away"]} @ {r["home"]}'); continue
    e, (A, H) = best[1], best[2]
    matched.setdefault(e["id"], {}).setdefault(r["kind"], {})[r["book"]] = {
        "away": A["id"], "home": H["id"], "sp_a": spread(r.get("sp_away")), "sp_h": spread(r.get("sp_home")),
        "tot": total(r.get("tot"))}

out = {}
for eid, k in matched.items():
    o = {"status": "ok", "teams": {}, "book": {}}
    def put(tid, key, v):
        if v is not None: o["teams"].setdefault(tid, {})[key] = v
    for kind, sk, tk in (("2H", "h2_spread", "h2_total"), ("1H", "h1_spread", "h1_total")):
        if kind not in k: continue
        bks = k[kind]
        bk = next((x for x in ORDER if x in bks and bks[x]["sp_a"] is not None and bks[x]["tot"] is not None), None) \
            or next((x for x in ORDER if x in bks), None)
        x = bks[bk]
        put(x["away"], sk, x["sp_a"]); put(x["home"], sk, x["sp_h"])
        if x["tot"] is not None: o[tk] = x["tot"]
        o["book"][kind] = bk
    if "Game" in k:
        for x in [k["Game"][bb] for bb in ORDER if bb in k["Game"]]:
            if x["sp_a"] is not None and not any("spread" in v for v in o["teams"].values()):
                put(x["away"], "spread", x["sp_a"]); put(x["home"], "spread", x["sp_h"])
            if x["tot"] is not None and "total" not in o: o["total"] = x["tot"]
    out[eid] = o
json.dump(out, open(f"data/lines/donbest_{LG}.json", "w"), separators=(",", ":"))
print("rows", len(rows), "unmatched", len(miss), "games", len(out))
for m in sorted(set(miss)): print("  unmatched:", m)
