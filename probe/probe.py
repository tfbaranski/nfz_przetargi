"""Jednorazowy test dostępu do portali konkursowych OW NFZ (HTTP + Playwright)."""
import json, re, sys, time, pathlib, traceback
import requests
from playwright.sync_api import sync_playwright

OUT = pathlib.Path("out"); OUT.mkdir(exist_ok=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
import os
portals = json.load(open(pathlib.Path(__file__).with_name("portals.json"), encoding="utf-8"))
if os.environ.get("OW_FILTER"):
    portals = [p for p in portals if p["ow"] in os.environ["OW_FILTER"].split(",")]

def classify(html: str) -> str:
    if "_Incapsula_Resource" in html or "Incapsula incident" in html: return "incapsula"
    if "__VIEWSTATE" in html: return "aspnet-webforms"
    if "Informator o postępowaniach" in html or "Przeglądarka postępowań" in html or "postępowa" in html: return "content"
    return "other"

results = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    for pt in portals:
        tag = f"{pt['ow']}_{pt['woj']}"
        r = dict(pt)
        # 1) zwykły HTTP
        try:
            t = time.time()
            resp = requests.get(pt["url"], headers={"User-Agent": UA}, timeout=30)
            r["http_status"] = resp.status_code
            r["http_bytes"] = len(resp.content)
            r["http_class"] = classify(resp.text)
            r["http_seconds"] = round(time.time() - t, 1)
            (OUT / f"{tag}_http.html").write_bytes(resp.content)
        except Exception as e:
            r["http_error"] = repr(e)[:300]
        # 2) Playwright
        ctx = browser.new_context(user_agent=UA, locale="pl-PL")
        page = ctx.new_page()
        xhr = []
        page.on("request", lambda req: xhr.append({"method": req.method, "type": req.resource_type, "url": req.url})
                if req.resource_type in ("xhr", "fetch", "document") else None)
        try:
            page.goto(pt["url"], wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(3000)
            html = page.content()
            r["pw_title"] = page.title()
            r["pw_class"] = classify(html)
            r["pw_bytes"] = len(html)
            r["pw_text_sample"] = re.sub(r"\s+", " ", page.inner_text("body"))[:600]
            (OUT / f"{tag}_pw.html").write_text(html, encoding="utf-8")
            page.screenshot(path=str(OUT / f"{tag}_pw.png"), full_page=True)
            # Kamsoft: spróbuj otworzyć informator 2026
            if pt["system"] == "kamsoft":
                try:
                    page.get_by_text(re.compile(r"Informator o postępowaniach na rok 2026")).first.click(timeout=15000)
                    page.wait_for_load_state("networkidle", timeout=60000)
                    page.wait_for_timeout(3000)
                    (OUT / f"{tag}_pw_2026.html").write_text(page.content(), encoding="utf-8")
                    page.screenshot(path=str(OUT / f"{tag}_pw_2026.png"), full_page=True)
                    r["pw_2026_url"] = page.url
                    r["pw_2026_text_sample"] = re.sub(r"\s+", " ", page.inner_text("body"))[:1500]
                except Exception as e:
                    r["pw_2026_error"] = repr(e)[:300]
            # ap-pubpst: lista postępowań
            if pt["system"] == "ap-pubpst" and pt["ow"] != "00":
                try:
                    url = pt["url"].rstrip("/") + "/user/pst/pstlst@default+start"
                    page.goto(url, wait_until="networkidle", timeout=60000)
                    page.wait_for_timeout(4000)
                    (OUT / f"{tag}_pw_list.html").write_text(page.content(), encoding="utf-8")
                    page.screenshot(path=str(OUT / f"{tag}_pw_list.png"), full_page=True)
                    r["pw_list_class"] = classify(page.content())
                    r["pw_list_text_sample"] = re.sub(r"\s+", " ", page.inner_text("body"))[:1500]
                except Exception as e:
                    r["pw_list_error"] = repr(e)[:300]
        except Exception as e:
            r["pw_error"] = repr(e)[:300]
        r["requests"] = xhr[:80]
        ctx.close()
        results.append(r)
        print(f"{tag}: http={r.get('http_status')}/{r.get('http_class')} pw={r.get('pw_class')} {r.get('pw_error','')}", flush=True)
    browser.close()

json.dump(results, open(OUT / "results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
with open(OUT / "summary.md", "w", encoding="utf-8") as f:
    f.write("| OW | woj | system | HTTP | HTTP klasa | Playwright | 2026/lista |\n|---|---|---|---|---|---|---|\n")
    for r in results:
        sub = r.get("pw_list_class") or ("ok" if r.get("pw_2026_url") else r.get("pw_2026_error", "")[:40])
        f.write(f"| {r['ow']} | {r['woj']} | {r['system']} | {r.get('http_status', r.get('http_error','')[:40])} | {r.get('http_class','')} | {r.get('pw_class', r.get('pw_error','')[:40])} | {sub} |\n")
print(open(OUT / "summary.md", encoding="utf-8").read())
