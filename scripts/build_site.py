"""Składa stronę dashboardu: site/* + data.json (z data/ow) + pliki dokumentów -> katalog wyjściowy (domyślnie _site)."""
import datetime as dt, json, re, shutil, sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
from config import PORTALS  # noqa: E402

TZ = ZoneInfo("Europe/Warsaw")
CITY = {"01": "Wrocław", "02": "Bydgoszcz", "03": "Lublin", "04": "Zielona Góra", "05": "Łódź", "06": "Kraków", "07": "Warszawa", "08": "Opole",
        "09": "Rzeszów", "10": "Białystok", "11": "Gdańsk", "12": "Katowice", "13": "Kielce", "14": "Olsztyn", "15": "Poznań", "16": "Szczecin"}
RES_RE = re.compile(r"rozstrzyg|uniewa|odwoł|odwol|zako[ńn]cz|wynik", re.I)


def doc_date(d):
    m = re.search(r"\((\d{4}-\d{2}-\d{2})\)", d.get("nazwa", ""))
    if m:
        return m.group(1)
    p = (ROOT / "docs" / d["plik"]).with_suffix(".txt")
    if p.exists():
        t = p.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"Wykona\w*\(a\).{0,80}?(\d{2})\.(\d{2})\.(\d{4})", t)
        if m:
            return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def short(n):
    n = re.sub(r"\s*\(\d{4}-\d{2}-\d{2}\)\s*$", "", n)
    n = re.sub(r"\s+(nr|do postępowania nr|do post\.? nr|post\.? nr)\s+\S+.*$", "", n, flags=re.I)
    n = n.replace("Plik zpo", "Plik ZPO").replace("Ogłoszenie o rozstrzygnięciu post", "Ogłoszenie o rozstrzygnięciu")
    return n.strip() or "Dokument"


def clean_winner(w):
    return re.sub(r",\s*\d{3,}\s*$", "", w).strip()


def nice(s):
    s = (s or "").strip()
    return s[:1] + s[1:].lower() if s.isupper() else s


def build(out: Path, shared=False):
    now = dt.datetime.now(TZ)
    recs, ows, progs = [], [], {}
    for p in PORTALS:
        f = ROOT / "data" / "ow" / f"OW{p['ow']}.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        ows.append({"ow": p["ow"], "woj": p["woj"], "miasto": CITY[p["ow"]], "url": p["url"], "ok": d.get("ok"),
                    "aktualizacja": d.get("aktualizacja"), "proba": d.get("ostatnia_proba"), "liczba": len(d.get("records", [])),
                    "blad": d.get("blad")})
        for r in d.get("records", []):
            nr = r.get("program_nr") or ""
            name = r.get("program_nazwa_mz") or nice(r.get("program") or r.get("opis") or r.get("przedmiot") or "Program lekowy (bez nazwy)")
            key = nr or "x:" + name.lower()
            progs.setdefault(key, {"nr": nr, "nazwa": name, "kod": r.get("program_kod_nfz", "")})
            docs = r.get("dokumenty", [])
            dp = r.get("data_publikacji")
            if not dp:
                og = [x for x in docs if not RES_RE.search(x["nazwa"])]
                dp = next((doc_date(x) for x in og if doc_date(x)), None)
            dz = None
            if r["status"] != "Ogłoszone":
                res = [x for x in docs if RES_RE.search(x["nazwa"])]
                dz = max((doc_date(x) for x in res if doc_date(x)), default=None)
            first = (r.get("pierwsze_wykrycie") or now.isoformat())[:10]
            dp = dp or first
            recs.append({"ow": p["ow"], "p": key, "n": r["numer"], "s": r["status"], "y": r.get("rok"),
                         "dp": dp, "dz": dz or dp, "dzx": bool(dz), "o": r.get("okres", ""), "obszar": r.get("obszar", ""),
                         "tryb": r.get("tryb", ""), "w": [clean_winner(w) for w in r.get("wynik", [])],
                         "d": [{"n": short(x["nazwa"]), "u": x["plik"], "t": x.get("typ", "")} for x in docs],
                         "fw": r.get("pierwsze_wykrycie", "")[:10], "niew": bool(r.get("niewidoczne_od"))})
    data = {"wygenerowano": now.isoformat(timespec="minutes"), "oddzialy": ows, "programy": progs, "rekordy": recs}
    out.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "site").rglob("*"):
        if shared and "assets" in f.relative_to(ROOT / "site").parts:
            continue  # w serwisie programylekowe.info.pl wspólny ../assets/theme.css
        if f.is_file():
            t = out / f.relative_to(ROOT / "site")
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)
    if shared:
        ix = out / "index.html"
        h = ix.read_text(encoding="utf-8").replace('href="assets/theme.css"', 'href="../assets/theme.css"')
        h = h.replace('href="https://programylekowe.info.pl/"', 'href="../"').replace('href="https://programylekowe.info.pl/przegladarka/"', 'href="../przegladarka/"')
        ix.write_text(h, encoding="utf-8")
    summary = {"wygenerowano": data["wygenerowano"], "postepowania": len(recs),
               "otwarte": sum(1 for r in recs if r["s"] == "Ogłoszone"), "oddzialy_ok": sum(1 for o in ows if o["ok"])}
    (out / "meta.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if (ROOT / "docs" / "pliki").exists() and not (out / "pliki").exists():
        shutil.copytree(ROOT / "docs" / "pliki", out / "pliki", ignore=shutil.ignore_patterns("*.txt"))
    print(f"Strona: {len(recs)} postępowań, {len(progs)} programów -> {out}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    build(Path(args[0]) if args else ROOT / "_site", shared="--shared" in sys.argv)
