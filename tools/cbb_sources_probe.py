import urllib.request, json
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
tests = {
 "torvik_json": "https://barttorvik.com/2027_team_results.json",
 "torvik_trank": "https://barttorvik.com/trank.php?year=2027&json=1",
 "torvik_robots": "https://barttorvik.com/robots.txt",
 "kenpom_home": "https://kenpom.com/",
 "kenpom_robots": "https://kenpom.com/robots.txt",
 "evanmiya": "https://evanmiya.com/",
 "evanmiya_robots": "https://evanmiya.com/robots.txt",
 "bpi": "https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/mens-college-basketball/powerindex?region=us&lang=en&limit=400",
 "massey": "https://masseyratings.com/cb/ncaa-d1/ratings",
}
for k, u in tests.items():
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
            b = r.read()
            print(k, r.status, len(b), b[:300].decode("utf-8", "ignore").replace("\n", " ")[:300])
    except Exception as e:
        print(k, "ERR", str(e)[:150])
