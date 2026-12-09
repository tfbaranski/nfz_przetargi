"""Przypisanie numeru programu lekowego (B.xx) do postępowania NFZ.

NFZ publikuje tylko nazwy. Kolejność dopasowania:
1. kod zakresu świadczeń (03.0000.xxx.02) w numerze postępowania,
2. kod zakresu w tekście dokumentów postępowania (jeśli jeden),
3. ręczne przypisanie z data/slowniki/mapowanie_reczne.json,
4. dopasowanie nazwy do nazw programów (difflib, próg 0.82).
Słownik programów: data/slowniki/programy_lekowe.json (z przeglądarki programylekowe.info.pl).
"""
import difflib, json, re, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SL = ROOT / "data" / "slowniki"
KOD_RE = re.compile(r"03\.0000\.\d{3}\.\d{2}")
SRC_URL = "https://raw.githubusercontent.com/tfbaranski/przegladarka-programow-lekowych/main/przegladarka/data/index.json"


def _n(s):
    s = unicodedata.normalize("NFKD", (s or "").upper())
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("Ł", "L")
    s = re.sub(r"\(ICD.*?\)", " ", s)
    s = re.sub(r"^(PROGRAM\w*\s+LEKOW\w*\s*[-–:]?\s*)", "", s)
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


class Programs:
    def __init__(self):
        d = json.loads((SL / "programy_lekowe.json").read_text(encoding="utf-8"))
        self.list = d["programy"]
        self.by_kod = {p["kod"]: p for p in self.list if p.get("kod")}
        self.by_code = {p["code"]: p for p in self.list}
        self.names = {}
        for p in self.list:
            for nm in (p.get("name"), p.get("title")):
                if nm:
                    self.names[_n(nm)] = p
        m = SL / "mapowanie_reczne.json"
        self.manual = {_n(k): v for k, v in json.loads(m.read_text(encoding="utf-8")).get("przypisania", {}).items()} if m.exists() else {}

    def match(self, rec, doc_texts=()):
        """Zwraca (program|None, metoda)."""
        for k in KOD_RE.findall(rec.get("numer", "")):
            if k in self.by_kod:
                return self.by_kod[k], "kod w numerze"
        kods = set()
        for t in doc_texts:
            kods |= {k for k in KOD_RE.findall(t or "") if k in self.by_kod}
        if len(kods) == 1:
            return self.by_kod[kods.pop()], "kod w dokumencie"
        name = _n(rec.get("program") or rec.get("opis") or "")
        if not name:
            return None, "brak nazwy"
        if name in self.manual and self.manual[name] in self.by_code:
            return self.by_code[self.manual[name]], "ręcznie"
        if name in self.names:
            return self.names[name], "nazwa"
        best = difflib.get_close_matches(name, self.names.keys(), n=1, cutoff=0.82)
        if best:
            return self.names[best[0]], "nazwa (podobna)"
        return None, "nie dopasowano"


def annotate(rec, progs, doc_texts=()):
    p, how = progs.match(rec, doc_texts)
    if p:
        rec["program_nr"], rec["program_kod_nfz"], rec["program_nazwa_mz"] = p["code"], p["kod"], p["name"]
        if not rec.get("program"):
            rec["program"] = p["name"].upper()
    else:
        for k in ("program_nr", "program_kod_nfz", "program_nazwa_mz"):
            rec.pop(k, None)
    rec["program_dopasowanie"] = how
    return p


def refresh_dictionary():
    """Odświeża słownik z przeglądarki programów (przy błędzie zostaje poprzedni)."""
    import urllib.request
    try:
        with urllib.request.urlopen(SRC_URL, timeout=60) as r:
            d = json.load(r)
        out = {"zrodlo": "programylekowe.info.pl/przegladarka (repo tfbaranski/przegladarka-programow-lekowych)", "stan": d.get("meta"),
               "programy": [{k: p.get(k) for k in ("code", "name", "title", "kod", "icd", "cat")} for p in d["programs"]]}
        if len(out["programy"]) > 50:
            (SL / "programy_lekowe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            return True
    except Exception as e:
        print("Słownik programów: nie odświeżono:", e)
    return False


def doc_texts(rec):
    out = []
    for d in rec.get("dokumenty", []):
        p = (ROOT / "docs" / d["plik"]).with_suffix(".txt")
        if p.exists():
            out.append(p.read_text(encoding="utf-8", errors="ignore"))
    return out


def annotate_all():
    """Przypisuje numery we wszystkich data/ow/*.json i zapisuje listę niedopasowanych."""
    progs = Programs()
    unmatched = []
    for f in sorted((ROOT / "data" / "ow").glob("OW*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in d.get("records", []):
            if not annotate(r, progs, doc_texts(r)):
                unmatched.append({"ow": d["ow"], "numer": r["numer"], "program": r.get("program", ""), "powod": r["program_dopasowanie"]})
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    (SL / "niedopasowane.json").write_text(json.dumps(unmatched, ensure_ascii=False, indent=1), encoding="utf-8")
    return unmatched


if __name__ == "__main__":
    import sys
    if "--refresh" in sys.argv:
        refresh_dictionary()
    u = annotate_all()
    print(f"Niedopasowane: {len(u)}")
    for x in u[:40]:
        print(" ", x)
