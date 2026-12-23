import urllib.request, re
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read().decode("utf-8","ignore")
print("ROBOTS-KENPOM\n" + get("https://kenpom.com/robots.txt"))
h = get("https://kenpom.com/")
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
print("KENPOM rows", len(rows))
for r in rows[1:4]: print(re.sub(r"<[^>]+>", "|", r)[:400])
e = get("https://evanmiya.com/")
print("EVANMIYA has 'Relative Ratings'?", "atings" in e, len(e)); print(re.sub(r"<[^>]+>", " ", e)[2000:3000])
