import urllib.request, re, json, os
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read().decode("utf-8","ignore")
h = get("https://kenpom.com/")
os.makedirs("probe/cbb", exist_ok=True); open("probe/cbb/kenpom.html","w").write(h)
print(re.findall(r"<thead.*?</thead>", h, re.S)[0][:3000])
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
for r in rows[2:5]: print([re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)])
b = json.loads(get("https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/mens-college-basketball/powerindex?region=us&lang=en&limit=400"))
open("probe/cbb/bpi.json","w").write(json.dumps(b))
print(b.get("categories", [{}])[0].get("names") if b.get("categories") else list(b)[:10])
t = b["teams"][0]; print(json.dumps(t)[:1500])
