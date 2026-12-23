import urllib.request, re, os
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def get(u, h=UA):
    with urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=40) as r: return r.status, r.read().decode("utf-8","ignore")
s, h = get("https://evanmiya.com/team-ratings")
os.makedirs("probe/cbb", exist_ok=True); open("probe/cbb/evanmiya.html","w").write(h)
print("EM", s, len(h), "Minnesota" in h, "George Washington" in h, h.count("netRating"), h.count("Net Rating"))
i = h.find("Minnesota"); print(h[i-400:i+400])
