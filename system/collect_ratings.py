"""Collect every rating source once and save a dated snapshot (raw pages + parsed values).
Writes data/ratings/raw/<date>/*  and  data/ratings/sources_<date>.json  (never overwrites older dates)."""
import datetime as dt, json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import sources as S

ROOT = S.ROOT
today = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
season = today.year if today.month >= 7 else today.year - 1
raw_dir = os.path.join(ROOT, "data", "ratings", "raw", today.isoformat())
os.makedirs(raw_dir, exist_ok=True)
T = S.Teams()
out = {"date": today.isoformat(), "season": season, "sources": {}}


def grab(key, url):
    try:
        t = S.fetch(url)
        open(os.path.join(raw_dir, f"{key}.html" if not key.startswith("fpi") else f"{key}.json"), "w").write(t)
        return t
    except Exception as e:
        print(f"{key}: FAILED {e}"); return None


def store(key, res, n_expected):
    data, miss, asof = res
    out["sources"][key] = {"teams": data, "unmatched": miss, "asof": asof, "count": len(data)}
    print(f"{key}: {len(data)} teams (expected ~{n_expected}) unmatched {miss}" + (f" as of {asof}" if asof else ""))


t = grab("sagarin", S.URLS["sagarin"]);              t and store("sagarin", S.parse_sagarin(t, T), 266)
t = grab("fpi", S.URLS["fpi"]);                      t and store("fpi", S.parse_fpi(t, T), 138)
t = grab("sp", S.URLS["sp"]);                        t and store("sp", S.parse_sp(t, T), 138)
t = grab("fei", S.URLS["fei"].format(year=season));  t and store("fei", S.parse_fei(t, T), 138)
for lv in ("fbs", "fcs"):
    pages, url = [], S.URLS[f"ncaa_{lv}"]
    first = grab(f"ncaa_{lv}", url)
    if not first: continue
    pages.append(first)
    for p in sorted(set(re.findall(rf'/stats/football/{lv}/current/team/21/p(\d+)', first)), key=int):
        time.sleep(1)
        t = grab(f"ncaa_{lv}_p{p}", f"{url}/p{p}")
        if t: pages.append(t)
    store(f"ncaa_{lv}", S.parse_ncaa(pages, T, lv.upper()), 138 if lv == "fbs" else 128)
json.dump(out, open(os.path.join(ROOT, "data", "ratings", f"sources_{today.isoformat()}.json"), "w"), indent=0)
