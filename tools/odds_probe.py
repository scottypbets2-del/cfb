"""One-off check, round 3: how often Pinnacle (pinnacle+30, the book this key can use) posts each line
for FBS games versus FCS games. Uses finished November games. Writes probe/round3.json."""
import json, os, random, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from pathlib import Path

BASE = "https://api.oddspapi.io/v4"
KEY = (os.environ.get("ODDSPAPI_KEY") or "").strip()
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "probe"
BOOK = "pinnacle+30"
LINES = {"Full spread": ("spreads", "result"), "Full total": ("totals", "result"), "Moneyline": ("moneyline", "result"),
         "1H spread": ("spreads", "p1+p2"), "1H total": ("totals", "p1+p2"), "1H moneyline": ("moneyline", "p1+p2"),
         "2H spread": ("spreads", "p3+p4+overtime"), "2H total": ("totals", "p3+p4+overtime")}


def get(path, **params):
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    for _ in range(3):
        time.sleep(3.2)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cfb-probe", "Accept-Encoding": "identity"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:300]
            print("HTTP", e.code, text)
            if e.code == 429:
                time.sleep(6); continue
            return None
        except (urllib.error.URLError, TimeoutError) as e:
            print("network", e); time.sleep(3)
    return None


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY is missing")
    mk = json.loads((OUT / "markets.json").read_text())
    teams = json.loads((ROOT / "docs" / "data" / "teams.json").read_text())["teams"]
    level = {t["name"]: t["level"] for t in teams.values()}
    fx = json.loads((OUT / "fixtures_nov.json").read_text())
    fbs, fcs = [], []
    for f in fx:
        if f.get("statusId") != 2:
            continue
        l1, l2 = level.get(f["participant1Name"]), level.get(f["participant2Name"])
        if l1 == "FBS" and l2 == "FBS":
            fbs.append(f)
        elif l1 == "FCS" and l2 == "FCS":
            fcs.append(f)
    random.seed(7)
    sample = [("FBS", f) for f in random.sample(fbs, min(30, len(fbs)))] + [("FCS", f) for f in random.sample(fcs, min(50, len(fcs)))]
    print(f"matched {len(fbs)} FBS-vs-FBS and {len(fcs)} FCS-vs-FCS finished games; sampling {len(sample)}")

    have = {"FBS": Counter(), "FCS": Counter()}
    n = Counter()
    rows = []
    for lvl, f in sample:
        h = get("historical-odds", fixtureId=f["fixtureId"], bookmakers=BOOK)
        if h is None:
            continue
        n[lvl] += 1
        mkts = ((h.get("bookmakers") or {}).get(BOOK) or {}).get("markets") or {}
        kinds = {((mk.get(str(mid)) or {}).get("marketType"), (mk.get(str(mid)) or {}).get("period")) for mid in mkts}
        got = [name for name, key in LINES.items() if key in kinds]
        for g in got:
            have[lvl][g] += 1
        rows.append({"level": lvl, "game": f"{f['participant1Name']} v {f['participant2Name']}", "lines": got})
    pct = {lvl: {name: f"{have[lvl][name]}/{n[lvl]} ({round(100 * have[lvl][name] / n[lvl]) if n[lvl] else 0}%)" for name in LINES} for lvl in have}
    (OUT / "round3.json").write_text(json.dumps({"book": BOOK, "games_checked": dict(n), "coverage": pct, "games": rows}, indent=1))
    print(json.dumps(pct, indent=1))


if __name__ == "__main__":
    main()
