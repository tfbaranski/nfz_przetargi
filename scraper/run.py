"""Główny przebieg: pobiera postępowania na programy lekowe z wybranych OW i zapisuje dane + zmiany.

Użycie: python scraper/run.py --runner cloud|pl   albo   --ow 05,11
"""
import argparse, datetime as dt, json, re, sys, time, traceback
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

from config import PORTALS, YEARS, UA
from common import DATA, ROOT, load_json, save_json, save_doc, find_winners, winners_from_pdf, winners_from_table_text, program_from_text, result_block, b64, norm
import kamsoft, appubpst

TZ = ZoneInfo("Europe/Warsaw")
LOGF = DATA / "logs" / "ostatni_przebieg.txt"
ADAPTERS = {"kamsoft": kamsoft, "ap-pubpst": appubpst}


def norm_status(s):
    u = (s or "").upper()
    if u.startswith("OGŁ") or u.startswith("OGL"):
        return "Ogłoszone"
    if u.startswith("ROZ"):
        return "Rozstrzygnięte"
    if u.startswith("UNIE"):
        return "Unieważnione"
    if u.startswith("ODW"):
        return "Odwołane"
    return norm(s).capitalize()


def program_name(r):
    t = r.get("opis") or ""
    m = re.search(r"PROGRAM\w*\s+LEKOW\w*\s*[-–:]?\s*(.+)", t, re.I)
    name = m.group(1) if m else re.sub(r"^\(\S+\)\s*-?\s*\S+\s*-?\s*", "", t)
    return norm(name.split(" | ")[0]).rstrip(" -")


def derive_program(rec):
    for d in rec.get("dokumenty", []):
        p = (ROOT / "docs" / d["plik"]).with_suffix(".txt")
        if p.exists():
            name = program_from_text(p.read_text(encoding="utf-8", errors="ignore"))
            if name:
                return program_name({"opis": name}) or name
    return ""


def process_portal(pw_browser, portal, now):
    ow = portal["ow"]
    path = DATA / "ow" / f"OW{ow}.json"
    prev = load_json(path, {"records": []})
    known = {r["numer"]: r for r in prev.get("records", [])}
    logs = []
    def log(s):
        line = f"{dt.datetime.now(TZ):%H:%M:%S} [OW{ow}] {s}"
        logs.append(line); print(line, flush=True)
        LOGF.parent.mkdir(parents=True, exist_ok=True)
        with open(LOGF, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    ctx = pw_browser.new_context(user_agent=UA, locale="pl-PL", accept_downloads=True)
    page = ctx.new_page()
    page.set_default_timeout(45000)
    ok, err = True, None
    ADAPTERS[portal["system"]].DEADLINE[0] = time.time() + 25 * 60   # max 25 min na dokumenty jednego OW
    try:
        rows = ADAPTERS[portal["system"]].scrape(page, portal, YEARS, known, log)
    except Exception as e:
        ok, err, rows = False, f"{e!r}", []
        log("BŁĄD: " + err)
        traceback.print_exc()
    finally:
        ctx.close()

    changes = []
    records = []
    stamp = now.isoformat(timespec="seconds")
    for r in rows:
        r["status"] = norm_status(r["status"])
        old = known.get(r["numer"])
        rec = {k: v for k, v in r.items() if not k.startswith("_")}
        rec["ow"], rec["woj"] = ow, portal["woj"]
        rec["program"] = program_name(rec)
        rec["pierwsze_wykrycie"] = (old or {}).get("pierwsze_wykrycie", stamp)
        rec["ostatnia_zmiana"] = (old or {}).get("ostatnia_zmiana", stamp)
        rec["wynik"] = (old or {}).get("wynik", [])
        rec["wynik_pobrany"] = (old or {}).get("wynik_pobrany", False)
        if r.get("_docs_raw") is not None:
            docs = []
            for d in r["_docs_raw"]:
                try:
                    docs.append(save_doc(ow, r["numer"], d["nazwa"], b64(d["b64"]), d.get("filename", "")))
                except Exception as e:
                    log(f"    zapis dokumentu nieudany: {e!r}")
            rec["dokumenty"] = docs
            res_docs = [d for d in docs if re.search(r"rozstrzyg|wynik|zako[ńn]cz", d["nazwa"], re.I)]
            if res_docs:
                txt = ""
                for d in res_docs:
                    p = (ROOT / "docs" / d["plik"]).with_suffix(".txt")
                    if p.exists():
                        txt += p.read_text(encoding="utf-8") + "\n"
                win = []
                for d in res_docs:
                    if d["typ"] == "pdf":
                        try:
                            win += [w for w in winners_from_pdf((ROOT / "docs" / d["plik"]).read_bytes()) if w not in win]
                        except Exception as e:
                            log(f"    tabela PDF: {e!r}")
                rec["wynik"] = win or winners_from_table_text(txt) or find_winners(result_block(txt))
                rec["wynik_tekst"] = result_block(txt)
                rec["wynik_pobrany"] = True
            old_docs = {d["nazwa"] for d in (old or {}).get("dokumenty", [])}
            for d in docs:
                if old and d["nazwa"] not in old_docs:
                    changes.append({"typ": "nowy dokument", "dokument": d["nazwa"], "plik": d["plik"]})
                    changes[-1].update(numer=rec["numer"], program=rec["program"])
        if r.get("_docs_raw") is None and old:
            for k in ("dokumenty", "wynik_tekst"):
                if k in old and k not in rec:
                    rec[k] = old[k]
        if not rec["wynik"] and rec.get("dokumenty"):
            txt = ""
            for d in rec["dokumenty"]:
                if re.search(r"rozstrzyg|wynik|zako[ńn]cz", d["nazwa"], re.I):
                    p = (ROOT / "docs" / d["plik"]).with_suffix(".txt")
                    if p.exists():
                        txt += p.read_text(encoding="utf-8", errors="ignore") + "\n"
            if txt:
                rec["wynik"] = winners_from_table_text(txt)
        if not rec["program"]:
            rec["program"] = derive_program(rec) or (old or {}).get("program", "")
        if old is None:
            changes.append({"typ": "nowe postępowanie", "numer": rec["numer"], "program": rec["program"], "status": rec["status"]})
        elif old.get("status") != rec["status"]:
            changes.append({"typ": "zmiana statusu", "numer": rec["numer"], "program": rec["program"],
                            "z": old.get("status"), "na": rec["status"]})
        if old is None or old.get("status") != rec["status"] or (r.get("_docs_raw") and old and len(rec.get("dokumenty", [])) != len(old.get("dokumenty", []))):
            rec["ostatnia_zmiana"] = stamp
        records.append(rec)

    if not ok:
        # nie nadpisujemy danych po nieudanym przebiegu – tylko oznaczamy błąd
        prev.update(ok=False, blad=err, ostatnia_proba=stamp)
        save_json(path, prev)
        return ow, False, 0
    # rekordy, które zniknęły z portalu (zostawiamy, oznaczamy)
    seen = {r["numer"] for r in records}
    for numer, old in known.items():
        if numer not in seen and old.get("rok") in YEARS:
            old["niewidoczne_od"] = old.get("niewidoczne_od", stamp)
            records.append(old)
    for c in changes:
        c.update(ow=ow, woj=portal["woj"], czas=stamp)
    out = {"ow": ow, "woj": portal["woj"], "system": portal["system"], "url": portal["url"],
           "ok": True, "blad": None, "aktualizacja": stamp, "ostatnia_proba": stamp,
           "liczba": len(records), "records": sorted(records, key=lambda x: (x.get("rok", 0), x["numer"]), reverse=True)}
    save_json(path, out)
    if changes and prev.get("records"):   # pierwszy przebieg nie generuje „zmian”
        day = now.strftime("%Y-%m-%d")
        cpath = DATA / "changes" / day / f"OW{ow}.json"
        existing = load_json(cpath, [])
        save_json(cpath, existing + changes)
    return ow, True, len(changes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runner")
    ap.add_argument("--ow")
    a = ap.parse_args()
    portals = PORTALS
    if a.runner:
        portals = [p for p in portals if p["runner"] == a.runner]
    if a.ow:
        sel = a.ow.split(",")
        portals = [p for p in portals if p["ow"] in sel]
    now = dt.datetime.now(TZ)
    global LOGF
    LOGF = DATA / "logs" / f"ostatni_przebieg_{a.runner or 'reczny'}.txt"
    LOGF.parent.mkdir(parents=True, exist_ok=True)
    LOGF.write_text(f"Start {now:%Y-%m-%d %H:%M}\n", encoding="utf-8")
    summary = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for p in portals:
            t = time.time()
            ow, ok, nch = process_portal(br, p, now)
            summary.append(f"OW{ow} {p['woj']}: {'OK' if ok else 'BŁĄD'}, zmian {nch}, {time.time()-t:.0f}s")
        br.close()
    print("\n".join(summary))
    with open(LOGF, "a", encoding="utf-8") as fh:
        fh.write("\n".join(summary) + "\n")
    # numery programów (B.xx) wg słownika z przeglądarki programów lekowych
    try:
        import programs
        programs.refresh_dictionary()
        u = programs.annotate_all()
        print(f"Programy bez numeru: {len(u)} (data/slowniki/niedopasowane.json)")
    except Exception as e:
        print("Numery programów: błąd", e)
    # indeks zbiorczy dla dashboardu
    build_index()


def build_index():
    idx = []
    for p in PORTALS:
        d = load_json(DATA / "ow" / f"OW{p['ow']}.json", {})
        idx.append({"ow": p["ow"], "woj": p["woj"], "ok": d.get("ok"), "aktualizacja": d.get("aktualizacja"),
                    "ostatnia_proba": d.get("ostatnia_proba"), "liczba": d.get("liczba", 0), "runner": p["runner"]})
    days = sorted([x.name for x in (DATA / "changes").glob("*") if x.is_dir()], reverse=True)[:60]
    save_json(DATA / "index.json", {"oddzialy": idx, "dni_zmian": days})


if __name__ == "__main__":
    main()
