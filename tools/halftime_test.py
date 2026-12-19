"""Halftime test: do BetOnline and BetUS (and Pinnacle) post 2nd-half lines during a game, and does
this OddsPapi key get them? Watches the bowl/playoff games being played now or starting within
3 hours, asks for their current odds every few minutes until they finish, and records which lines
each book has at each check. Saves probe/halftime.json and commits it every few checks."""
import json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = "https://api.oddspapi.io/v4"
KEY = (os.environ.get("ODDSPAPI_KEY") or "").strip()
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "probe" / "halftime.json"
BOOKS = ["pinnacle+30", "betonline.ag", "betus"]
TOURNAMENTS = [27625, 27627]          # FBS postseason (bowls + playoff), FCS championship
EVERY = 240                           # seconds between checks of each game
STOP_AFTER = 5.3 * 3600
mk = json.loads((ROOT / "probe" / "markets.json").read_text())
calls = {"ok": 0, "refused": 0, "rate_limited": 0}


def get(path, **params):
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        time.sleep(2 + attempt * attempt * 4)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cfb-halftime-test", "Accept-Encoding": "identity"}), timeout=60) as r:
                calls["ok"] += 1
                return json.load(r)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429:
                calls["rate_limited"] += 1
                continue
            calls["refused"] += 1
            print(f"HTTP {e.code} on {path}: {text}", flush=True)
            return {"_error": e.code, "_text": text}
        except (urllib.error.URLError, TimeoutError) as e:
            print("network", e, flush=True)
    return None


def books_in(ans):
    if not isinstance(ans, dict):
        return {}
    for key in ("bookmakerOdds", "bookmakers", "odds"):
        if isinstance(ans.get(key), dict):
            return ans[key]
    return {}


def first_price(m):
    """(handicap or None, [prices]) for a market, whatever shape its outcomes come in."""
    prices = []
    for o in (m.get("outcomes") or {}).values():
        p = o.get("players") if isinstance(o, dict) else None
        v = (p or {}).get("0") if isinstance(p, dict) else o
        if isinstance(v, list):
            v = v[-1] if v else None
        if isinstance(v, dict):
            prices.append(v.get("price"))
    return prices


def summarize(bk):
    """Which lines this book has right now: full / 1H / 2H spreads and totals, with the lines."""
    out = {}
    for mid, m in (bk.get("markets") or {}).items():
        info = mk.get(str(mid)) or {}
        t, per = info.get("marketType"), info.get("period")
        if t not in ("spreads", "totals", "moneyline"):
            continue
        part = {"result": "full", "p1+p2": "1H", "p3+p4": "2H", "p3+p4+overtime": "2H"}.get(per)
        if not part:
            continue
        key = f"{part} {t}"
        out.setdefault(key, []).append({"line": info.get("handicap"), "prices": first_price(m)})
    return {k: v[:3] for k, v in sorted(out.items())}


def save(state, final=False):
    state["calls"] = calls
    state["finished"] = final
    OUT.write_text(json.dumps(state, indent=1))
    subprocess.run(["git", "add", str(OUT)], cwd=ROOT)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode:
        subprocess.run(["git", "commit", "-qm", "Halftime test progress"], cwd=ROOT)
        subprocess.run(["git", "pull", "--rebase", "-q"], cwd=ROOT)
        subprocess.run(["git", "push", "-q"], cwd=ROOT)


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY is missing")
    start = time.time()
    now = datetime.now(timezone.utc)
    fx = []
    for tid in TOURNAMENTS:
        fx += get("fixtures", sportId=14, tournamentId=tid,
                  **{"from": (now - timedelta(days=1)).strftime("%Y-%m-%d"), "to": (now + timedelta(days=1)).strftime("%Y-%m-%d")}) or []
    watch = []
    for f in fx:
        t = datetime.fromisoformat((f.get("startTime") or "1970-01-01T00:00:00Z").replace("Z", "+00:00"))
        if f.get("statusId") in (0, 1) and now - timedelta(hours=4) <= t <= now + timedelta(hours=3):
            watch.append(f)
    state = {"started": now.isoformat(timespec="seconds"), "books": BOOKS, "games": {}}
    for f in watch:
        state["games"][f["fixtureId"]] = {"game": f"{f.get('participant1Name')} v {f.get('participant2Name')}",
                                          "kickoff": f.get("startTime"), "checks": []}
    print("watching:", [g["game"] for g in state["games"].values()], flush=True)
    if not watch:
        save(state, final=True)
        return

    shape_saved = False
    while time.time() - start < STOP_AFTER:
        live = 0
        for fid, g in state["games"].items():
            if g.get("done"):
                continue
            ans = get("odds", fixtureId=fid, bookmakers=",".join(BOOKS))
            check = {"at": datetime.now(timezone.utc).strftime("%H:%M UTC")}
            if isinstance(ans, dict) and "_error" in ans:
                check["error"] = ans["_text"][:200]
            elif ans:
                if not shape_saved:
                    state["answer_shape"] = {k: (type(v).__name__ if not isinstance(v, dict) else list(v)[:8]) for k, v in ans.items()}
                    shape_saved = True
                check["status"] = ans.get("statusId")
                check["books"] = {b: summarize(bk) for b, bk in books_in(ans).items()}
                if ans.get("statusId") == 2:
                    g["done"] = True
            g["checks"].append(check)
            if not g.get("done"):
                live += 1
        save(state)
        if not live:
            break
        time.sleep(EVERY)
    save(state, final=True)


if __name__ == "__main__":
    main()
