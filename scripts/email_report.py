"""Raport e-mail o zmianach w postępowaniach na programy lekowe.

Tryby:
  python scripts/email_report.py zmiany     – zmiany od ostatniej wysyłki; gdy ich brak, nic nie wysyła
  (harmonogram w .github/workflows/email.yml: codziennie 7:30 UTC, w poniedziałek tryb tydzien)
  python scripts/email_report.py tydzien    – podsumowanie ostatnich 7 dni (wysyłane zawsze)
Opcje:
  --podglad [KATALOG]  – nie wysyła, zapisuje raport.html i kafelki.png (domyślnie _email)

Wysyłka przez SMTP, ustawienia ze zmiennych środowiskowych (sekrety GitHuba):
  SMTP_HOST, SMTP_PORT (465 = SSL, 587 = STARTTLS), SMTP_USER, SMTP_PASSWORD,
  MAIL_FROM (np. "Programy lekowe <raporty@programylekowe.info.pl>"), MAIL_TO (adresy po przecinku)
Bez SMTP_HOST działa jak --podglad (nic nie wysyła, stanu nie zmienia).
"""
import datetime as dt, functools, html, http.server, json, os, smtplib, ssl, sys, tempfile, threading
from email.message import EmailMessage
from email.utils import make_msgid, formatdate
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_site import build, short  # noqa: E402
import re  # noqa: E402

TZ = ZoneInfo("Europe/Warsaw")
DASH = os.environ.get("DASHBOARD_URL", "https://programylekowe.info.pl/konkursy/")
STATE = ROOT / "data" / "email" / "stan.json"
C = {"ogl": "#b5452f", "roz": "#2f7d4f", "uni": "#6b6b6b", "dok": "#2b5c8a", "ink": "#1d1d1b", "mute": "#6b6b66", "line": "#e4e1da"}
MON = ["", "stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września", "października", "listopada", "grudnia"]


def ts(s):
    return dt.datetime.fromisoformat(s).astimezone(TZ)


def pl_date(d):
    return f"{d.day} {MON[d.month]} {d.year}"


def load_changes(since):
    out = []
    for f in sorted((ROOT / "data" / "changes").glob("*/OW*.json")):
        try:
            items = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out += [c for c in items if c.get("czas") and ts(c["czas"]) > since]
    return out


def classify(changes, recs, progs):
    """Grupuje zmiany: nowe / rozstrzygnięte / unieważnione / inne statusy / nowe dokumenty."""
    by_n = {(r["ow"], r["n"]): r for r in recs}
    groups = {k: [] for k in ("ogl", "roz", "uni", "inne", "dok")}
    seen = set()
    for c in sorted(changes, key=lambda c: c["czas"]):
        r = by_n.get((c.get("ow"), c.get("numer")), {})
        key = r.get("p", "")
        p = progs.get(key, {})
        item = {"ow": c.get("ow", ""), "woj": c.get("woj", ""), "numer": c.get("numer", ""), "key": key,
                "nr": p.get("nr", ""), "nazwa": p.get("nazwa") or (c.get("program") or "Program lekowy").capitalize(),
                "czas": ts(c["czas"]), "dok": c.get("dokument", ""), "w": r.get("w", [])}
        t = c.get("typ")
        if t == "nowe postępowanie":
            g = "ogl"
        elif t == "zmiana statusu":
            na = c.get("na") or ""
            g = "roz" if na.startswith("Roz") else "uni" if na.startswith(("Unie", "Odw")) else "inne"
            item["na"] = na
        else:
            g = "dok"
            # dokument z datą sprzed >14 dni to zaległość dociągnięta przy pierwszym pobraniu, nie nowość
            m = re.search(r"\((\d{4}-\d{2}-\d{2})\)", item["dok"])
            if m and dt.date.fromisoformat(m.group(1)) < (item["czas"] - dt.timedelta(days=14)).date():
                continue
            item["dok"] = short(item["dok"])
        seen_key = (g, item["ow"], item["numer"], item["dok"] if g == "dok" else "")
        if seen_key in seen:
            continue
        seen.add(seen_key)
        groups[g].append(item)
    # nowy dokument w postępowaniu, które już jest w raporcie z innego powodu, nic nie wnosi
    main = {(i["ow"], i["numer"]) for g in ("ogl", "roz", "uni", "inne") for i in groups[g]}
    per = {}
    for i in groups["dok"]:
        k = (i["ow"], i["numer"])
        if k in main:
            continue
        if k in per:
            per[k]["doki"].append(i["dok"])
            per[k]["czas"] = max(per[k]["czas"], i["czas"])
        else:
            per[k] = dict(i, doki=[i["dok"]])
    groups["dok"] = list(per.values())   # jedna pozycja na postępowanie
    return groups


def pl_n(n, one, few, many):
    """Polska odmiana: 1 dokument, 2–4 dokumenty, 5+ dokumentów (12–14 też „many”)."""
    if n == 1:
        return f"{n} {one}"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} {few}"
    return f"{n} {many}"


def week_from_records(data, since):
    """Podsumowanie tygodnia z dat w dokumentach (jak sekcja „Ostatnie 7 dni” na dashboardzie),
    a nie z dziennika zmian – dziennik zbierany jest dopiero od grudnia 2026."""
    start = since.date().isoformat()
    oww = {o["ow"]: o["woj"] for o in data["oddzialy"]}
    groups = {k: [] for k in ("ogl", "roz", "uni", "inne", "dok")}
    for r in data["rekordy"]:
        p = data["programy"].get(r["p"], {})
        base = {"ow": r["ow"], "woj": oww.get(r["ow"], ""), "numer": r["n"], "key": r["p"], "nr": p.get("nr", ""),
                "nazwa": p.get("nazwa", ""), "w": r.get("w", []), "dok": ""}
        if r["dp"] >= start:
            groups["ogl"].append(dict(base, czas=dt.datetime.fromisoformat(r["dp"]).replace(tzinfo=TZ)))
        if r["s"] != "Ogłoszone" and r.get("dzx") and r["dz"] >= start:
            g = "roz" if r["s"].startswith("Roz") else "uni"
            groups[g].append(dict(base, czas=dt.datetime.fromisoformat(r["dz"]).replace(tzinfo=TZ)))
    return groups


def serve_and_shoot(site: Path, png: Path):
    """Zrzut kafelków (nagłówek + .kpis) z lokalnie złożonego dashboardu."""
    from playwright.sync_api import sync_playwright
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=str(site))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            exe = os.environ.get("CHROMIUM_PATH")
            b = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
            pg = b.new_page(viewport={"width": 1000, "height": 900}, device_scale_factor=2)
            pg.goto(f"http://127.0.0.1:{srv.server_port}/index.html", wait_until="networkidle")
            pg.wait_for_selector("#kpis .kpi", timeout=20000)
            pg.evaluate("document.fonts && document.fonts.ready")
            box = pg.evaluate("""() => {const a=document.getElementById('h1').getBoundingClientRect(),
                 b=document.getElementById('kpis').getBoundingClientRect();
                 return {x:Math.min(a.left,b.left)-8,y:a.top-10,w:Math.max(a.right,b.right)-Math.min(a.left,b.left)+16,h:b.bottom-a.top+20}}""")
            pg.screenshot(path=str(png), clip={"x": max(box["x"], 0), "y": max(box["y"], 0), "width": box["w"], "height": box["h"]})
            b.close()
    finally:
        srv.shutdown()


def esc(s):
    return html.escape(str(s or ""))


def link(item):
    return DASH + ("#p=" + quote(item["key"], safe="") if item["key"] else "")


SECTIONS = [("ogl", "Postępowania ogłoszone"), ("roz", "Postępowania rozstrzygnięte"), ("uni", "Postępowania anulowane")]


def by_program(items):
    """{program: {nr, nazwa, key, woj: [(woj, ow, numer)]}} – jedna linia na program, województwa jako lista."""
    out = {}
    for i in items:
        k = i["key"] or i["nazwa"]
        p = out.setdefault(k, {"nr": i["nr"], "nazwa": i["nazwa"], "key": i["key"], "woj": []})
        if (i["ow"], i["numer"]) not in [(w[1], w[2]) for w in p["woj"]]:
            p["woj"].append((i["woj"], i["ow"], i["numer"]))
    num = lambda x: int(re.sub(r"\D", "", x["nr"]) or 9999)
    return sorted(out.values(), key=lambda x: (num(x), x["nazwa"]))


def rec_link(key, numer):
    return DASH + "#p=" + quote(key, safe="") + "&n=" + quote(numer, safe="")


def render(mode, groups, period, data, has_png):
    n_open = sum(1 for r in data["rekordy"] if r["s"] == "Ogłoszone")
    rows = []
    for g, lab in SECTIONS:
        progs = by_program(groups[g])
        col = C[g]
        rows.append(f'<tr><td style="padding:22px 0 6px;font:700 16px Arial,sans-serif;color:{col};border-bottom:2px solid {col}">'
                    f'{lab} <span style="font-weight:400;color:{C["mute"]}">({sum(len(p["woj"]) for p in progs)})</span></td></tr>')
        if not progs:
            rows.append(f'<tr><td style="padding:10px 0;font:14px Arial,sans-serif;color:{C["mute"]}">Brak w tym okresie.</td></tr>')
        for p in progs:
            nr = (f'<span style="display:inline-block;background:#f1eee8;border-radius:4px;padding:1px 6px;margin-right:6px;'
                  f'font:600 13px monospace;color:{C["ink"]}">{esc(p["nr"])}</span>') if p["nr"] else ""
            name = (f'<a href="{esc(DASH + "#p=" + quote(p["key"], safe=""))}" style="color:{C["ink"]};text-decoration:none;font-weight:700">{nr}{esc(p["nazwa"])}</a>'
                    if p["key"] else f'<b>{nr}{esc(p["nazwa"])}</b>')
            woj = " ".join(
                f'<a href="{esc(rec_link(p["key"], n) if p["key"] else DASH)}" style="display:inline-block;margin:4px 4px 0 0;padding:2px 9px;'
                f'border:1px solid {col};border-radius:12px;color:{col};text-decoration:none;font:13px Arial,sans-serif">{esc(w).capitalize()}</a>'
                for w, ow, n in sorted(p["woj"]))
            rows.append(f'<tr><td style="padding:10px 0;border-bottom:1px solid {C["line"]};font:15px/1.4 Arial,sans-serif;color:{C["ink"]}">{name}<br>{woj}</td></tr>')
    head = "Podsumowanie tygodnia" if mode == "tydzien" else "Zmiany w postępowaniach"
    img = (f'<tr><td style="padding:26px 0 0;font:600 12px Arial,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:{C["mute"]}">Stan na dashboardzie</td></tr>'
           f'<tr><td style="padding-top:8px"><a href="{esc(DASH)}"><img src="cid:kafelki" width="600" alt="Podsumowanie z dashboardu – kliknij, aby otworzyć" '
           f'style="display:block;width:100%;max-width:600px;height:auto;border:1px solid {C["line"]};border-radius:8px"></a></td></tr>') if has_png else ""
    return f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;background:#f6f4ef"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f4ef"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#fff;border-radius:10px;padding:0 24px">
<tr><td style="padding:24px 0 4px;font:600 12px Arial,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:{C['mute']}">Konkursy NFZ na programy lekowe</td></tr>
<tr><td style="font:700 22px Arial,sans-serif;color:{C['ink']}">{head}</td></tr>
<tr><td style="padding:4px 0 4px;font:14px Arial,sans-serif;color:{C['mute']}">{esc(period)} · otwartych postępowań teraz: {n_open}</td></tr>
<tr><td style="font:13px Arial,sans-serif;color:{C['mute']}">Kliknij program, aby zobaczyć go we wszystkich województwach, albo województwo, aby otworzyć to postępowanie.</td></tr>
{''.join(rows)}
{img}
<tr><td style="padding:24px 0"><a href="{esc(DASH)}" style="display:inline-block;background:{C['ink']};color:#fff;text-decoration:none;font:600 15px Arial,sans-serif;padding:11px 20px;border-radius:6px">Otwórz dashboard →</a></td></tr>
<tr><td style="padding:0 0 24px;font:12px Arial,sans-serif;color:{C['mute']}">Raport wygenerowany automatycznie z danych portali konkursowych 16 oddziałów NFZ ({esc(data['wygenerowano'][:16].replace('T', ' '))}).</td></tr>
</table></td></tr></table></body></html>"""


def text_version(groups, period):
    lines = [f"Konkursy NFZ na programy lekowe – {period}"]
    for g, lab in SECTIONS:
        lines += ["", lab.upper()]
        progs = by_program(groups[g])
        lines += [f"- {p['nr']} {p['nazwa']}: " + ", ".join(sorted(w[0] for w in p["woj"])) for p in progs] or ["- brak"]
    lines += ["", f"Dashboard: {DASH}"]
    return "\n".join(lines)


def subject(mode, groups, now):
    n = {g: len(groups[g]) for g, _ in SECTIONS}
    s = f"ogłoszone {n['ogl']} · rozstrzygnięte {n['roz']} · anulowane {n['uni']}"
    return f"Konkursy NFZ – tydzień do {now:%d.%m}: {s}" if mode == "tydzien" else f"Konkursy NFZ: {s}"


def send(msg):
    host, port = os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT") or 465)
    ctx = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60)
    else:
        s = smtplib.SMTP(host, port, timeout=60)
        s.starttls(context=ctx)
    with s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(msg)


def main():
    args = sys.argv[1:]
    mode = "tydzien" if "tydzien" in args else "zmiany"
    preview = "--podglad" in args or not os.environ.get("SMTP_HOST")
    outdir = Path(args[args.index("--podglad") + 1]) if "--podglad" in args and args.index("--podglad") + 1 < len(args) else ROOT / "_email"
    now = dt.datetime.now(TZ)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if mode == "tydzien":
        since = now - dt.timedelta(days=7)
        period = f"{pl_date(since)} – {pl_date(now)}"
    else:
        since = ts(state["ostatnia_wysylka"]) if state.get("ostatnia_wysylka") else now - dt.timedelta(days=1)
        period = f"od {since:%d.%m %H:%M} do {now:%d.%m %H:%M}"
    changes = load_changes(since)
    print(f"Tryb {mode}: {len(changes)} zmian od {since:%Y-%m-%d %H:%M}")
    if mode == "zmiany" and not changes:
        print("Brak nowych zmian – e-mail nie jest wysyłany.")
        return

    tmp = Path(tempfile.mkdtemp())
    site = tmp / "site"
    build(site)
    data = json.loads((site / "data.json").read_text(encoding="utf-8"))
    if mode == "tydzien":
        groups = week_from_records(data, since)
    else:
        groups = classify(changes, data["rekordy"], data["programy"])
    if mode == "zmiany" and not any(groups[g] for g, _ in SECTIONS):
        print("Brak ogłoszeń, rozstrzygnięć i anulowań – e-mail nie jest wysyłany.")
        return
    png = tmp / "kafelki.png"
    if "--kafelki" in args:  # zrzut kafelków wyłączony domyślnie (Tomasz 2026-12-10: obrazek nie otwiera się w Chrome)
        try:
            serve_and_shoot(site, png)
        except Exception as e:
            print(f"Zrzut kafelków nieudany: {e!r}")
    has_png = png.exists()
    body = render(mode, groups, period, data, has_png)

    if preview:
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "raport.html").write_text(body.replace("cid:kafelki", "kafelki.png"), encoding="utf-8")
        if has_png:
            (outdir / "kafelki.png").write_bytes(png.read_bytes())
        print(f"Podgląd (bez wysyłki): {outdir / 'raport.html'}\nTemat: {subject(mode, groups, now)}")
        return

    msg = EmailMessage()
    msg["Subject"] = subject(mode, groups, now)
    msg["From"] = os.environ.get("MAIL_FROM") or os.environ["SMTP_USER"]
    to = [a.strip() for a in os.environ["MAIL_TO"].split(",") if a.strip()]
    msg["To"] = ", ".join(to)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=(msg["From"].split("@")[-1].strip("> ") or None))
    msg.set_content(text_version(groups, period))
    msg.add_alternative(body, subtype="html")
    if has_png:
        msg.get_payload()[1].add_related(png.read_bytes(), "image", "png", cid="<kafelki>", filename="kafelki.png")
    send(msg)
    print(f"Wysłano do {len(to)} adresów: {msg['Subject']}")
    # stan zapisujemy też po podsumowaniu tygodnia, żeby wtorkowy mail nie powtarzał zmian
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"ostatnia_wysylka": now.isoformat(timespec="seconds")}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
