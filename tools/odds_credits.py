import os, urllib.request
k = os.environ["THEODDSAPI_KEY"].strip()
with urllib.request.urlopen(f"https://api.the-odds-api.com/v4/sports?apiKey={k}", timeout=30) as r:
    print("remaining", r.headers.get("x-requests-remaining"), "used", r.headers.get("x-requests-used"))
