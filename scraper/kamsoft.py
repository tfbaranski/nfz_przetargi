"""Adapter portalu Kamsoft „Portal Publiczny” (CLO_WO, ASP.NET WebForms)."""
import re, time
DEADLINE = [float("inf")]
from bs4 import BeautifulSoup
from common import norm, LEK_RE

# Wysyła formularz bieżącej strony (lub HTML przekazanego w `html`) z podanym __EVENTTARGET.
POSTBACK_JS = r"""
async ([target, html, action]) => {
  let form;
  if (html) { const d = new DOMParser().parseFromString(html, 'text/html'); form = d.forms[0]; }
  else { form = document.forms[0]; }
  const fd = new FormData(form);
  fd.set('__EVENTTARGET', target); fd.set('__EVENTARGUMENT', '');
  for (const k of [...fd.keys()]) if (/btnSearch|btnClear|BtnZapisz/.test(k)) fd.delete(k);
  const url = new URL(action || form.getAttribute('action'), location.href).href;
  const r = await fetch(url, {method: 'POST', body: new URLSearchParams(fd)});
  const ct = r.headers.get('content-type') || '';
  const cd = r.headers.get('content-disposition') || '';
  const buf = new Uint8Array(await r.arrayBuffer());
  if (ct.includes('text/html')) return {status: r.status, url: r.url, ct, cd, html: new TextDecoder('utf-8').decode(buf)};
  let bin = ''; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return {status: r.status, url: r.url, ct, cd, b64: btoa(bin)};
}
"""


def _wait(page):
    page.wait_for_load_state("networkidle", timeout=90000)


def _parse_rows(html):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for a in soup.select("a[id*=lbNumer]"):
        tr = a.find_parent("tr")
        tds = tr.find_all("td", recursive=False)
        m = re.search(r"__doPostBack\('([^']+)'", a.get("href", ""))
        cells = [norm(td.get_text(" ")) for td in tds]
        rows.append({
            "numer": norm(a.get_text()),
            "status": cells[1] if len(cells) > 1 else "",
            "opis": cells[2] if len(cells) > 2 else "",
            "przedmiot": cells[3] if len(cells) > 3 else "",
            "obszar": cells[4] if len(cells) > 4 else "",
            "okres": cells[-1] if cells else "",
            "_target": m.group(1) if m else None,
        })
    total = re.search(r"Liczba znalezionych postępowań spełniających kryteria:\s*(\d+)", soup.get_text(" "))
    return rows, int(total.group(1)) if total else None


def _pager_targets(html):
    # zwraca {numer_strony: (target, argument)}
    out = {}
    for m in re.finditer(r"__doPostBack\(&#39;([^&]+)&#39;,&#39;Page\$(\d+)&#39;\)|__doPostBack\('([^']+)','Page\$(\d+)'\)", html):
        target = m.group(1) or m.group(3)
        n = int(m.group(2) or m.group(4))
        out[n] = target
    return out


def scrape(page, portal, years, known, log):
    """Zwraca listę rekordów programów lekowych dla podanych lat. `known` = {numer: rekord} z poprzedniego przebiegu."""
    base = portal["url"].rstrip("/") + "/"
    results = []
    for year in years:
        page.goto(base + "Main.aspx", wait_until="networkidle", timeout=90000)
        link = page.locator(f"a[href*='lbtnPostepowania_{year}']")
        if link.count() == 0:
            log(f"  {year}: brak informatora na ten rok")
            continue
        link.first.click()
        _wait(page)
        sel = page.locator("select[name$='ddlTypUmowy']")
        values = sel.locator("option").evaluate_all(
            "os => os.map(o => [o.value, o.textContent])")
        lek = [v for v, t in values if "PROGRAMY LEKOWE" in t.upper()]
        if not lek:
            log(f"  {year}: brak typu umowy PROGRAMY LEKOWE w filtrze")
            continue
        sel.select_option(lek[0])
        page.locator("input[name$='btnSearch']").click()
        _wait(page)
        html = page.content()
        rows, total = _parse_rows(html)
        pageno = 1
        all_rows = list(rows)
        while True:
            targets = _pager_targets(html)
            nxt = pageno + 1
            if nxt not in targets:
                break
            first = page.locator("a[id*=lbNumer]").first.inner_text()
            page.evaluate(f"__doPostBack('{targets[nxt]}','Page${nxt}')")
            # siatka jest w UpdatePanel (AJAX) – czekamy, aż zmieni się pierwszy wiersz
            page.wait_for_function(
                "f => { const a = document.querySelector('a[id*=lbNumer]'); return a && a.textContent.trim() !== f; }",
                arg=first.strip(), timeout=60000)
            _wait(page)
            html = page.content()
            rows, _ = _parse_rows(html)
            if not rows:
                break
            all_rows += rows
            pageno = nxt
        uniq = {}
        for r in all_rows:
            uniq.setdefault(r["numer"], r)
        all_rows = [r for r in uniq.values() if LEK_RE.search(r["numer"] + " " + r["opis"] + " " + r["przedmiot"])]
        log(f"  {year}: {len(all_rows)} postępowań (portal podaje {total}), stron {pageno}")
        # szczegóły (dokumenty) – tylko dla nowych lub zmienionych postępowań
        for r in all_rows:
            r["rok"] = year
            old = known.get(r["numer"])
            if time.time() > DEADLINE[0]:
                need = False
            else:
                need = None
            need = need if need is False else (old is None or old.get("status") != r["status"] or not old.get("dokumenty")
                    or (r["status"].lower().startswith("rozstrzyg") and not old.get("wynik_pobrany")))
            if not need:
                r["dokumenty"] = (old or {}).get("dokumenty", [])
                r["_docs_raw"] = None
                results.append(r)
                continue
            try:
                log(f"    dokumenty: {r['numer']} ({r['status']})")
                r["_docs_raw"] = _fetch_docs(page, r)
            except Exception as e:
                log(f"    {r['numer']}: błąd pobierania dokumentów: {e!r}")
                r["_docs_raw"] = None
                r["dokumenty"] = (old or {}).get("dokumenty", [])
            results.append(r)
    return results


def _fetch_docs(page, row):
    """Otwiera stronę dokumentów postępowania (postback z listy) i pobiera wszystkie pliki."""
    res = page.evaluate(POSTBACK_JS, [row["_target"], None, None])
    html = res.get("html") or ""
    if "Dokumenty" not in res.get("url", "") and "lbtn" not in html:
        raise RuntimeError(f"nie otwarto strony dokumentów ({res.get('url')})")
    soup = BeautifulSoup(html, "html.parser")
    docs = []
    for a in soup.select("a[id^=ContentPlaceHolder1_lbtn]"):
        m = re.search(r"__doPostBack\('([^']+)'", a.get("href", ""))
        if not m:
            continue
        label = norm(a.get_text()).strip('"„”')
        f = page.evaluate(POSTBACK_JS, [m.group(1), html, res["url"]])
        if f.get("b64"):
            fn = re.search(r'filename="?([^";]+)', f.get("cd", ""))
            docs.append({"nazwa": label, "b64": f["b64"], "filename": fn.group(1) if fn else ""})
    return docs
