"""Czeka, aż serwis programylekowe.info.pl/konkursy/ pokaże dane złożone po podanym czasie.

python scripts/wait_for_site.py 2026-12-10T07:15:00Z [maks_minut]
Kod 0 – strona ma świeże dane; 1 – nie doczekano się (mail nie jest wtedy wysyłany).
Serwis przebudowuje się według własnego harmonogramu (repo przegladarka-programow-lekowych, site.yml).
"""
import datetime as dt, json, sys, time, urllib.request

URL = "https://programylekowe.info.pl/konkursy/meta.json"
since = dt.datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00"))
limit = time.time() + 60 * (int(sys.argv[2]) if len(sys.argv) > 2 else 330)
while True:
    try:
        req = urllib.request.Request(f"{URL}?t={int(time.time())}", headers={"Cache-Control": "no-cache"})
        meta = json.load(urllib.request.urlopen(req, timeout=30))
        built = dt.datetime.fromisoformat(meta["wygenerowano"])
        print(f"{dt.datetime.now(dt.timezone.utc):%H:%M} UTC: dashboard złożony {built:%Y-%m-%d %H:%M %z}, potrzebny po {since:%H:%M} UTC", flush=True)
        if built >= since:
            sys.exit(0)
    except Exception as e:
        print(f"Błąd odczytu {URL}: {e!r}", flush=True)
    if time.time() > limit:
        print("Dashboard nie został zaktualizowany w czasie – mail nie zostanie wysłany (zmiany trafią do następnego).")
        sys.exit(1)
    time.sleep(300)
