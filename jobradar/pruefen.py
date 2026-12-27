"""Ist die Anzeige noch online, und an welche Adresse geht die Bewerbung?"""
import base64
import html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import groupby
from urllib.parse import urljoin, urlsplit

import requests

from . import __version__
from .modell import normal, ohne_html
from .quellen import BA, Arbeitsagentur, QuellenFehler, Sitemapquelle
from .versand import GEEIGNET, UNGEEIGNET, adresse_finden, adressen

KOPF = {"User-Agent": f"Mozilla/5.0 (compatible; Jobradar/{__version__})", "Accept-Language": "de,en;q=0.5"}
NICHT_ABRUFEN = ("linkedin.", "indeed.", "stepstone.", "xing.")  # deren Bedingungen schließen das aus
PORTALE = re.compile(r"(?:^|\.)(?:arbeitsagentur|oberfrankenjobs|remotely|remotive|jobicy|arbeitnow|adzuna|linkedin|indeed|stepstone|xing|"
                     r"yourfirm|stellenanzeigen|joboo|meinestadt|kimeta|jobware|monster|google|facebook|instagram|youtube|example|"
                     r"heyjobs|jobblitz|jobvector|kalaydo|finest-jobs|get-in-it|persy|interamt|empfehlungsbund|softgarden|personio|"
                     r"onlyfy|kununu|w3|schema|sentry|email|cloudflare)\.", re.I)
BESETZT = re.compile(r"\b(?:dies[ere]s?|die|der|das|this|the)\s+(?:stelle|stellenangebot|stellenanzeige|anzeige|position|job|vakanz|ausschreibung)\b[^.!?\n]{0,60}"
                     r"(?:nicht (?:mehr|länger) (?:verfügbar|online|aktiv|vakant|ausgeschrieben|zu besetzen)|(?:bereits|schon) (?:besetzt|vergeben)|"
                     r"abgelaufen|deaktiviert)|\bjob\b[^.!?\n]{0,40}(?:no longer (?:available|active)|has (?:expired|been filled))", re.I)
RECHTSFORM = {"gmbh", "ag", "kg", "co", "se", "ug", "mbh", "ev", "e", "v", "ohg", "gbr", "kgaa", "ek", "k", "ggmbh", "inc", "ltd", "llc", "partg",
              "stiftung", "haftungsbeschraenkt", "und", "der", "die", "das", "fuer", "of", "the", "i", "g", "h", "c", "o", "d"}
ALLGEMEIN = {"gruppe", "group", "holding", "deutschland", "germany", "international", "service", "services", "personal",
             "personaldienstleistungen", "personaldienstleistung", "personalservice", "zeitarbeit", "gesellschaft", "niederlassung", "solutions",
             "consulting", "logistik", "technik", "systeme", "systems", "stadt", "landkreis", "verwaltung", "software", "digital", "media", "partner"}
WEGE = (("karriere", r"karriere|career|job|stellen|bewerb|arbeiten-bei"), ("kontakt", r"kontakt|contact|ansprechpartner"),
        ("impressum", r"impressum|imprint"))
BEHOERDE = {"stadt", "landkreis", "gemeinde", "markt", "kreis", "verwaltung", "landratsamt", "bezirk"}
FREMDPOST = re.compile(r"@(?:t-online|gmx|web|gmail|outlook|freenet|arcor|googlemail|hotmail)\.", re.I)
JE_LAUF = {"Arbeitsagentur": 300, "oberfrankenJOBS": 12}


def _seite(url: str, sekunden: float = 10):
    """(Code, Text, Adresse nach Weiterleitungen); Code 0 heißt: keine Aussage möglich."""
    teile = urlsplit(url)
    wirt = teile.hostname or ""
    if teile.scheme not in ("http", "https") or "." not in wirt or re.fullmatch(r"[\d.]+|.*:.*|.*\.(?:local|internal|lan)", wirt) \
            or any(n in f"{wirt}." for n in NICHT_ABRUFEN):
        return 0, "", url
    ende = time.monotonic() + sekunden
    try:
        with requests.get(url, headers=KOPF, timeout=(6, sekunden), stream=True) as a:
            roh = b""
            if "html" in a.headers.get("content-type", "html"):
                for stueck in a.iter_content(65536):
                    roh += stueck
                    if len(roh) > 3_000_000 or time.monotonic() > ende:
                        break
            zeichen = a.encoding if a.encoding and a.encoding.lower() != "iso-8859-1" else "utf-8"
            return a.status_code, roh.decode(zeichen, "replace"), a.url
    except (requests.RequestException, LookupError, UnicodeError, ValueError):
        return 0, "", url


def _anzeige(seite: str) -> dict:
    try:
        return Sitemapquelle._jobposting(seite)
    except QuellenFehler:
        return {}


def _seite_online(s, nur_text: bool = False) -> bool | None:
    """nur_text: das Ablaufdatum in den Seitendaten nicht werten, es ist oft falsch gepflegt."""
    code, seite, _ = _seite(s["url"])
    if code in (404, 410):
        return False
    if code != 200:
        return None  # gesperrt, überlastet oder kein Netz
    daten, text = _anzeige(seite), ohne_html(seite)
    bis = str(daten.get("validThrough") or "")[:10]
    if re.fullmatch(r"\d{4}-\d\d-\d\d", bis) and not nur_text:
        return bis >= date.today().isoformat()
    if BESETZT.search(text):
        return False
    titel = normal(re.sub(r"\([^)]*\)", " ", s["titel"]))
    return True if daten or (titel and titel in normal(text)) else None


def online(s) -> bool | None:
    """False nur bei eindeutiger Auskunft, None heißt: nicht feststellbar."""
    if s["quelle"] != "Arbeitsagentur":
        return _seite_online(s) if s["url"] else None
    code = base64.b64encode(s["quelle_id"].encode()).decode()
    try:
        a = requests.get(f"{BA}/pc/v4/jobdetails/{code}", headers={**KOPF, **Arbeitsagentur.kopf}, timeout=15)
    except requests.RequestException:
        return None
    if a.status_code == 404 and "NICHT_GEFUNDEN" in a.text:
        return False
    if a.status_code != 200:
        return None
    # Die Agentur zeigt übernommene Anzeigen oft weiter, wenn sie beim Portal der Firma schon weg sind.
    fremd = s["url"] and "arbeitsagentur.de" not in s["url"]
    return not (fremd and _seite_online(s, nur_text=True) is False)


# Mailadresse --------------------------------------------------------------
def _kern(firma: str) -> list:
    return [w for w in normal(firma).split() if w not in RECHTSFORM]


def gehoert(wirt: str, firma: str, ort: str = "") -> bool:
    """Passt die Domain zum Firmennamen? „jobs.muster-bau.de“ gehört zu „Muster Bau GmbH“."""
    teile = wirt.lower().removeprefix("www.").split(".")
    name = re.sub(r"[^a-z0-9]", "", teile[-2]) if len(teile) > 1 else ""
    worte = _kern(firma)
    ganz = "".join(worte)
    if len(name) < 3 or not worte:
        return False
    if BEHOERDE & set(worte):  # „leer.de“ ist die Stadt, nicht der Landkreis
        return ganz in name
    if name in normal(ort).split():
        return name == ganz
    if name == ganz or (len(name) >= 5 and name in ganz and name not in ALLGEMEIN) or (len(ganz) >= 5 and ganz in name):
        return True
    return any(len(w) >= 4 and w not in ALLGEMEIN and w not in normal(ort).split() and w in name for w in worte[:2])


def _wirt(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _kandidaten(s, daten: dict) -> list:
    """Mögliche Firmenseiten: erst genannte, dann aus dem Namen gebildete. (Adresse, genannt)"""
    firma, genannt = s["firma"], []
    arbeitgeber = daten.get("hiringOrganization")
    if isinstance(arbeitgeber, dict):
        for u in (arbeitgeber.get("sameAs"), arbeitgeber.get("url")):
            for u in u if isinstance(u, list) else [u]:
                if isinstance(u, str) and u.startswith("http") and not PORTALE.search(_wirt(u)):
                    genannt.append(_wirt(u))
    if gehoert(_wirt(s["url"]), firma, s["ort"]):
        genannt.append(_wirt(s["url"]))
    for w in re.findall(r"(?<![@\w.-])(?:https?://)?((?:[\w-]+\.)+(?:de|com|net|org|eu|bayern|info|ag|io|group|jobs))\b", s["beschreibung"], re.I):
        if not PORTALE.search(w) and gehoert(w, firma, s["ort"]):
            genannt.append(w.lower().removeprefix("www."))
    worte = _kern(firma)
    wichtig = [] if BEHOERDE & set(worte) else [w for w in worte if w not in ALLGEMEIN]
    namen = [t(x) for x in (worte, worte[:3], normal(firma).split()[:2], wichtig, worte[:2]) if x for t in ("-".join, "".join)]
    geraten = [f"{n}.de" for n in dict.fromkeys(namen) if 3 <= len(n) <= 40][:7]
    return [(w, True) for w in dict.fromkeys(genannt)][:3] + [(w, False) for w in geraten if w not in genannt]


def _ist_firma(seite: str, s) -> bool:
    """Eine aus dem Namen gebildete Adresse zählt nur, wenn die Seite Namen und Rechtsform oder Ort der Firma nennt."""
    text = f" {normal(ohne_html(seite))} "
    worte = _kern(s["firma"])
    if not worte or not all(f" {w} " in text for w in worte):
        return False
    ort = normal(re.split(r"[,(/]", s["ort"])[0])
    voll = normal(s["firma"])
    return f" {voll} " in text or bool(len(ort) > 2 and f" {ort} " in text)


def _werten(funde, wirt: str, s, frei: bool) -> list:
    """(Rang, Adresse): Bewerbungsadressen vor allgemeinen, fremde Domains gar nicht."""
    erg = []
    for m in funde:
        d = m.split("@")[1].lower()
        if UNGEEIGNET.search(m) or PORTALE.search(d):
            continue
        eigen = d == wirt or d.endswith("." + wirt) or wirt.endswith("." + d) or gehoert(d, s["firma"], s["ort"])
        if eigen or (frei and FREMDPOST.search(m)):
            rang = 0 if GEEIGNET.search(m.split("@")[0]) else 1 if re.match(r"(?:info|kontakt|mail|office|zentrale|post|service)@", m, re.I) else 2
            erg.append((rang + (0 if eigen else 3), m))
    return erg


def _firmenseite(wirt: str, genannt: bool, s, ende: float) -> tuple:
    code, seite, adresse = 0, "", ""
    for anfang in (f"https://{wirt}/", f"https://www.{wirt}/"):
        code, seite, adresse = _seite(anfang, 6)
        if code == 200:
            break
    if code != 200:
        return "", ""
    wirt = _wirt(adresse)
    ziele = {}
    for ziel, titel in re.findall(r"(?is)<a\b[^>]*href=[\"']([^\"'#]+)[^>]*>(.*?)</a>", seite):
        ziel = urljoin(adresse, html.unescape(ziel.strip()))
        if _wirt(ziel) != wirt and not _wirt(ziel).endswith("." + wirt):
            continue
        for art, muster in WEGE:
            if re.search(muster, f"{urlsplit(ziel).path} {ohne_html(titel)}", re.I):
                ziele.setdefault(art, []).append(ziel)
                break
    seiten = [("", adresse, seite)]
    for art, menge in (("impressum", 1), ("karriere", 2), ("kontakt", 1)):
        for ziel in list(dict.fromkeys(ziele.get(art, [])))[:menge]:
            if time.monotonic() < ende:
                code, inhalt, nach = _seite(ziel, 6)
                if code == 200:
                    seiten.append((art, nach, inhalt))
    if not genannt and not any(_ist_firma(inhalt, s) for _, _, inhalt in seiten):
        return "", ""
    funde = []
    for art, nach, inhalt in seiten:
        for rang, m in _werten(adressen(html.unescape(inhalt)), wirt, s, art in ("impressum", "kontakt")):
            funde.append((rang, art != "karriere", m, nach))
    if not funde:
        return "", ""
    _, _, m, nach = min(funde, key=lambda f: f[:2])
    teile = urlsplit(nach)
    return m, f"{_wirt(nach)}{teile.path.rstrip('/')}"[:90]


def mail_suchen(s, sekunden: float = 40) -> tuple:
    """(Adresse, Fundort), beides leer, wenn nichts Belegtes zu finden ist."""
    ende = time.monotonic() + sekunden
    if m := adresse_finden(s["beschreibung"]):
        return m, "Anzeige"
    daten = {}
    if s["url"] and "arbeitsagentur.de" not in s["url"]:
        code, seite, nach = _seite(s["url"])
        if code == 200:
            daten = _anzeige(seite)
            if m := adresse_finden(ohne_html(html.unescape(str(daten.get("description") or "")))):
                return m, "Anzeige"
            # Portalseiten nennen auch Adressen anderer Firmen, deshalb nur mit passender Domain.
            if funde := _werten([a for a in adressen(html.unescape(seite)) if gehoert(a.split("@")[1], s["firma"], s["ort"])], "-", s, False):
                return min(funde)[1], _wirt(nach)
    if not _kern(s["firma"]):
        return "", ""
    for wirt, genannt in _kandidaten(s, daten):
        if time.monotonic() > ende:
            break
        m, wo = _firmenseite(wirt, genannt, s, ende)
        if m:
            return m, wo
    return "", ""


# Ablauf -------------------------------------------------------------------
def frisch(s, stunden: float = 10) -> bool:
    return bool(s["geprueft"]) and datetime.now() - datetime.fromisoformat(s["geprueft"]) < timedelta(hours=stunden)


def pruefe(speicher, s) -> bool:
    """Eine Stelle prüfen und das Ergebnis speichern. True, wenn sie jetzt neu als offline erkannt wurde."""
    return speicher.online_setzen(s["id"], online(s))


def suche_mail(speicher, s) -> str:
    m, wo = mail_suchen(s)
    speicher.mail_setzen(s["id"], m, wo or "-")
    return m


def durchgang(speicher, mindestnote: int, melde=lambda t: None, sekunden: float = 300) -> list:
    """Nach jeder Suche: offene Stellen prüfen, fehlende Mailadressen suchen. Liefert vorgemerkte, die verschwunden sind."""
    ende, weg, geprueft = time.monotonic() + sekunden, [], 0
    offen = [s for s in speicher.offene(mindestnote) if not frisch(s)]

    def reihe(teil):
        quelle, stellen = teil
        pause = {"oberfrankenJOBS": 10, "remotely.de": 3}.get(quelle, 0.5)
        for n, s in enumerate(stellen[:JE_LAUF.get(quelle, 40)]):
            if time.monotonic() > ende:
                break
            if n:
                time.sleep(pause)
            yield s, pruefe(speicher, s)
    gruppen = [(q, list(g)) for q, g in groupby(sorted(offen, key=lambda s: s["quelle"]), key=lambda s: s["quelle"])]
    agentur = [("Arbeitsagentur", g[n::4]) for q, g in gruppen if q == "Arbeitsagentur" for n in range(4)]
    with ThreadPoolExecutor(8) as pool:
        for ergebnis in pool.map(lambda t: list(reihe(t)), [t for t in agentur if t[1]] + [t for t in gruppen if t[0] != "Arbeitsagentur"]):
            geprueft += len(ergebnis)
            weg += [s for s, neu_weg in ergebnis if neu_weg]
    if geprueft:
        melde(f"Anzeigen geprüft: {geprueft}, davon {len(weg)} nicht mehr online")
    fehlt = [s for s in speicher.offene(mindestnote) if not s["mail_quelle"] and not s["kontakt"]][:60]

    def mail(s):
        return time.monotonic() < ende and bool(suche_mail(speicher, s))
    if fehlt:
        with ThreadPoolExecutor(4) as pool:
            gefunden = sum(pool.map(mail, fehlt))
        melde(f"Mailadressen gesucht: {len(fehlt)}, gefunden {gefunden}")
    return [s for s in weg if s["status"] == "interessant"]
