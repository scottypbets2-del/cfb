"""Save 1st-half spread/total for CFB and CBB games in their last ~30 minutes before kickoff.
Every run appends a snapshot per game to probe/live_h1/<ET date>.json; the last one before kickoff is the closer.
Both sports run every day: football's closers feed system/h2plays.py, basketball's feed tools/cbb_h1_live.py.
Stops if credits drop below FLOOR."""
import json, os, urllib.request, urllib.error, datetime as dt
KEY = os.environ["THEODDSAPI_KEY"].strip()
B = "https://api.the-odds-api.com/v4"
DAYS = {"2026-12-21"}
FLOOR = 1500
BOOKS = ["pinnacle", "betonlineag", "betus", "bovada"]   # Bovada covers the small basketball games
now = dt.datetime.now(dt.timezone.utc)
et_day = (now - dt.timedelta(hours=5)).date().isoformat()
SPORTS = ["americanfootball_ncaaf", "basketball_ncaab", "basketball_nba"]
def get(p):
    try:
        with urllib.request.urlopen(f"{B}{p}{'&' if '?' in p else '?'}apiKey={KEY}", timeout=60) as r:
            return json.load(r), int(r.headers.get("x-requests-remaining") or 0)
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:200]); return None, None
path = f"probe/live_h1/{et_day}.json"
os.makedirs("probe/live_h1", exist_ok=True)
data = json.load(open(path)) if os.path.exists(path) else {}
left = None
for sport in SPORTS:
    evs, _ = get(f"/sports/{sport}/events")          # free
    soon = sorted(((dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) - now).total_seconds() / 60, e["home_team"]) for e in evs or [])
    print(sport, len(evs or []), "events; next:", [(round(m, 1), h) for m, h in soon if m > -5][:2])
    for e in evs or []:
        ko = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        mins = (ko - now).total_seconds() / 60
        if (ko - dt.timedelta(hours=5)).date().isoformat() == et_day:
            data.setdefault(e["id"], {"sport": sport, "game": f'{e["away_team"]} @ {e["home_team"]}', "away": e["away_team"],
                                      "home": e["home_team"], "kickoff": e["commence_time"], "snaps": []})
        if not (-1 < mins <= 5 or 28 < mins <= 31):        # ~4 checks per game with the 2-minute loop
            continue
        if left is not None and left < FLOOR:
            print("credit floor reached"); break
        d, left = get(f"/sports/{sport}/events/{e['id']}/odds?bookmakers={','.join(BOOKS)}&markets=spreads_h1,totals_h1&oddsFormat=american")
        snap = {"at": now.isoformat(timespec="seconds"), "mins_to_ko": round(mins, 1), "books": {}}
        for b in (d or {}).get("bookmakers") or []:
            row = {}
            for m in b["markets"]:
                for o in m["outcomes"]:
                    if m["key"] == "spreads_h1":
                        row.setdefault("spread", {})[o["name"]] = [o.get("point"), o.get("price")]
                    else:
                        row.setdefault("total", {})[o["name"]] = [o.get("point"), o.get("price")]
                row["updated"] = m.get("last_update")
            snap["books"][b["key"]] = row
        g = data.setdefault(e["id"], {"sport": sport, "game": f'{e["away_team"]} @ {e["home_team"]}', "away": e["away_team"],
                                      "home": e["home_team"], "kickoff": e["commence_time"], "snaps": []})
        g["snaps"].append(snap)
        print(sport, g["game"], round(mins), list(snap["books"]), "credits", left)
json.dump(data, open(path, "w"), indent=1)


# ---------- Excel sheet of every game of the day ----------
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
NAMES = {"pinnacle": "Pinnacle", "betonlineag": "BetOnline", "betus": "BetUS", "bovada": "Bovada"}
wb = Workbook()
for sport, title in (("americanfootball_ncaaf", "College Football"), ("basketball_ncaab", "College Basketball")):
    ws = wb.active if sport.startswith("american") else wb.create_sheet()
    ws.title = title
    head = ["Tip/Kick (ET)", "Away", "Home"]
    for b in BOOKS:
        head += [f"{NAMES[b]} 1H spread (away)", f"{NAMES[b]} 1H total"]
    head += ["Closer used", "Close 1H spread (away)", "Close 1H total", "Last check (min before start)", "DonBest 1H spread (away)", "DonBest 1H total"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3864"); c.alignment = Alignment(wrap_text=True, vertical="center")
    games = sorted((g for g in data.values() if g["sport"] == sport), key=lambda g: (g["kickoff"], g["game"]))
    for g in games:
        ko = dt.datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00")) - dt.timedelta(hours=5)
        pre = [s_ for s_ in g["snaps"] if s_["mins_to_ko"] >= -1]
        last = pre[-1] if pre else None
        row = [ko.strftime("%-I:%M %p"), g.get("away"), g.get("home")]
        def vals(bk):
            r = (last or {}).get("books", {}).get(bk) or {}
            sp = (r.get("spread") or {}).get(g.get("away"), [None])[0]
            tot = (r.get("total") or {}).get("Over", [None])[0]
            return sp, tot
        close = (None, None, None)
        for b in BOOKS:
            sp, tot = vals(b); row += [sp, tot]
        for b in ("betonlineag", "betus", "pinnacle"):              # closer for the 2nd Half System: BetOnline, BetUS, Pinnacle
            sp, tot = vals(b)
            if close[0] is None and sp is not None and tot is not None:
                close = (NAMES[b], sp, tot)
        row += [close[0] or ("no lines" if last else "not checked yet"), close[1], close[2], last["mins_to_ko"] if last else None, None, None]
        ws.append(row)
    widths = [10, 26, 26] + [12] * (2 * len(BOOKS)) + [12, 12, 10, 12, 12, 10]
    for i, w in enumerate(widths):
        ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = w
    ws.freeze_panes = "D2"
    ws.row_dimensions[1].height = 45
wb.save(f"probe/live_h1/1H lines {et_day}.xlsx")
