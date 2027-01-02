import os, sys, json, urllib.request, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "system"))
import soccerplays as sp
for slug in ("esp.1", "ita.1", "fra.1"):
    d = sp.fetch_odds(sp.LEAGUES[slug][1])
    for ev in d or []:
        if not any(x in ev["home_team"] + ev["away_team"] for x in ("Real Madrid", "Lecce", "Auxerre", "Strasbourg")): continue
        print(ev["commence_time"], ev["home_team"], "v", ev["away_team"])
        for b in ev["bookmakers"]:
            for mk in b["markets"]:
                print("    ", [(o["name"][:12], o.get("point"), o["price"]) for o in mk["outcomes"]])
        print("   main:", sp.main_line(ev, None))
