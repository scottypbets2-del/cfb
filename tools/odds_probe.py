"""One-off check: which sportsbooks on OddsPapi post college football lines, including 1st/2nd-half
spreads and totals, for FBS and FCS games. Writes probe/*.json (no keys or account details)."""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

BASE = "https://api.oddspapi.io/v4"
KEY = (os.environ.get("ODDSPAPI_KEY") or "").strip()
OUT = Path(__file__).resolve().parent.parent / "probe"
OUT.mkdir(exist_ok=True)
SPORT = 14   # American football
WANT_BOOKS = ["pinnacle", "draftkings", "fanduel", "betmgm", "caesars", "bet365", "betrivers", "espnbet",
              "fanatics", "hardrockbet", "bovada", "circasports", "betonline", "bookmaker", "betcris", "heritage"]
calls = Counter()


def get(path, gap=1.1, **params):
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    for _ in range(4):
        time.sleep(gap)
        calls[path] += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cfb-probe", "Accept-Encoding": "identity"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429:
                try:
                    ms = json.loads(body).get("error", {}).get("retryMs", 5000)
                except ValueError:
                    ms = 5000
                print(f"429 on {path}, waiting {ms} ms: {body[:120]}")
                time.sleep(ms / 1000 + 0.5)
                continue
            print(f"HTTP {e.code} on {path} {params.get('fixtureId', '')}: {body}")
            return None
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"network error on {path}: {e}")
            time.sleep(3)
    return None


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=1, sort_keys=True, default=str))


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY is missing: add it under Settings > Secrets and variables > Actions.")

    acct = get("account") or {}
    save("account_limits.json", {k: v for k, v in acct.items() if isinstance(v, (int, float, bool))
                                 or (isinstance(v, str) and any(w in k.lower() for w in ("plan", "tier")))})

    books = get("bookmakers") or []
    slugs = sorted({(b.get("slug") or b.get("bookmaker") or "") for b in books if isinstance(b, dict)} - {""})
    save("bookmakers.json", slugs)
    use = [b for b in WANT_BOOKS if b in slugs]
    for b in slugs:      # US-looking books we didn't list
        if len(use) < 18 and any(w in b for w in ("draftkings", "fanduel", "mgm", "caesars", "circa", "pinnacle", "espn")) and b not in use:
            use.append(b)
    print("books to test:", use)

    tours = get("tournaments", sportId=SPORT) or []
    ncaa = [t for t in tours if "ncaa" in json.dumps(t).lower() or "college" in json.dumps(t).lower()]
    save("tournaments_ncaa.json", ncaa)
    tids = [str(t.get("tournamentId")) for t in ncaa if t.get("tournamentId")]
    print("NCAA tournaments:", [(t.get("tournamentId"), t.get("tournamentName")) for t in ncaa])

    mk_rows = get("markets", sportId=SPORT) or []
    mk = {str(m["marketId"]): {k: m.get(k) for k in ("marketName", "marketType", "period", "handicap", "outcomes")} for m in mk_rows}
    save("markets.json", mk)
    save("market_kinds.json", Counter(f"{m.get('marketType')} | {m.get('period')} | {m.get('marketName')}" for m in mk.values()).most_common())

    # finished college games from a busy stretch of November (full FBS + FCS Saturdays)
    fixtures = []
    d0 = date(2026, 11, 6)
    for i in range(4):
        a, b = d0 + timedelta(days=7 * i), d0 + timedelta(days=7 * i + 6)
        for tid in tids or ["27653"]:
            fx = get("fixtures", sportId=SPORT, tournamentId=tid, **{"from": a.isoformat(), "to": b.isoformat()}) or []
            fixtures += fx
    seen, fx_all = set(), []
    for f in fixtures:
        if f.get("fixtureId") not in seen:
            seen.add(f["fixtureId"]); fx_all.append(f)
    save("fixtures_nov.json", [{k: f.get(k) for k in ("fixtureId", "participant1Name", "participant2Name", "tournamentName",
                                                       "startTime", "statusId", "hasOdds")} for f in fx_all])
    done = [f for f in fx_all if f.get("statusId") == 2]
    print(f"{len(fx_all)} college fixtures in Nov 6 - Dec 2, {len(done)} finished")
    step = max(1, len(done) // 40)
    sample = done[::step][:40]

    per_fixture, book_has = [], defaultdict(Counter)
    for f in sample:
        fid = f["fixtureId"]
        row = {"fixtureId": fid, "game": f"{f.get('participant1Name')} v {f.get('participant2Name')}",
               "start": f.get("startTime"), "books": {}}
        for i in range(0, len(use), 3):
            h = get("historical-odds", gap=3.2, fixtureId=fid, bookmakers=",".join(use[i:i + 3])) or {}
            for slug, bk in (h.get("bookmakers") or {}).items():
                kinds = Counter()
                for mid, m in (bk.get("markets") or {}).items():
                    info = mk.get(str(mid)) or {}
                    if any((o.get("players") or {}).get("0") for o in (m.get("outcomes") or {}).values()):
                        kinds[f"{info.get('marketType')}|{info.get('period')}"] += 1
                if kinds:
                    row["books"][slug] = dict(kinds)
                    for k in kinds:
                        book_has[slug][k] += 1
            if not per_fixture and h and i == 0:
                save("historical_sample.json", h)      # one raw answer, to see the shape
        per_fixture.append(row)
        print(row["game"], {b: sorted(v) for b, v in row["books"].items()})

    save("by_fixture.json", per_fixture)
    save("summary.json", {"sampled_games": len(sample), "books_tested": use,
                          "games_with_market_per_book": {b: dict(c) for b, c in book_has.items()},
                          "api_calls": dict(calls)})
    print("calls:", dict(calls))


if __name__ == "__main__":
    main()
