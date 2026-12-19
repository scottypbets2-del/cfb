"""One-off check, round 2: why historical odds came back empty, and what this key can see.
Tries each bookmaker alone on a few finished college games and on upcoming bowl games,
and records the HTTP status and the shape of each answer (never the key). Writes probe/round2.json."""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

BASE = "https://api.oddspapi.io/v4"
KEY = (os.environ.get("ODDSPAPI_KEY") or "").strip()
OUT = Path(__file__).resolve().parent.parent / "probe"
OUT.mkdir(exist_ok=True)
SPORT = 14
BOOKS = ["pinnacle", "pinnacle+30", "pinnacle+5", "draftkings", "fanduel", "betmgm", "caesars", "bet365",
         "circasports", "espnbet", "fanatics", "hardrockbet", "bovada.lv", "betonline.ag"]
log = []


def get(path, gap=3.2, **params):
    shown = {k: v for k, v in params.items()}
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    for _ in range(3):
        time.sleep(gap)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cfb-probe", "Accept-Encoding": "identity"}), timeout=60) as r:
                body = json.load(r)
                log.append({"path": path, "params": shown, "status": r.status, "shape": shape(body)})
                return body
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:400]
            log.append({"path": path, "params": shown, "status": e.code, "error": text})
            if e.code == 429:
                try:
                    time.sleep(json.loads(text).get("error", {}).get("retryMs", 5000) / 1000 + 0.5)
                except ValueError:
                    time.sleep(5)
                continue
            return None
        except (urllib.error.URLError, TimeoutError) as e:
            log.append({"path": path, "params": shown, "error": str(e)})
            time.sleep(3)
    return None


def shape(x, depth=0):
    """A short description of a JSON answer: keys and sizes, not the data."""
    if depth > 3:
        return type(x).__name__
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in list(x.items())[:12]} | ({"...": f"{len(x)} keys"} if len(x) > 12 else {})
    if isinstance(x, list):
        return [f"list of {len(x)}"] + ([shape(x[0], depth + 1)] if x else [])
    return type(x).__name__


def market_kinds(bk, mk):
    kinds = Counter()
    for mid, m in (bk.get("markets") or {}).items():
        info = mk.get(str(mid)) or {}
        kinds[f"{info.get('marketType')}|{info.get('period')}"] += 1
    return dict(kinds)


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY is missing")
    mk = json.loads((OUT / "markets.json").read_text())
    fx = json.loads((OUT / "fixtures_nov.json").read_text())
    picks = [f for f in fx if f["participant1Name"].startswith(("Missouri Tigers", "Florida Atlantic"))][:2]
    picks += [f for f in fx if "Montana" in f["participant1Name"] + f["participant2Name"]][:1]
    res = {"finished": [], "upcoming": []}

    for f in picks:
        row = {"game": f"{f['participant1Name']} v {f['participant2Name']}", "start": f["startTime"], "by_book": {}}
        h = get("historical-odds", fixtureId=f["fixtureId"])                    # no book named
        row["no_book_param"] = market_kinds_all(h, mk)
        for b in BOOKS:
            h = get("historical-odds", fixtureId=f["fixtureId"], bookmakers=b)
            row["by_book"][b] = market_kinds_all(h, mk)
        res["finished"].append(row)

    # upcoming bowl games: current odds for every book in one call
    today = date.today()
    up = get("fixtures", gap=1.2, sportId=SPORT, tournamentId=27625,
             **{"from": today.isoformat(), "to": (today + timedelta(days=10)).isoformat()}) or []
    for f in [u for u in up if u.get("statusId") == 0][:3]:
        row = {"game": f"{f.get('participant1Name')} v {f.get('participant2Name')}", "start": f.get("startTime"), "hasOdds": f.get("hasOdds")}
        o = get("odds", gap=1.2, fixtureId=f["fixtureId"])
        row["all_books"] = market_kinds_all(o, mk)
        o = get("odds", gap=1.2, fixtureId=f["fixtureId"], bookmakers="pinnacle")
        row["pinnacle_only"] = market_kinds_all(o, mk)
        res["upcoming"].append(row)

    (OUT / "round2.json").write_text(json.dumps(res, indent=1, sort_keys=True))
    (OUT / "round2_log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(res, indent=1)[:6000])


def market_kinds_all(h, mk):
    if h is None:
        return "request failed (see round2_log.json)"
    books = (h or {}).get("bookmakers") or {}
    if not books:
        return f"no bookmakers in answer; top-level keys: {list(h)[:10] if isinstance(h, dict) else type(h).__name__}"
    return {slug: market_kinds(bk, mk) for slug, bk in books.items()}


if __name__ == "__main__":
    main()
