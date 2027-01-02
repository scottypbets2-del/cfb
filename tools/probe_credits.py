import os, time, urllib.request, datetime as dt
K = os.environ["THEODDSAPI_KEY"].strip()
prev = None
for i in range(19):
    r = urllib.request.urlopen(f"https://api.the-odds-api.com/v4/sports?apiKey={K}", timeout=30)
    left, used = int(r.headers.get("x-requests-remaining")), int(r.headers.get("x-requests-used"))
    print("CR", dt.datetime.utcnow().strftime("%H:%M:%S"), "left", left, "used", used, "delta", None if prev is None else prev - left, flush=True)
    prev = left; time.sleep(10)
