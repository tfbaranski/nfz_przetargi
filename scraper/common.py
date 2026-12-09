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
