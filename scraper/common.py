"""Wspólne narzędzia: zapis plików, ekstrakcja tekstu, wykrywanie zwycięzców."""
import base64, hashlib, io, json, pathlib, re, unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs" / "pliki"   # pliki publikowane razem z dashboardem (GitHub Pages)

LEK_RE = re.compile(r"PROGRAM\w*\s+LEKOW|/03/5/", re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def slug(s: str, maxlen: int = 80) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s[:maxlen] or "plik"


def load_json(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: pathlib.Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False), encoding="utf-8")


def guess_ext(data: bytes, name: str = "") -> str:
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:5] == b"{\\rtf":
        return "rtf"
    if data[:2] == b"PK":
        return "docx" if name.lower().endswith(".docx") else "zip"
    m = re.search(r"\.([A-Za-z0-9]{2,4})$", name or "")
    return (m.group(1).lower() if m else "bin")


def save_doc(ow: str, numer: str, label: str, data: bytes, filename: str = "") -> dict:
    ext = guess_ext(data, filename)
    folder = DOCS / f"OW{ow}" / slug(numer, 60)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug(label, 60)}.{ext}"
    path.write_bytes(data)
    text = extract_text(data, ext)
    if text:
        path.with_suffix(".txt").write_text(text, encoding="utf-8")
    return {"nazwa": label, "plik": str(path.relative_to(ROOT / "docs")).replace("\\", "/"),
            "sha1": hashlib.sha1(data).hexdigest(), "rozmiar": len(data), "typ": ext}


def extract_text(data: bytes, ext: str) -> str:
    try:
        if ext == "pdf":
            import pdfplumber
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                return "\n".join((p.extract_text() or "") for p in pdf.pages)
        if ext == "rtf":
            from striprtf.striprtf import rtf_to_text
            raw = data.decode("cp1250", errors="ignore")
            return rtf_to_text(raw, errors="ignore")
        if ext == "docx":
            import docx
            return "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    except Exception as e:  # nie przerywamy przebiegu przez jeden plik
        return f"[błąd odczytu: {e!r}]"
    return ""


ENTITY_RE = re.compile(
    r"(SZPITAL|SAMODZIELN\w* PUBLICZN\w*|SP ZOZ|SPZOZ|ZESP[ÓO]Ł OPIEKI|CENTRUM|INSTYTUT|UNIWERSYTECK|KLINIK|"
    r"SP[ÓO]ŁKA|SP\. Z O\.O\.|S\.A\.|SZPITALE|WOJEW[ÓO]DZKI|OŚRODEK|OSRODEK|ZAKŁAD|PRZYCHODNIA|MEDICAL|MED\b)",
    re.I)


def winners_from_pdf(data: bytes) -> list:
    """Kolumna „Nazwa oferenta” z tabeli w PDF rozstrzygnięcia (Kamsoft)."""
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pg in pdf.pages:
            for tb in pg.extract_tables() or []:
                hdr_i, col = None, None
                for i, row in enumerate(tb[:4]):
                    for j, c in enumerate(row or []):
                        if c and re.search(r"Nazwa\s+(oferenta|świadczeniodawcy)", c, re.I):
                            hdr_i, col = i, j
                if col is None:
                    continue
                for row in tb[hdr_i + 1:]:
                    v = norm((row[col] if col < len(row) else "") or "")
                    if v and v not in out and not re.match(r"^\d+$", v):
                        out.append(v)
    return out


def result_block(text: str) -> str:
    """Fragment tekstu z listą wybranych oferentów (między „wybrano” a „KOMISJA”/„Pouczenie”)."""
    m = re.search(r"(wybran\w*.{0,60}?oferent\w*:?)(.*?)(KOMISJA|Pouczenie|Data umieszczenia|$)", text or "", re.S | re.I)
    if not m:
        m = re.search(r"(uniewa[żz]ni\w*.*?)(Pouczenie|KOMISJA|$)", text or "", re.S | re.I)
        return norm(m.group(1))[:1500] if m else ""
    return norm(m.group(2))[:3000]


def winners_from_table_text(text: str) -> list:
    """Tabela „LP |Nazwa oferenta |...” z RTF: wiersze zaczynające się od „N|nazwa|”."""
    m = re.search(r"wybran\w*.{0,60}?oferent\w*:?(.*?)(KOMISJA|Pouczenie|Data umieszczenia|$)", text or "", re.S | re.I)
    if not m:
        return []
    out = []
    for mm in re.finditer(r"^\s*\d+\s*\|\s*([^|\n]+?)\s*\|", m.group(1), re.M):
        n = norm(mm.group(1))
        if n and n not in out:
            out.append(n)
    return out


def program_from_text(text: str) -> str:
    """Nazwa zakresu z ogłoszenia (RTF/PDF): „zakres podstawowy:|PROGRAM LEKOWY - ...|”."""
    m = re.search(r"zakres\w*\s+podstawow\w*\s*:?\s*\|?\s*([^|\n]+)", text or "", re.I)
    return norm(m.group(1)) if m else ""


def find_winners(text: str) -> list:
    """Heurystyka: wiersze z nazwami podmiotów leczniczych w dokumencie rozstrzygnięcia."""
    if not text:
        return []
    out = []
    for line in text.splitlines():
        l = norm(line)
        if 8 <= len(l) <= 250 and ENTITY_RE.search(l) and not re.search(
                r"NARODOW\w* FUNDUSZ|ODDZIA[ŁL] WOJEW|DYREKTOR|ustaw|zarządzeni|komisj", l, re.I):
            if l not in out:
                out.append(l)
    return out[:30]


def b64(s: str) -> bytes:
    return base64.b64decode(s)
