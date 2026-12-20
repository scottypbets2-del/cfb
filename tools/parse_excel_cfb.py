"""Read the College_Football_Daily_<year>.xlsx files into one game list."""
import openpyxl, re, sys, json, glob, datetime as dt

def num(v):
    if v is None or v == '' or (isinstance(v, str) and v.startswith('#')): return None
    try: return float(v)
    except: return None

def tab_date(name, season):
    m = re.fullmatch(r'(\d{1,2})-(\d{1,2})(?:-(\d{2}))?', name.strip())
    if not m: return None
    mo, d = int(m[1]), int(m[2])
    yr = season if mo >= 7 else season + 1
    return dt.date(yr, mo, d)

def parse(path, season):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    games, skipped = [], []
    for ws in wb.worksheets:
        day = tab_date(ws.title, season)
        bowls = ws.title.strip().lower().startswith('bowl')
        if day is None and not bowls:
            skipped.append(ws.title); continue
        rows = list(ws.iter_rows(min_row=2, max_col=67, values_only=True))
        i = 0
        while i < len(rows) - 1:
            a, h = rows[i], rows[i + 1]
            if a[1] and h[1] and isinstance(a[1], str) and isinstance(h[1], str):
                C = lambda r, col: r[col] if col < len(r) else None
                def pair(col):   # signed per-team value; None if neither row entered
                    return num(C(a, col)), num(C(h, col))
                # inputs (to tell "missing" from 0): E vegas spread, AK 1HS, AY 2HS, H O/U, AS 1HT, BG 2HT
                has_sp = num(C(a, 4)) is not None or num(C(h, 4)) is not None
                has_1hs = num(C(a, 36)) is not None or num(C(h, 36)) is not None
                has_2hs = num(C(a, 50)) is not None or num(C(h, 50)) is not None
                g = {
                    "date": day.isoformat() if day else None, "tab": ws.title,
                    "time": str(a[0]) if a[0] else None,
                    "away": a[1].strip(), "home": h[1].strip(),
                    "site": [C(a, 65), C(h, 65)],
                    "score_1h": pair(13), "score_2h": pair(14), "score_f": pair(15),
                    "open_spread": pair(9) if num(C(a, 9)) is not None else None,   # SS
                    "open_total": num(C(a, 11)),                                   # ST
                    "ml": pair(10) if num(C(a, 10)) is not None else None,         # ML
                    "close_spread": pair(18) if has_sp else None,                  # S (signed)
                    "close_total": num(C(a, 7)),                                   # O/U
                    "h1_spread": pair(37) if has_1hs else None,                    # AL
                    "h1_total": num(C(a, 44)),                                     # AS
                    "h2_spread": pair(51) if has_2hs else None,                    # AZ
                    "h2_total": num(C(a, 58)),                                     # BG
                }
                games.append(g); i += 2
            else:
                i += 1
    return games, skipped

if __name__ == "__main__":
    out = {}
    for f in sorted(glob.glob('/mnt/user-data/uploads/*College_Football_Daily_*.xlsx')):
        season = int(re.search(r'_(\d{4})\.xlsx', f)[1])
        if season in out: continue
        g, sk = parse(f, season)
        out[season] = {"games": g, "skipped_tabs": sk}
    for s_, v_ in out.items():
        json.dump(v_["games"], open(f"data/lines/excel_cfb_{s_}.json", "w"), separators=(",", ":"))
    for s, v in out.items():
        G = v["games"]
        c = lambda k: sum(1 for x in G if x[k] is not None)
        print(s, "games", len(G), "| tabs", len({x['tab'] for x in G}), "| skipped", v["skipped_tabs"])
        print("   close spr", c('close_spread'), "close tot", c('close_total'), "open spr", c('open_spread'),
              "ML", c('ml'), "| 1H spr", c('h1_spread'), "1H tot", c('h1_total'), "| 2H spr", c('h2_spread'), "2H tot", c('h2_total'))
