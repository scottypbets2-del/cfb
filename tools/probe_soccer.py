"""Probe: structure of ESPN soccer shot events (commentary / keyEvents), for the downloader."""
import json, urllib.request, collections
UA = {"User-Agent": "Mozilla/5.0"}
def get(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read())
B = "https://site.api.espn.com/apis/site/v2/sports/soccer"
for slug, eid in (("eng.1", "401879204"), ("ned.1", "401875505")):
    s = get(f"{B}/{slug}/summary?event={eid}")
    cm = s.get("commentary") or []; ke = s.get("keyEvents") or []
    print("P1", slug, "commentary", len(cm), "keyEvents", len(ke))
    print("P2 commentary item keys", list(cm[0].keys()), "| play keys", sorted({k for c in cm for k in (c.get("play") or {}).keys()}))
    t = collections.Counter(((c.get("play") or {}).get("type") or {}).get("text") for c in cm)
    print("P3 commentary play types", dict(t))
    print("P3 keyEvent types", dict(collections.Counter((k.get("type") or {}).get("text") for k in ke)))
    seen = set()
    for c in cm:
        p = c.get("play") or {}; ty = (p.get("type") or {}).get("text")
        if ty and ("hot" in ty or "oal" in ty or "enalty" in ty or "Save" in ty or "Post" in ty or "Block" in ty) and ty not in seen:
            seen.add(ty); print("P4", ty, "::", json.dumps(c)[:900])
    txt = json.dumps(s)
    i = txt.find("expectedGoals")
    if i >= 0: print("P5 expectedGoals context:", txt[max(0, i - 300):i + 300])
    print("P6 header comp", json.dumps(s["header"]["competitions"][0])[:700])
    print("P7 gameInfo", json.dumps(s.get("gameInfo"))[:300])
    r = s["rosters"][0]; print("P8 roster top", {k: (v if not isinstance(v, (list, dict)) else type(v).__name__) for k, v in r.items()}, "| player", json.dumps(r["roster"][0])[:500])
