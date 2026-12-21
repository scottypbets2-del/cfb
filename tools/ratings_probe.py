"""Probe: can each rating source be fetched from GitHub Actions, and what does it look like?"""
import urllib.request, json, re, os
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36", "Accept": "*/*"}
def fetch(url, n=1500):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
            b = r.read(); t = b.decode("utf-8", "replace")
            print(f"\n### {url}\n status {r.status} bytes {len(b)} type {r.headers.get('content-type')}")
            return t
    except Exception as e:
        print(f"\n### {url}\n ERROR {e}"); return ""
os.makedirs("probe/ratings", exist_ok=True)
S = {
 "sagarin": "http://sagarin.com/sports/cfsend.htm",
 "sagarin2": "https://sagarin.com/sports/cfsend.htm",
 "massey_page": "https://masseyratings.com/cf/fbs/ratings",
 "massey_json": "https://masseyratings.com/json/rate.php?argv=AAAAAA&task=json",
 "massey_csv": "https://masseyratings.com/cf/fbs/ratings?format=csv",
 "fpi": "https://site.web.api.espn.com/apis/fitt/v3/sports/football/college-football/powerindex?region=us&lang=en&limit=200",
 "fei": "https://www.bcftoys.com/2026-fei/",
 "fei2": "https://www.bcftoys.com/2026-pfei/",
 "cfbd_sp": "https://api.collegefootballdata.com/ratings/sp?year=2026",
 "ncaa_fbs": "https://www.ncaa.com/stats/football/fbs/current/team/21",
 "ncaa_fcs": "https://www.ncaa.com/stats/football/fcs/current/team/21",
 "espn_sp": "https://www.espn.com/college-football/story/_/id/0/sp-plus-rankings",
}
for k, u in S.items():
    t = fetch(u)
    if t:
        open(f"probe/ratings/{k}.txt", "w").write(t[:400000])
        txt = re.sub(r"<[^>]+>", " ", t); txt = re.sub(r"\s+", " ", txt)
        print(" sample:", txt[:700])
