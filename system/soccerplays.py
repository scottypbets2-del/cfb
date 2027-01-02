"""Soccer System Plays (Jan 2 2027): "Results vs Shots".

The rule (1 unit, on the spread): over each team's last 8 league matches, compare its goal difference with what its
shots on target would normally produce (the league's goals per shot on target over its last 300 matches). That
difference per match is the team's "luck". When one team's luck is at least 1.17 goals a match above the other's,
bet the OTHER team on the spread: results that run ahead of the shots tend to come back, and the market prices the
results.
  Backtest on the six leagues, identical rule: 2010-11 to 2018-19: 2,126 bets, +3.9% at the average market price
  (+6.7% at the best price); 2020-21 to Dec 2026: 1,788 bets, +3.2% at the closing price (+3.9% the day before).

When: posted once the match is within 26 hours of kickoff and it is the next league match for both teams (so the
last 8 are final). The spread is the most balanced line on the board and the price is the median of the books
showing that line. About an hour before kickoff the closing line is saved next to the play.
Graded on the 90-minute score at the posted line and price; quarter lines (x.25, x.75) are half on each side.
Writes docs/data/soccer/plays.json (read by scottypbets.com/soccer/system/); alerts by ntfy if NTFY_TOPIC_SOCCER is set."""
import os, sys, json, difflib, statistics, collections, datetime as dt, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, GAP, KWIN, KMIN = 8, 1.17, 300, 60
WINDOW_H, CLOSE_MIN, WATCH_DAYS = 26, 75, 8
SYSTEM = "Results vs Shots"
NOW = dt.datetime.fromisoformat(os.environ["FAKE_NOW"]) if os.environ.get("FAKE_NOW") else dt.datetime.now(dt.timezone.utc)
OUT = os.path.join(ROOT, "docs", "data", "soccer", "plays.json")
LEAGUES = {"eng.1": ("Premier League", "soccer_epl"), "esp.1": ("La Liga", "soccer_spain_la_liga"), "ita.1": ("Serie A", "soccer_italy_serie_a"),
           "ger.1": ("Bundesliga", "soccer_germany_bundesliga"), "fra.1": ("Ligue 1", "soccer_france_ligue_one"), "ned.1": ("Eredivisie", "soccer_netherlands_eredivisie")}
OFF = ("POSTPONED", "CANCELED", "CANCELLED", "ABANDONED", "SUSPENDED", "FORFEIT", "DELAYED")
norm = lambda s: "".join(c for c in (s or "").lower() if c.isalnum())
ALIAS = {"intermilan": "internazionale", "inter": "internazionale", "atalantabc": "atalanta", "wolves": "wolverhamptonwanderers", "parissg": "parissaintgermain",
         "psg": "parissaintgermain", "athleticbilbao": "athleticclub", "atleticomadrid": "atleticomadrid", "fckoln": "fccologne", "1fckoln": "fccologne",
         "borussiamonchengladbach": "borussiamgladbach", "acmilan": "acmilan", "milan": "acmilan", "asroma": "asroma", "roma": "asroma", "hellasverona": "hellasverona",
         "verona": "hellasverona", "psveindhoven": "psv", "ajax": "ajaxamsterdam", "azalkmaar": "az", "spurs": "tottenhamhotspur", "bayernmunchen": "bayernmunich",
         "fcbayernmunchen": "bayernmunich", "mainz": "mainz05", "fsvmainz05": "mainz05", "1fsvmainz05": "mainz05", "sportingheracles": "heraclesalmelo"}


def sim(a, b):
    a, b = norm(a), norm(b); a = ALIAS.get(a, a); b = ALIAS.get(b, b)
    if a == b: return 1.0
    if len(a) > 3 and len(b) > 3 and (a in b or b in a): return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def us(dec):
    return f"+{round((dec - 1) * 100)}" if dec >= 2 else f"-{round(100 / (dec - 1))}"


def fmt_line(x):
    return "PK" if x == 0 else f"{x:+g}"


def load(slug, years):
    M = []
    for y in years:
        p = os.path.join(ROOT, "data", "history", "soccer", f"{slug}_{y}.json")
        if not os.path.exists(p): continue
        for k, v in json.load(open(p))["matches"].items():
            sot = lambda s: ((v.get("ts") or {}).get(s) or {}).get("sot")
            if sot("h") == 0 and sot("a") == 0: sot = lambda s: None          # ESPN sometimes shows 0-0 shots when the stats are missing
            M.append(dict(id=k, t=ts(v["d"]), st=(v.get("st") or "").replace("STATUS_", ""), done=bool(v.get("done")) and v["h"].get("g") is not None and v["a"].get("g") is not None,
                          h=v["h"]["id"], a=v["a"]["id"], hn=v["h"]["name"], an=v["a"]["name"], hg=v["h"].get("g"), ag=v["a"].get("g"), hs=sot("h"), as_=sot("a")))
    seen, out = set(), []
    for m in sorted(M, key=lambda m: m["t"]):
        if m["id"] not in seen: seen.add(m["id"]); out.append(m)
    return out


def luck_table(M, upto=None):
    """Walks the league's finished matches in order. -> (k, {team: [(gf, ga, sot_for, sot_against), ...]}) using matches before `upto`."""
    H = collections.defaultdict(list); q = collections.deque(maxlen=KWIN)
    for m in M:
        if not m["done"] or (upto and m["t"] >= upto): continue
        if m["hs"] is not None and m["as_"] is not None: q.append((m["hg"] + m["ag"], m["hs"] + m["as_"]))
        H[m["h"]].append((m["hg"], m["ag"], m["hs"], m["as_"])); H[m["a"]].append((m["ag"], m["hg"], m["as_"], m["hs"]))
    k = (sum(a for a, _ in q) / max(1e-9, sum(b for _, b in q))) if len(q) >= KMIN else None
    return k, H


def luck(k, L):
    """Goals per match above (+) or below (-) what the shots on target would give, over the last N league matches."""
    L = [x for x in L[-(N + 2):] if x[2] is not None and x[3] is not None][-N:]      # up to 2 matches with missing stats are skipped
    if k is None or len(L) < N: return None
    return (sum(x[0] - x[1] for x in L) - k * sum(x[2] - x[3] for x in L)) / N


def signal(M, m, k=None, H=None):
    """-> dict(side 'home'|'away', gap, lh, la) when the match qualifies, else None (or a dict without 'side' for info)."""
    if k is None: k, H = luck_table(M, m["t"])
    lh, la = luck(k, H.get(m["h"], [])), luck(k, H.get(m["a"], []))
    if lh is None or la is None: return None
    D = lh - la
    return dict(lh=lh, la=la, gap=abs(D), side=("away" if D >= GAP else "home" if D <= -GAP else None))


def is_next(M, m):
    """True when neither team has an unfinished league match scheduled before this one (so its last 8 are final)."""
    for x in M:
        if x["id"] == m["id"] or x["done"] or x["t"] >= m["t"] or any(o in x["st"] for o in OFF): continue
        if x["t"] < NOW - dt.timedelta(days=2): continue            # stale, never-played fixture
        if {x["h"], x["a"]} & {m["h"], m["a"]}: return False
    return True


def fetch_odds(key):
    K = os.environ.get("THEODDSAPI_KEY", "").strip()
    if not K: return None
    u = f"https://api.the-odds-api.com/v4/sports/{key}/odds?apiKey={K}&regions=us,eu&markets=spreads&oddsFormat=decimal"
    try:
        r = urllib.request.urlopen(u, timeout=40); d = json.loads(r.read())
        print(f"  odds {key}: {len(d)} events, credits left {r.headers.get('x-requests-remaining')}")
        return d
    except Exception as e:
        print("  odds error", key, str(e)[:80]); return None


def main_line(ev, m):
    """Most balanced spread on the board for this event. -> dict(home=point for the home team, ph, pa, books) or None."""
    G = collections.defaultdict(list)
    for b in ev.get("bookmakers") or []:
        for mk in b.get("markets") or []:
            if mk.get("key") != "spreads": continue
            o = {x["name"]: x for x in mk.get("outcomes") or []}
            h, a = o.get(ev["home_team"]), o.get(ev["away_team"])
            if not h or not a or h.get("point") is None or not h.get("price") or not a.get("price"): continue
            if abs(h["point"] + a["point"]) > 1e-6 or h["price"] <= 1.01 or a["price"] <= 1.01: continue
            G[round(h["point"] * 4) / 4].append((h["price"], a["price"]))
    if not G: return None
    nmax = max(len(v) for v in G.values())
    best = None
    for pt, v in G.items():
        if nmax >= 2 and len(v) < 2: continue
        ph, pa = statistics.median(x[0] for x in v), statistics.median(x[1] for x in v)
        bal = abs(1 / ph - 1 / pa)
        if best is None or (bal, -len(v)) < (best[0], -best[1]["books"]): best = (bal, dict(home=pt, ph=round(ph, 3), pa=round(pa, 3), books=len(v)))
    return best[1] if best else None


def find_event(events, m):
    best = (0, None)
    for ev in events or []:
        try: t = ts(ev["commence_time"])
        except Exception: continue
        if abs((t - m["t"]).total_seconds()) > 36 * 3600: continue
        s = min(sim(ev["home_team"], m["hn"]), sim(ev["away_team"], m["an"]))
        if abs((t - m["t"]).total_seconds()) <= 600: s += 0.15
        if s > best[0]: best = (s, ev)
    return best[1] if best[0] >= 0.62 else None


def grade(p, hg, ag):
    mg = (hg - ag) if p["side"] == "home" else (ag - hg)
    ln = p["line"]; parts = (ln,) if (ln * 2) % 1 == 0 else (ln - 0.25, ln + 0.25); r = 0.0
    for l in parts:
        x = mg + l; r += (p["price"] - 1) if x > 0 else (0 if x == 0 else -1)
    r = p["units"] * r / len(parts)
    p["result"] = round(r, 2); p["status"] = "W" if r > 0 else ("L" if r < 0 else "P"); p["final"] = f"{hg}-{ag}"
    if len(parts) == 2 and abs(r) < 0.99 * p["units"] * min(1, p["price"] - 1) and r != 0:
        full_w, full_l = p["units"] * (p["price"] - 1), -p["units"]
        if abs(r - full_w) > 1e-6 and abs(r - full_l) > 1e-6: p["half"] = True


def notify(p):
    topic = os.environ.get("NTFY_TOPIC_SOCCER", "").strip()
    if not topic: return
    body = (f"{p['pick']} ({p['units']:g}u)\n{p['game']} - {p['league']}\n" + "\n".join(p["why"])).encode()
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body, method="POST",
                                 headers={"Title": f"Soccer - {p['units']:g} UNIT - {p['pick']}", "Priority": "high", "Tags": "soccer"})
    try: urllib.request.urlopen(req, timeout=20).read()
    except Exception as e: print("ntfy error", e)


def words(team, v):
    if abs(v) < 0.05: return f"{team}: results in line with their shots over the last {N}"
    return f"{team}: results {abs(v):.2f} goals a match {'better' if v > 0 else 'worse'} than their shots over the last {N}"


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {"plays": []}
    plays = store["plays"]; have = {p["id"] for p in plays}
    years = sorted({NOW.year - 1, NOW.year})
    new, watch, odds = [], [], {}

    def league_odds(slug):
        if slug not in odds: odds[slug] = fetch_odds(LEAGUES[slug][1])
        return odds[slug]

    for slug, (lname, _) in LEAGUES.items():
        M = load(slug, years); byid = {m["id"]: m for m in M}
        k, H = luck_table(M)
        print(f"{slug}: {sum(m['done'] for m in M)} finished, goals per shot on target {k and round(k, 3)}")
        # ---- grade / no action / closing line for posted plays
        for p in plays:
            if p.get("slug") != slug or p["status"] != "pending": continue
            m = byid.get(p["id"])
            if not m: continue
            if m["done"]: grade(p, m["hg"], m["ag"]); print("GRADED", p["pick"], p["final"], p["status"], p["result"]); continue
            if any(o in m["st"] for o in OFF) and NOW > ts(p["date"]) + dt.timedelta(hours=3):
                p["status"] = "NA"; p["result"] = 0; p["note"] = "No action: match " + m["st"].lower().replace("_", " "); continue
            if m["t"].isoformat() != ts(p["date"]).isoformat(): p["date"] = m["t"].isoformat().replace("+00:00", "Z")
            mins = (m["t"] - NOW).total_seconds() / 60
            if 0 < mins <= CLOSE_MIN and not p.get("close"):
                ev = find_event(league_odds(slug), m); ml = ev and main_line(ev, m)
                if ml:
                    ln = ml["home"] if p["side"] == "home" else -ml["home"]; pr = ml["ph"] if p["side"] == "home" else ml["pa"]
                    p["close"] = {"line": ln, "price": pr, "us": us(pr)}
        # ---- new plays and the watch list
        for m in M:
            if m["done"] or any(o in m["st"] for o in OFF) or m["st"] not in ("SCHEDULED",): continue
            hrs = (m["t"] - NOW).total_seconds() / 3600
            if not (0.05 < hrs <= WATCH_DAYS * 24): continue
            s = signal(M, m, k, H)
            if not s or not s["side"]: continue
            team, opp = (m["hn"], m["an"]) if s["side"] == "home" else (m["an"], m["hn"])
            lt, lo = (s["lh"], s["la"]) if s["side"] == "home" else (s["la"], s["lh"])
            nxt = is_next(M, m)
            if m["id"] in have: continue
            if hrs > WINDOW_H or not nxt:
                watch.append({"id": m["id"], "slug": slug, "league": lname, "date": m["t"].isoformat().replace("+00:00", "Z"), "game": f"{m['hn']} v {m['an']}",
                              "team": team, "gap": round(s["gap"], 2), "firm": bool(nxt)})
                continue
            ev = find_event(league_odds(slug), m); ml = ev and main_line(ev, m)
            if not ml: print("  no spread yet for", m["hn"], "v", m["an"]); continue
            ln = ml["home"] if s["side"] == "home" else -ml["home"]; pr = ml["ph"] if s["side"] == "home" else ml["pa"]
            new.append({"id": m["id"], "slug": slug, "league": lname, "date": m["t"].isoformat().replace("+00:00", "Z"), "game": f"{m['hn']} v {m['an']}",
                        "home": m["hn"], "away": m["an"], "home_id": m["h"], "away_id": m["a"], "posted": NOW.isoformat(timespec="minutes"), "status": "pending",
                        "units": 1, "system": SYSTEM, "market": "spread", "side": s["side"], "team": team, "line": ln, "price": pr, "us": us(pr), "books": ml["books"],
                        "gap": round(s["gap"], 2), "pick": f"{team} {fmt_line(ln)} ({us(pr)})",
                        "why": [words(team, lt), words(opp, lo), f"Gap {s['gap']:.2f} goals a match (a play needs {GAP})"]})
    for p in new:
        print("SOCCER PLAY", p["pick"], "|", p["game"], p["league"]); notify(p)
    plays += new
    store.update(plays=plays, watch=sorted(watch, key=lambda w: w["date"]), updated=NOW.isoformat(timespec="minutes"),
                 rules={"last": N, "gap": GAP, "window_hours": WINDOW_H})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(store, open(OUT, "w"), indent=1)
    print(f"{len(new)} new soccer plays; {sum(p['status'] == 'pending' for p in plays)} pending; {len(watch)} on the watch list")


if __name__ == "__main__":
    main()
