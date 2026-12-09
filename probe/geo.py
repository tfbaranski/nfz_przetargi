"""Sprawdza dostępność portali z wielu krajów przez publiczne API check-host.net."""
import json, time, urllib.request, urllib.parse, urllib.error
URLS = ["https://serwer-ks.nfz-bydgoszcz.pl/ap-pubpst/", "https://www-2.nfz-lublin.pl/ap-pubpst/",
        "https://sdsikch.nfz-bialystok.pl/ap-pubpst/", "https://www.nfz-poznan.pl/", "https://aplikacje.nfz-lodz.pl/CLO_WO/"]
H = {"Accept": "application/json", "User-Agent": "nfz-probe"}
def get(u):
    for i in range(6):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60))
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            time.sleep(20 * (i + 1))
    raise SystemExit("429")
nodes = get("https://check-host.net/nodes/hosts")["nodes"]
out = {}
for url in URLS:
    time.sleep(10)
    r = get("https://check-host.net/check-http?" + urllib.parse.urlencode({"host": url, "max_nodes": 60}))
    time.sleep(25)
    res = get(f"https://check-host.net/check-result/{r['request_id']}")
    out[url] = {}
    for node, val in res.items():
        loc = nodes.get(node, {}).get("location", ["?", "?"])
        cc = loc[0] if loc else "?"
        v = val[0] if val else None
        out[url][f"{cc}:{node.split('.')[0]}"] = (v[0], v[2], v[3]) if v else None
    print("==", url)
    for k, v in sorted(out[url].items()):
        print("  ", k, v)
json.dump(out, open("out/geo.json", "w"), indent=1)
