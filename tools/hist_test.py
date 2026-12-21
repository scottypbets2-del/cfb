import sys, os, json, datetime as dt
sys.path.insert(0, "system"); import h2plays as H
r = H.historical_closer({"id":"2026","name":"Appalachian State Mountaineers","short":"App State","loc":"Appalachian State","nick":"Mountaineers","abbr":"APP"},
                        {"id":"2393","name":"Middle Tennessee Blue Raiders","short":"MTSU","loc":"Middle Tennessee","nick":"Blue Raiders","abbr":"MTSU"},
                        dt.datetime(2026,12,21,16,0,tzinfo=dt.timezone.utc))
print("RESULT", r)
