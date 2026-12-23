"""Read the College_Basketball_<yyyy-yy>.xlsx daily sheets into one game list per season.

Columns are found by their header names, because each season's sheet layout differs:
  Team Name | Vegas Spread (typed on the favorite's row) | Vegas O/U | SS | ML | ST | 1H | 2H | F
  Spread (+1 = signed per-team closing spread) | 1HS (+1 signed) | 1HT | 2HS (+1 signed) | 2HT
Output: data/lines/excel_cbb_<espn year>.json (espn year = the year the season ends).
Usage: python tools/parse_excel_cbb.py file.xlsx [file.xlsx ...]
"""
import openpyxl, re, sys, json, os, datetime as dt
from collections import defaultdict

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "lines")


def num(v):
    if v is None or v == "" or isinstance(v, bool) or (isinstance(v, str) and (v.startswith("#") or v.strip() in ("N/A", "-"))):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def tab_date(name, start):
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})(?:-(\d{2}))?", name.strip())
    if not m:
        return None
    mo, d = int(m[1]), int(m[2])
    return dt.date(start if mo >= 7 else start + 1, mo, d)


def columns(hdr):
    first = {}
    for i, h in enumerate(hdr):
        if isinstance(h, str):
            first.setdefault(h.strip(), i)
    if "Vegas O/U" not in first and "O/U" in first:          # NBA sheets: plain "O/U"
        first["Vegas O/U"] = first["O/U"]
    need = ["Team Name", "Vegas Spread", "Vegas O/U", "SS", "ML", "ST", "1H", "2H", "F", "Spread", "1HS", "1HT", "2HS", "2HT"]
    miss = [k for k in need if k not in first]
    if miss:
        raise ValueError(f"missing columns {miss}")
    return first


def parse(path, start):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    games, skipped = [], []
    for ws in wb.worksheets:
        day = tab_date(ws.title, start)
        if day is None:
            skipped.append(ws.title); continue
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        c = columns(rows[0])
        C = lambda r, k, off=0: r[c[k] + off] if c[k] + off < len(r) else None
        i = 1
        while i < len(rows) - 1:
            a, h = rows[i], rows[i + 1]
            na, nh = C(a, "Team Name"), C(h, "Team Name")
            if isinstance(na, str) and isinstance(nh, str) and na.strip() and nh.strip():
                pair = lambda k, off=0: [num(C(a, k, off)), num(C(h, k, off))]
                has = lambda k: num(C(a, k)) is not None or num(C(h, k)) is not None
                sp, s1, s2 = pair("Spread", 1), pair("1HS", 1), pair("2HS", 1)
                tot = lambda k: next((v for v in (num(C(a, k)), num(C(h, k))) if v), None)
                ss, ml = pair("SS"), pair("ML")
                f = pair("F")
                games.append({
                    "date": day.isoformat(), "tab": ws.title, "time": str(a[0]) if a and a[0] else None,
                    "away": na.strip(), "home": nh.strip(), "site": None,
                    "score_1h": pair("1H"), "score_2h": pair("2H"), "score_f": f if None not in f and sum(f) > 0 else None,
                    "open_spread": ss if None not in ss else None,
                    "open_total": tot("ST"),
                    "ml": ml if None not in ml else None,
                    "close_spread": sp if has("Vegas Spread") and None not in sp else None,
                    "close_total": tot("Vegas O/U"),
                    "h1_spread": s1 if has("1HS") and None not in s1 else None,
                    "h1_total": tot("1HT"),
                    "h2_spread": s2 if has("2HS") and None not in s2 else None,
                    "h2_total": tot("2HT"),
                })
                i += 2
            else:
                i += 1
    return games, skipped


if __name__ == "__main__":
    by_year = defaultdict(list)
    for p in sys.argv[1:]:
        start = int(re.search(r"(\d{4})-\d{2}", os.path.basename(p))[1])
        g, sk = parse(p, start)
        print(os.path.basename(p), "games", len(g), "tabs", len({x["tab"] for x in g}), "skipped", sk)
        by_year[start + 1] += g
    for y, G in by_year.items():
        seen, out = set(), []
        for g in G:                     # the same game in two files counts once (the one with more lines wins)
            k = (g["date"], g["away"].lower(), g["home"].lower())
            filled = sum(g[x] is not None for x in ("close_spread", "close_total", "h1_spread", "h1_total", "h2_spread", "h2_total"))
            if k in seen:
                j = next(n for n, x in enumerate(out) if (x["date"], x["away"].lower(), x["home"].lower()) == k)
                if filled > sum(out[j][x] is not None for x in ("close_spread", "close_total", "h1_spread", "h1_total", "h2_spread", "h2_total")):
                    out[j] = g
                continue
            seen.add(k); out.append(g)
        json.dump(out, open(os.path.join(OUT, f"excel_{os.environ.get('SPORT', 'cbb')}_{y}.json"), "w"), separators=(",", ":"))
        cnt = lambda k: sum(1 for x in out if x[k] is not None)
        print(y, "games", len(out), "| days", len({x["date"] for x in out}), f"{min(x['date'] for x in out)} to {max(x['date'] for x in out)}",
              "| close spr", cnt("close_spread"), "tot", cnt("close_total"), "ML", cnt("ml"),
              "| 1H", cnt("h1_spread"), cnt("h1_total"), "| 2H", cnt("h2_spread"), cnt("h2_total"))
