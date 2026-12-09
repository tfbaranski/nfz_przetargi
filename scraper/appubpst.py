"""Adapter „Przeglądarki postępowań” (ap-pubpst, Kamsoft/SIKCH)."""
import re, base64
from bs4 import BeautifulSoup
from common import norm, LEK_RE

SEARCH_JS = r"""
async ([year]) => {
  const f = document.forms[0];
  const fd = new FormData(f);
  fd.set('FFFOAL01@status', ''); fd.set('FFFRIQ04@roklst', String(year)); fd.set('SEARCH_BUTTON', 'Szukaj');
  fd.delete('COUNT_BUTTON');
  const r = await fetch(f.action, {method: 'POST', body: new URLSearchParams(fd)});
  return await r.text();
}
"""
GET_JS = r"""
async ([url, post]) => { const r = await fetch(url, {method: post ? 'POST' : 'GET'}); return await r.text(); }
"""
NEXT_RE = re.compile(r"tnavNext\"\s*onclick=\"if\(this\.className\.indexOf\('Disable'\)<0\)kamAjaxInit\.postUrl\('\.\./pst/([^']+)'")


def _rows(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.select("table.table-dynamic tbody tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 6:
            continue
        txt = [norm(td.get_text(" ")) for td in tds]
        links = {norm(a.get_text()): a.get("href") for a in tr.find_all("a") if a.get("href")}
        numtd = txt[2]
        m = re.search(r"(\d{2}-\d{2}-\d{6}/\S+)", numtd)
        pub = re.search(r"Data publikacji:\s*([\d-]+)", numtd)
        okres = re.findall(r"[PK]:\s*([\d-]+)", txt[-1])
        out.append({
            "numer": m.group(1) if m else numtd,
            "status": re.sub(r"\s*ogłoszenia, zapytania ofertowe.*", "", txt[1]).strip().capitalize(),
            "data_publikacji": pub.group(1) if pub else "",
            "tryb": txt[3],
            "przedmiot": re.sub(r"\s*zakresy świadczeń.*", "", txt[4]),
            "obszar": txt[5],
            "okres": " - ".join(okres),
            "_zal": links.get("ogłoszenia, zapytania ofertowe"),
            "_zkr": links.get("zakresy świadczeń"),
        })
    return out


def scrape(page, portal, years, known, log):
    base = portal["url"].rstrip("/") + "/user/pst/"
    results = []
    for year in years:
        page.goto(base + "pstlst@default+start", wait_until="networkidle", timeout=90000)
        if page.locator("form").count() == 0 or "przerwa" in page.content().lower() and "Lista postępowań" not in page.content():
            raise RuntimeError("portal niedostępny (przerwa serwisowa lub błąd)")
        html = page.evaluate(SEARCH_JS, [year])
        all_rows, n = [], 0
        while True:
            all_rows += _rows(html)
            n += 1
            m = NEXT_RE.search(html)
            if not m or n > 200:
                break
            html = page.evaluate(GET_JS, [base + m.group(1).replace("&amp;", "&"), True])
            if "table-dynamic" not in html:
                break
        total = len(all_rows)
        rows = [r for r in all_rows if LEK_RE.search(r["numer"] + " " + r["przedmiot"])]
        log(f"  {year}: {len(rows)} postępowań na programy lekowe (z {total} wszystkich), stron {n}")
        for r in rows:
            r["rok"] = year
            old = known.get(r["numer"])
            if old and old.get("opis"):
                r["opis"] = old["opis"]
            elif r["_zkr"]:
                try:
                    zh = page.evaluate(GET_JS, [base + r["_zkr"].replace("../pst/", ""), False])
                    zs = BeautifulSoup(zh, "html.parser")
                    names = [norm(td.get_text(" ")) for tr in zs.select("table.table-dynamic tbody tr")
                             for td in tr.find_all("td")[1:3]]
                    r["opis"] = " | ".join(x for x in names if x and not x.isdigit())[:500]
                except Exception as e:
                    log(f"    {r['numer']}: błąd zakresu: {e!r}")
            need = (old is None or old.get("status") != r["status"] or not old.get("dokumenty")
                    or (r["status"].lower().startswith("roz") and not old.get("wynik_pobrany")))
            if not need:
                r["dokumenty"] = old.get("dokumenty", [])
                r["_docs_raw"] = None
            else:
                try:
                    r["_docs_raw"] = _fetch_docs(page, base, r)
                except Exception as e:
                    log(f"    {r['numer']}: błąd dokumentów: {e!r}")
                    r["_docs_raw"] = None
                    r["dokumenty"] = (old or {}).get("dokumenty", [])
            results.append(r)
    return results


def _fetch_docs(page, base, r):
    if not r["_zal"]:
        return []
    zh = page.evaluate(GET_JS, [base + r["_zal"].replace("../pst/", ""), False])
    zs = BeautifulSoup(zh, "html.parser")
    docs = []
    for tr in zs.select("table.table-dynamic tbody tr"):
        tds = tr.find_all("td")
        a = tr.find("a", href=re.compile("getzal"))
        if not a or len(tds) < 3:
            continue
        label = norm(tds[2].get_text(" ")).replace("Pokaż załączniki do pobrania", "").strip()
        data_akt = norm(tds[1].get_text())
        # kreator pobierania: strona z listą plików (radio) i przyciskiem „Dalej”
        page.goto(base + a["href"].replace("../pst/", ""), wait_until="networkidle", timeout=90000)
        radios = page.locator("input[name='FFFRXX@list']")
        nrad = max(radios.count(), 1)
        for i in range(nrad):
            if radios.count():
                radios.nth(i).check()
                fname = norm(page.locator(f"label[for='FFFRXX@list{i}']").first.inner_text()) if page.locator(f"label[for='FFFRXX@list{i}']").count() else ""
            else:
                fname = ""
            got = None
            for _ in range(3):
                try:
                    with page.expect_download(timeout=60000) as dl:
                        btn = page.locator("input[name='BUTX_NEXT'], input[value^='Pobierz'], input[value^='Dalej']").first
                        btn.click()
                    d = dl.value
                    got = (d.path(), d.suggested_filename)
                    break
                except Exception:
                    # kolejny krok kreatora (np. generowanie dokumentu) – spróbuj jeszcze raz
                    page.wait_for_timeout(2000)
            if got:
                data = open(got[0], "rb").read()
                docs.append({"nazwa": f"{label} ({data_akt})" + (f" {i+1}" if nrad > 1 else ""),
                             "b64": base64.b64encode(data).decode(), "filename": got[1] or fname})
            if radios.count() and i + 1 < nrad:
                page.goto(base + a["href"].replace("../pst/", ""), wait_until="networkidle", timeout=90000)
    return docs
