"""One-off check, round 4: coverage of Pinnacle, BetOnline and BetUS for FBS and FCS games, and how
the half-line rule would play out (both halves from the same book, first book in priority order that
has both). Finished November games. Writes probe/round4.json."""
import json, os, random, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from pathlib import Path

BASE = "https://api.oddspapi.io/v4"
KEY = (os.environ.get("ODDSPAPI_KEY") or "").strip()
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "probe"
CANDIDATES = [["pinnacle+30", "pinnacle"], ["betonline.ag", "betonline.ag+30"], ["betus", "betus+30"]]
LINES = {"Full spread": ("spreads", "result"), "Full total": ("totals", "result"), "Moneyline": ("moneyline", "result"),
         "1H spread": ("spreads", "p1+p2"), "1H total": ("totals", "p1+p2"), "1H moneyline": ("moneyline", "p1+p2"),
         "2H spread": ("spreads", "p3+p4+overtime", "p3+p4"), "2H total": ("totals", "p3+p4+overtime", "p3+p4")}
HALVES = ["1H spread", "1H total", "2H spread", "2H total"]
errors = []


def get(path, **params):
    shown = dict(params)
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    for _ in range(6):
        time.sleep(3.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cfb-probe", "Accept-Encoding": "identity"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:300]
            errors.append({"params": shown, "status": e.code, "error": text})
            if e.code == 429:
                try:
                    time.sleep(json.loads(text)["error"]["retryMs"] / 1000 + 1)
                except (ValueError, KeyError, TypeError):
                    time.sleep(6)
                continue
            return None
        except (urllib.error.URLError, TimeoutError) as e:
            errors.append({"params": shown, "error": str(e)}); time.sleep(3)
    return None


def kinds_of(bk, mk):
    return {((mk.get(str(mid)) or {}).get("marketType"), (mk.get(str(mid)) or {}).get("period")) for mid in (bk.get("markets") or {})}


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY is missing")
    mk = json.loads((OUT / "markets.json").read_text())
    teams = json.loads((ROOT / "docs" / "data" / "teams.json").read_text())["teams"]
    level = {t["name"]: t["level"] for t in teams.values()}
    fx = [f for f in json.loads((OUT / "fixtures_nov.json").read_text()) if f.get("statusId") == 2]

    time.sleep(5)
    # which name of each book does this key accept? (test on one FBS game)
    probe_fx = next(f for f in fx if level.get(f["participant1Name"]) == "FBS" and level.get(f["participant2Name"]) == "FBS")
    books = []
    for names in CANDIDATES:
        for b in names:
            if get("historical-odds", fixtureId=probe_fx["fixtureId"], bookmakers=b) is not None:
                books.append(b); break
    print("books this key can use:", books)

    fbs = [f for f in fx if level.get(f["participant1Name"]) == "FBS" and level.get(f["participant2Name"]) == "FBS"]
    fcs = [f for f in fx if level.get(f["participant1Name"]) == "FCS" and level.get(f["participant2Name"]) == "FCS"]
    random.seed(11)
    sample = [("FBS", f) for f in random.sample(fbs, min(20, len(fbs)))] + [("FCS", f) for f in random.sample(fcs, min(25, len(fcs)))]

    n, have, halves_from, games = Counter(), {l: {b: Counter() for b in books} for l in ("FBS", "FCS")}, {"FBS": Counter(), "FCS": Counter()}, []
    for lvl, f in sample:
        h = get("historical-odds", fixtureId=f["fixtureId"], bookmakers=",".join(books))
        if h is None:
            continue
        n[lvl] += 1
        got = {}
        for b in books:
            ks = kinds_of(((h.get("bookmakers") or {}).get(b) or {}), mk)
            got[b] = [name for name, key in LINES.items() if any((key[0], per) in ks for per in key[1:])]
            for name in got[b]:
                have[lvl][b][name] += 1
        # the half-line rule: first book (in priority order) with all four half lines
        src = next((b for b in books if all(x in got[b] for x in HALVES)), None)
        halves_from[lvl][src or "none"] += 1
        games.append({"level": lvl, "game": f"{f['participant1Name']} v {f['participant2Name']}", "start": f["startTime"],
                      "halves_from": src, "lines": got})
        write(books, n, have, halves_from, games)

    write(books, n, have, halves_from, games, final=True)


def write(books, n, have, halves_from, games, final=False):
    pct = {lvl: {b: {name: f"{have[lvl][b][name]}/{n[lvl]}" for name in LINES} for b in books} for lvl in have}
    (OUT / "round4.json").write_text(json.dumps({"finished": final, "books": books, "games_checked": dict(n), "coverage": pct,
                                                 "half_lines_taken_from": {k: dict(v) for k, v in halves_from.items()},
                                                 "games": games, "errors": errors[-20:]}, indent=1))
    print(len(games), "games done", flush=True)


if __name__ == "__main__":
    main()
