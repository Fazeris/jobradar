"""Schreibt die Bewerbungsmappe ohne KI: Textbausteine, gefüllt mit wörtlichen Angaben aus dem Lebenslauf."""
import re
from dataclasses import dataclass

from . import mappe
from .bewertung import AUSBILDUNG, BEHOERDE
from .modell import kurztitel, normal
from .postfach import ALLERWELT, firmenkern

ZEIT = re.compile(r"^((?:seit )?(?:\d{2}/)?(?:19|20)\d{2}(?:\s*[–-]\s*(?:(?:\d{2}/)?(?:19|20)\d{2}|heute))?)\s+(\S.*)$")
STRICH = re.compile(r"^[–•▪-]\s+")
BEREICH = re.compile(r"^([A-ZÄÖÜ][\w/-]*(?: und [A-ZÄÖÜ][\w-]*)?)\s+(\S.*)$")
ZITAT = re.compile(r"„([^“”]{25,320})[“”]\s*\n([^\n„]{4,90})")
ERFOLG = re.compile(r"\bTop-?\s?\d|\bPlatz \d|\beiner von\b|\bausgezeichnet", re.I)
PERSON = re.compile(r"(er|erin|agent|agentin|assistent|assistentin|kraft|mann|frau|manager)$", re.I)
UNGEEIGNET = re.compile(r"nicht fortgef|abgebrochen|praktikum", re.I)

# (Suche in der Anzeige, Suche im Lebenslauf, Wort für den Fließtext), beides auf vereinfachtem Text: klein, ae statt ä, ohne Satzzeichen.
# Im Fließtext stehen nur Themen mit eigenem Wort, die übrigen auf der Profilseite.
THEMEN = [
    (r"reklamation\w*|beschwerde\w*", r"reklamation\w*|beschwerde\w*", "Reklamationen"),
    (r"kundenservice|kundenbetreuung|kundensupport|customer (?:service|support|care|success)|kundendienst|kundenkontakt\w*",
     r"kundenservice|kundenbetreuung|customer (?:service|support)|kundenanliegen", "Kundenservice"),
    (r"kundenberatung|kundenanfragen|kundenanliegen|beratung", r"kundenanfragen|kundenanliegen|kundenberatung|produktberatung", "Kundenberatung"),
    (r"telefon(?!$)(?:isch|ie|at|gespraech|service|kontakt|beratung)\w*|inbound|hotline|callcenter|call center", r"telefon\w*|inbound", "Telefonie"),
    (r"first level\w*|1st level\w*|second level\w*|2nd level\w*", r"first und second level|second level", "First- und Second-Level-Support"),
    (r"ticket\w*|crm\w*", r"crm|ticketsysteme?"),
    (r"produktberatung|bedarfsanalyse", r"produktberatung|bedarfsanalyse", "Produktberatung"),
    (r"vertriebsinnendienst|vertrieb\w*|sales|verkauf\w*", r"vertriebsinnendienst|verkauf\w*|top 5 verkaeufer|sales", "Vertrieb"),
    (r"up selling|cross selling|upselling|crossselling", r"up und cross selling|cross selling", "Cross-Selling"),
    (r"angebotserstellung|angebote? erstellen|angebotswesen|angeboten?", r"angebotserstellung", "Angebotserstellung"),
    (r"auftragsabwicklung|auftragsbearbeitung|auftragserfassung|auftragsdaten", r"auftragsabwicklung", "Auftragsabwicklung"),
    (r"dokumentation|dokumentieren", r"dokumentation|dokumentieren", "Dokumentation"),
    (r"datenpflege|stammdaten\w*|datenerfassung|kundendaten", r"datenpflege"),
    (r"sachbearbeitung|backoffice|back office", r"sachbearbeitung|backoffice", "Sachbearbeitung"),
    (r"bueroorganisation|bueroarbeiten|buerotaetigkeiten", r"bueroorganisation"),
    (r"aktenfuehrung|aktenverwaltung|aktenpflege", r"aktenfuehrung", "Aktenführung"),
    (r"fristen\w*", r"fristen\w*", "Fristen"),
    (r"schriftverkehr|korrespondenz", r"schriftverkehr|korrespondenz", "Schriftverkehr"),
    (r"termin(?:vereinbarung\w*|koordination|planung|vergabe|verwaltung|organisation)", r"termin(?:vereinbarung|vermittlung)", "Terminvergabe"),
    (r"kasse\w*|kassier\w*", r"kassentaetigkeit|kasse", "Kasse"),
    (r"empfang\w*|patienten\w*", r"auskunft|patienten\w*", "Auskunft und Empfang"),
    (r"oeffentliche\w* (?:dienst\w*|verwaltung)|verwaltungsaufgaben|behoerd\w*", r"oeffentlicher dienst|serviceeinheit|finanzamt|verwaltung", "öffentliche Verwaltung"),
    (r"zwangsvollstreckung|zivilabteilung|strafsachen|geschaeftsstelle|serviceeinheit\w*", r"serviceeinheit|zwangsvollstreckung", "Arbeit in der Serviceeinheit"),
    (r"ms office\w*|microsoft office|office kenntnisse|office paket|office programme\w*|office anwendungen", r"ms office"),
    (r"excel", r"excel"), (r"word", r"word"), (r"outlook", r"outlook"), (r"powerpoint", r"powerpoint"),
    (r"sap", r"sap"), (r"datev", r"datev"), (r"buchhaltung|rechnungspruefung", r"buchhaltung"),
    (r"englisch\w*|english", r"englisch\w*"), (r"franzoesisch\w*", r"franzoesisch\w*"),
    (r"russisch\w*", r"russisch\w*"), (r"spanisch\w*", r"spanisch\w*"),
    (r"deutschkenntnisse\w*|deutsche\w* sprache|sehr gutes deutsch", r"deutsch"),
    (r"seo|suchmaschinenoptimierung", r"seo"), (r"sea|google ads", r"sea"),
    (r"social media", r"social media"), (r"content\w*|redaktion\w*|erstellung von texten", r"redaktionspanel|texte", "Redaktion"),
    (r"webseiten?|websites?|internetauftritt\w*|webdesign", r"websites?|vereinswebsite|webdesign", "Websites"),
    (r"corporate design|gestaltung|grafiken?|layout", r"corporate design|gestaltung|neugestaltung", "Gestaltung"),
    (r"html", r"html"), (r"css", r"css"), (r"javascript", r"javascript"), (r"typescript", r"typescript"),
    (r"php", r"php"), (r"m?y?sql", r"mysql|sql"), (r"wordpress", r"wordpress"), (r"cms|content management\w*", r"cms"),
    (r"kuenstliche\w* intelligenz|ki tools|chatgpt", r"ki tools"),
    (r"qualitaetssicherung|qualitaetsmanagement", r"qualitaetssicherung", "Qualitätssicherung"),
    (r"schulung\w*|einarbeitung neuer|coaching\w*", r"experts?|coachings", "fachliche Unterstützung von Kollegen"),
    (r"home ?office|remote|mobiles arbeiten|telearbeit", r"homeoffice|telearbeit"),
    (r"schicht\w*|wechselschicht", r"schichtdienst"),
    (r"fuehrerschein\w*|fahrerlaubnis", r"fuehrerschein"),
    (r"kommunikations(?:stark\w*|staerke|faehig\w*|geschick)|kommunikativ\w*", r"kommunikationsverhalten|kommunikationsstaerke"),
    (r"sorgfaeltig\w*|sorgfalt|gewissenhaft\w*|zuverlaessig\w*|strukturierte\w*", r"sorgfaeltig\w*"),
    (r"selbst(?:st)?aendig\w*|eigenverantwortlich\w*|eigenstaendig\w*", r"selbst(?:st)?aendig|eigenstaendig"),
    (r"auffassungsgabe|analytisch\w*|problemloes\w*|analyse", r"analysieren|auffassungsgabe"),
    (r"belastbar\w*|stressresisten\w*", r"belastbarkeit"), (r"eigeninitiative|engagement|motivation", r"eigeninitiative|engagement"),
    (r"serviceorientiert\w*|kundenorientiert\w*|kundenorientierung|dienstleistungsorientiert\w*", r"kommunikationsverhalten|kundenservice"),
    (r"teamfaehig\w*|teamplayer\w*|teamgeist", r"teamfaehigkeit|teamplayer"),
    (r"organisations(?:talent|faehigkeit|geschick|vermoegen)", r"organisationstalent"),
    (r"(?:abgeschlossene\w* )?(?:\w+ )?(?:berufs)?ausbildung", r"abgeschlossene (?:\w+ )?(?:berufs)?ausbildung|gesellenbrief|ihk abschluss"),
    (r"studium|bachelor|hochschulabschluss", r"bachelor|master|diplom"),
]
WEICH = {"kommunikations", "sorgfaeltig", "selbst(", "auffassungsgabe", "belastbar", "eigeninitiative",
         "serviceorientiert", "teamfaehig", "organisations", "home ?office"}
# Berufsfeld: Wort im Titel der Anzeige, Wort im Titel der Station. Gleiches Feld steht im Anschreiben vorn.
FELDER = [(r"marketing|medien|gestalt|design|web|content|social|seo|redakt|cutter|video", r"medien|web|design|marketing"),
          (r"kunden|service|support|customer|call|telefon", r"kunden|service|berater"),
          (r"vertrieb|sales|verkauf|verkaeuf|account", r"vertrieb|verkauf|berater|sales"),
          (r"verwaltung|sekret|buero|sachbearbeit|justiz|akten|schreib|bearbeiter", r"angestellt|sekret|verwaltung|information")]
KEINNAME = {"telefon", "tel", "mobil", "mail", "e-mail", "fax", "oder", "unter", "personal", "personalabteilung", "team"}


@dataclass
class Beleg:
    text: str
    art: int  # 0 Station, 1 Zeugnis, 2 Kenntnis
    station: object = None

    def __post_init__(self):
        self.einfach = normal(self.text)


# Lebenslauf lesen ----------------------------------------------------------
def begriffe(text: str) -> list:
    """An Kommas trennen, aber nicht innerhalb von Klammern."""
    return [t.strip(" .;") for t in re.split(r"[,;]\s*(?![^(]*\))", text) if t.strip(" .;")]


def lebenslauf_lesen(text: str, name: str) -> tuple:
    """(Lebenslauf, Profilabsatz)"""
    fuss = re.compile(rf"^{re.escape(name)}, \w+ \d+$|^\d+$") if name else re.compile(r"^\d+$")
    abschnitte, kopf = [], ""
    for zeile in (" ".join(z.split()) for z in text.splitlines()):
        if not zeile or fuss.match(zeile):
            continue
        if len(zeile) > 4 and zeile == zeile.upper() and re.fullmatch(r"[A-ZÄÖÜ][A-ZÄÖÜß &/,-]+", zeile):
            kopf = zeile
            abschnitte.append((kopf, []))
        elif kopf:
            abschnitte[-1][1].append(zeile)
    cv, profil = mappe.Lebenslauf(abschnitte=[], kenntnisse=[]), ""
    for titel, zeilen in abschnitte:
        schluessel = normal(titel)
        if re.search(r"^(profil|kurzprofil|ueber mich|zusammenfassung)", schluessel):
            profil = " ".join(zeilen)
        elif re.search(r"kenntnis|faehigkeit|kompetenz|skills", schluessel):
            cv.kenntnisse = _kenntnisse(zeilen)
        elif any(ZEIT.match(z) for z in zeilen):
            cv.abschnitte.append(mappe.Abschnitt(titel=titel.capitalize() if " " not in titel else _titel(titel),
                                                 stationen=_stationen(zeilen)))
    return cv, profil


def _titel(titel: str) -> str:
    return " ".join(w.lower() if w in ("UND", "ODER") else w.capitalize() for w in titel.split())


def _stationen(zeilen: list) -> list:
    ergebnis, in_punkt = [], False
    for z in zeilen:
        kopf = ZEIT.match(z)
        if kopf:
            ergebnis.append(mappe.Station(zeitraum=kopf.group(1), titel=kopf.group(2), firma="", punkte=[]))
            in_punkt = False
        elif not ergebnis:
            continue
        elif STRICH.match(z):
            ergebnis[-1].punkte.append(STRICH.sub("", z))
            in_punkt = True
        elif in_punkt:
            ergebnis[-1].punkte[-1] += " " + z
        elif not ergebnis[-1].firma:
            ergebnis[-1].firma = z
        else:
            ergebnis[-1].punkte.append(z)
    return ergebnis


def _bereich(zeile: str):
    return re.match(r"([^:,]{2,40}):\s+(\S.*)$", zeile) or BEREICH.match(zeile)


def _kenntnisse(zeilen: list) -> list:
    bloecke = []
    for z in zeilen:
        weiter = bloecke and (re.search(r"([,;-]|\bund)$", bloecke[-1]) or re.match(r"[a-zäöü(]", z)
                              or not _bereich(z))  # „Success, Telefonie“: Rest einer umbrochenen Aufzählung
        if weiter:
            bloecke[-1] += " " + z
        else:
            bloecke.append(z)
    ergebnis = []
    for b in bloecke:
        t = _bereich(b)
        if t:
            ergebnis.append(mappe.Kenntnis(bereich=t.group(1), begriffe=begriffe(t.group(2))))
    return ergebnis


def als_text(cv, profil: str) -> str:
    """Lebenslauf zum Bearbeiten, lässt sich mit lebenslauf_lesen wieder einlesen."""
    teile = [f"PROFIL\n{profil}"] if profil else []
    for a in cv.abschnitte:
        teile.append("\n\n".join([a.titel.upper(), *("\n".join([f"{s.zeitraum} {s.titel}", s.firma, *(f"– {p}" for p in s.punkte)])
                                                      for s in a.stationen)]))
    if cv.kenntnisse:
        teile.append("\n".join(["KENNTNISSE", *(f"{k.bereich}: {', '.join(k.begriffe)}" for k in cv.kenntnisse)]))
    return "\n\n\n".join(teile)


# Stationen auswählen -------------------------------------------------------
ARTEN = (("Schule", r"schul(?!ung)|abitur|reife|gymnasium"), ("Prüfung", r"pruefung|zertifikat"),
         ("Ausbildung", r"ausbildung|anwaerter|umschulung|studium|bachelor|master|lehre\b"),
         ("Selbstständig", r"selbst(?:st)?aendig|freiberuf|gruender|nebengewerbe"), ("Praktikum", r"praktik"))


def kennung(st) -> str:
    return normal(f"{st.zeitraum} {st.firma or st.titel}")


def stationsart(abschnitt: str, st) -> str:
    text = normal(f"{st.titel} {st.firma}")
    for art, muster in ARTEN:
        if re.search(muster, text) or (art == "Selbstständig" and re.search(muster, normal(abschnitt))):
            return art
    return "Arbeit"


def stationswahl(s, e) -> list:
    """Alle Stationen mit Vorschlag, ob sie in den Lebenslauf für diese Stelle gehören. s darf None sein."""
    cv, _ = lebenslauf_lesen(e.profiltext, e.name)
    muster = [dort for hier, dort, *_ in THEMEN
              if s and re.search(rf"\b(?:{hier})\b", normal(f"{s['titel']} {s['beschreibung']}"))]
    ergebnis = []
    for a in cv.abschnitte:
        for st in a.stationen:
            art = stationsart(a.titel, st)
            passt = bool(s) and (_gleiches_feld(s["titel"], st.titel) or any(
                re.search(rf"\b(?:{m})\b", normal(" ".join([st.titel, *st.punkte]))) for m in muster))
            dabei, grund = True, "passt zur Anzeige" if passt else ""
            if UNGEEIGNET.search(st.titel) and not passt:
                dabei, grund = False, "ohne Bezug zur Stelle"
            elif s and art == "Arbeit" and not passt and not st.zeitraum.startswith("seit") and _monate(st.zeitraum) <= 3:
                dabei, grund = False, "kurz und ohne Bezug zur Stelle"
            regel = e.stationen.get(kennung(st), "")
            if regel:
                dabei, grund = regel == "immer", "von dir festgelegt"
            ergebnis.append({"kennung": kennung(st), "abschnitt": a.titel, "art": art, "zeitraum": st.zeitraum,
                             "titel": st.titel, "firma": st.firma, "dabei": dabei, "grund": grund})
    return ergebnis


def _firmenwort(firma: str) -> str:
    return next((w for w in firmenkern(firma).split() if len(w) > 3 and w not in ALLERWELT), "")


def firmenworte_weg(wahl: list) -> set:
    """Erkennungswörter der weggelassenen Firmen, außer sie gehören auch zu einer Station, die bleibt."""
    bleibt = {w for z in wahl if z["dabei"] for w in normal(z["firma"]).split()}
    return {_firmenwort(z["firma"]) for z in wahl if not z["dabei"]} - bleibt - {""}


def ohne_stationen(text: str, wahl: list) -> str:
    """Weggelassene Stationen ganz aus dem Text nehmen, auch aus Profil und Zeugniszitaten."""
    weg, worte = [z for z in wahl if not z["dabei"]], firmenworte_weg(wahl)
    if not weg:
        return text
    koepfe = {normal(f"{z['zeitraum']} {z['titel']}") for z in weg}
    zeilen, aus = [], False
    for zeile in text.splitlines():
        sauber = " ".join(zeile.split())
        if ZEIT.match(sauber):
            aus = normal(sauber) in koepfe
        elif len(sauber) > 4 and sauber == sauber.upper() and re.fullmatch(r"[A-ZÄÖÜ][A-ZÄÖÜß &/,-]+", sauber):
            aus = False
        if not aus:
            zeilen.append(zeile)
    text = "\n".join(zeilen)

    def nennt(t):
        return any(w in normal(t).split() for w in worte)
    text = ZITAT.sub(lambda t: "" if nennt(t.group(2)) else t.group(0), text)
    _, profil = lebenslauf_lesen(text, "")
    if nennt(profil):
        neu = " ".join(z for z in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", profil) if not nennt(z))
        text = re.sub(r"(?ms)^(PROFIL|KURZPROFIL|ÜBER MICH|ZUSAMMENFASSUNG)\s*\n.*?(?=^[A-ZÄÖÜ][A-ZÄÖÜß &/,-]{4,}$|\Z)",
                      lambda t: f"{t.group(1)}\n{neu}\n", text, count=1)
    return text


def _spanne(zeitraum: str, heute) -> tuple:
    daten = [int(j) * 12 + int(m or 0) for m, j in re.findall(r"(?:(\d{2})/)?(\d{4})", zeitraum)]
    ende = heute.year * 12 + heute.month if re.search(r"seit|heute", zeitraum) else daten[-1] if daten else 0
    return (daten[0], ende) if daten else (0, 0)


def luecken(wahl: list, heute) -> list:
    """Zeiten ab drei Monaten, die erst durch das Weglassen offen sind."""
    def belegt(zeilen):
        return {m for z in zeilen for a, b in [_spanne(z["zeitraum"], heute)] if a for m in range(a, b + 1)}
    drin = belegt(z for z in wahl if z["dabei"])
    offen = sorted(belegt(wahl) - drin)
    if not drin:
        return []
    bloecke = []
    for m in (m for m in offen if m > min(drin)):
        if bloecke and m == bloecke[-1][1] + 1:
            bloecke[-1][1] = m
        else:
            bloecke.append([m, m])

    def name(m):
        return f"{(m - 1) % 12 + 1:02}/{(m - 1) // 12}"
    return [f"{name(a)} bis {name(b)}" for a, b in bloecke if b - a >= 2]


# Abgleich ------------------------------------------------------------------
def _woertlich(anzeige: str, muster: str) -> str:
    """Den Begriff so zurückgeben, wie er in der Anzeige steht, notfalls als Teil eines Bindestrichworts."""
    return _suche(anzeige, muster) or _suche(re.sub(r"[-/]", " ", anzeige), muster)


def _suche(anzeige: str, muster: str) -> str:
    for wort in re.finditer(r"[\wäöüß+#/.-]+(?:[ \xa0]+[\wäöüß+#/.-]+){0,2}", anzeige):
        teile = wort.group(0).split()
        for i in range(len(teile)):
            for n in (3, 2, 1):
                stueck = " ".join(teile[i:i + n]).strip(" .-/")
                if len(teile[i:i + n]) == n and re.fullmatch(muster, normal(stueck)):
                    return stueck
    return ""


def _kurz(firma: str) -> str:
    return re.split(r" \(|, ", firma)[0]


def _beleg(muster: str, belege: list, wert: dict) -> str:
    treffer = [b for b in belege if re.search(rf"\b(?:{muster})\b", b.einfach)]
    if not treffer:
        return ""
    b = min(treffer, key=lambda b: (b.art, -wert.get(id(b.station), 0), len(b.text)))
    if b.art == 0:
        return f"{b.text.rstrip('.')} ({_kurz(b.station.firma) or b.station.titel})"
    return b.text


def anforderungen(s, e, belege: list, wert: dict) -> list:
    anzeige = f"{s['titel']}\n{s['beschreibung']}"
    einfach, funde, gesehen = normal(anzeige), [], set()
    eigene = [(re.escape(normal(k)), re.escape(normal(k))) for k in e.kenntnisse if len(normal(k)) > 2]
    for i, (hier, dort, *_) in enumerate([*THEMEN, *eigene]):
        treffer = re.findall(rf"\b(?:{hier})\b", einfach)
        begriff = _woertlich(anzeige, hier) if treffer else ""
        if not begriff or normal(begriff) in gesehen or normal(begriff) in {normal(w) for w in e.nicht_erwaehnen}:
            continue
        gesehen.add(normal(begriff))
        beleg = _beleg(dort, belege, wert)
        if not beleg and i >= len(THEMEN):
            continue
        weich = any(hier.startswith(w) or f"({w}" in hier for w in WEICH)
        funde.append((weich, -len(treffer), i, mappe.Anforderung(begriff=begriff, beleg=beleg)))
    return [f[3] for f in sorted(funde, key=lambda f: f[:3])][:18]


def ansprechpartner(text: str) -> tuple:
    """(Frau oder Herr, voller Name)"""
    for t in re.finditer(r"\b(Frau|Herrn?) ((?:(?:Dr|Prof)\. )*(?:[A-ZÄÖÜ][\wäöüß-]+ ?){1,3})", text):
        worte = t.group(2).split()
        for i, w in enumerate(worte):
            if w.lower() in KEINNAME:
                worte = worte[:i]
                break
        if worte and not worte[-1].endswith("."):
            return t.group(1).replace("Herrn", "Herr"), " ".join(worte)
    return "", ""


def _anschrift(text: str) -> list:
    treffer = {(" ".join(a.split()), " ".join(b.split())) for a, b in re.findall(
        r"([A-ZÄÖÜ][\wäöüß. -]{2,40}(?:stra(?:ß|ss)e|str\.|weg|platz|allee|ring|gasse) \d+ ?[a-z]?)[,\s]+"
        r"(\d{5} [A-ZÄÖÜ][\wäöüß-]+(?: (?:am|an der|im|bei) [A-ZÄÖÜ][\wäöüß]+)?)", text)}
    return list(treffer.pop()) if len(treffer) == 1 else []


def zeugnisfolge(zeugnisse: list, typ: str, stationen: list) -> list:
    """Reihenfolge nach Stellentyp, erkannt an den Dateinamen."""
    def klasse(name):
        n = normal(name.replace("_", " "))
        if re.search(r"realschul|schulzeugnis|abitur|mittlere reife|gymnasium|mittelschul", n):
            return "schule"
        if re.search(r"landespersonal|pruefung|\blpa\b", n):
            return "pruefung"
        if re.search(r"dienstzeugnis|olg|finanzamt|amtsgericht|landgericht|justiz", n):
            return "dienst"
        return "arbeit"

    def rang(name):
        n = normal(name.replace("_", " ")).split()
        for i, st in enumerate(stationen):
            if any(len(w) > 4 and w in normal(st.firma).split() for w in n):
                return i
        return len(stationen)
    folge = {"öffentlicher Dienst": ("pruefung", "schule", "dienst", "arbeit"),
             "Ausbildung": ("schule", "arbeit")}.get(typ, ("arbeit", "schule"))
    namen = [(klasse(z.stem), rang(z.stem), i) for i, z in enumerate(zeugnisse, 1)]
    return [i for k in folge for _, _, i in sorted(n for n in namen if n[0] == k)]


# Texte ---------------------------------------------------------------------
def _liste(teile: list) -> str:
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def _monate(zeitraum: str) -> int:
    """Ungefähre Dauer, laufende Stellen zählen als kurz, solange der Beginn nicht länger her ist."""
    daten = [int(j) * 12 + int(m or 1) for m, j in re.findall(r"(?:(\d{2})/)?(\d{4})", zeitraum)]
    return daten[1] - daten[0] + 1 if len(daten) == 2 else 1


def _gleiches_feld(stelle: str, station: str) -> bool:
    return any(re.search(a, normal(stelle)) and re.search(b, normal(station)) for a, b in FELDER)


def _aufgaben(st, muster: list, hoechstens: int) -> str:
    def passt(p):
        return -sum(bool(re.search(rf"\b(?:{m})\b", normal(p))) for m in muster)
    punkte = sorted(st.punkte, key=passt)[:hoechstens]
    punkte = [re.sub(r"; seit [^;]*$", "", p) for p in punkte]
    return "; ".join(p.rstrip(".").replace(": ", ", also ", 1) for p in punkte)


def _bei(firma: str) -> str:
    if re.match(r"(Stadt|Gemeinde|Lebenshilfe|Deutsche|Agentur|Bundesagentur|Universität|Sparkasse|Klinik)\b", firma):
        return "bei der " + re.sub(r"^Deutsche\b", "Deutschen", firma)
    if re.match(r"(Freistaat|Landratsamt|Finanzamt|Amtsgericht|Landkreis|Klinikum)\b", firma):
        return "beim " + firma
    return "bei " + firma


def _station_satz(st, muster, beginn: str, hoechstens: int = 2) -> str:
    zeit = re.sub(r"\s*[–-]\s*", " bis ", st.zeitraum)
    erfolge = [p for p in st.punkte if ERFOLG.search(p)]
    rest = mappe.Station(zeitraum="", titel="", firma="", punkte=[p for p in st.punkte if p not in erfolge])
    titel = re.split(r" \(|, ", st.titel)[0]
    if not any(PERSON.search(w) for w in titel.split()):  # „Webdesign“ ist keine Berufsbezeichnung
        beginn = beginn.replace("meine Arbeit als", "").replace("meine Zeit als", "").strip()
    satz = f"{beginn} {titel} {_bei(_kurz(st.firma))} ({zeit})"
    satz += f": {_aufgaben(rest, muster, hoechstens)}." if rest.punkte else "."
    return satz + (f" Ergebnis: {erfolge[0].rstrip('.')}." if erfolge else "")


def _verfuegbar(angaben: str) -> str:
    saetze = re.split(r"(?<=[.!?])\s+|\n", angaben)
    passend = [z.strip() for z in saetze if re.search(r"verfügbar|ab sofort|vollzeit|teilzeit|kündigungsfrist", z, re.I)
               and not re.search(r"\bnicht\b|\bkeine?\b|weglassen|erwähn", z, re.I)]
    return " ".join(z if z.endswith((".", "!")) else z + "." for z in passend[:2])


def entwerfen(s, e, zeugnisse: list) -> mappe.Entwurf:
    cv, profil = lebenslauf_lesen(e.profiltext, e.name)
    anzeige = normal(f"{s['titel']} {s['beschreibung']}")
    muster = [dort for hier, dort, *_ in THEMEN if re.search(rf"\b(?:{hier})\b", anzeige)]
    typ = ("Ausbildung" if AUSBILDUNG.search(normal(s["titel"])) else
           "öffentlicher Dienst" if BEHOERDE.search(normal(s["firma"])) else "Privatwirtschaft")

    # Stationen nach Treffern ordnen
    stationen = [st for a in cv.abschnitte for st in a.stationen if st.punkte]
    wert = {id(st): sum(bool(re.search(rf"\b(?:{m})\b", normal(" ".join([st.titel, *st.punkte])))) for m in muster)
            for st in stationen}
    zitate = [mappe.Zitat(text=" ".join(t.split()), quelle=" ".join(q.split())) for t, q in ZITAT.findall(e.profiltext)]
    belege = [Beleg(p, 0, st) for st in stationen if not UNGEEIGNET.search(st.titel) for p in st.punkte]
    belege += [Beleg(f"„{z.text}“ ({z.quelle})", 1) for z in zitate]
    belege += [Beleg(f"{k.bereich} {b}" if k.bereich == "Führerschein" else b, 2) for k in cv.kenntnisse for b in k.begriffe]
    punkte = anforderungen(s, e, belege, wert)
    rang = {id(st): wert[id(st)] + min(_monate(st.zeitraum), 12) / 6
            + 5 * _gleiches_feld(s["titel"], st.titel) for st in stationen}
    gute = sorted((st for st in stationen if wert[id(st)] and not UNGEEIGNET.search(st.titel)
                   and (typ == "öffentlicher Dienst" or "anwärter" not in st.titel.lower())),
                  key=lambda st: -rang[id(st)])
    gute.sort(key=lambda st: kennung(st) != e.schwerpunkt)
    if e.schwerpunkt and (not gute or kennung(gute[0]) != e.schwerpunkt):
        gute = [st for st in stationen if kennung(st) == e.schwerpunkt] + gute
    zitate.sort(key=lambda z: -sum(bool(re.search(rf"\b(?:{m})\b", normal(z.text))) for m in muster))

    # Lebenslauf: nur umsortieren und kürzen, nie umformulieren
    def treffer(text):
        return sum(bool(re.search(rf"\b(?:{m})\b", normal(text))) for m in muster)
    for st in stationen:
        st.punkte = sorted(st.punkte, key=lambda p: -treffer(p))[:4]
    for k in cv.kenntnisse:
        k.begriffe.sort(key=lambda b: -treffer(b))
    cv.kenntnisse.sort(key=lambda k: -sum(map(treffer, k.begriffe)))

    cv.kenntnisse.sort(key=lambda k: k.bereich in ("Arbeitsweise", "Führerschein"))

    # Belegte Schlagwörter der Anzeige wörtlich nach vorn, so findet sie auch eine Software
    woertlich = [a.begriff for a in punkte if a.beleg and a.begriff[0].isupper() and not _weich(a.begriff)
                 and not re.search(r"dich|dein|ihre\b|ausbildung", normal(a.begriff))][:9]
    im_text = normal(f"{profil} {mappe._texte(mappe.Entwurf.model_construct(kurzprofil='', anforderungen=[], lebenslauf=cv), ('lebenslauf',))}")
    if len(woertlich) > 2 or any(mappe.fehlt(b, im_text) for b in woertlich):
        drin = {normal(b) for b in woertlich}
        for k in cv.kenntnisse:
            k.begriffe = [b for b in k.begriffe if normal(b) not in drin]
        cv.kenntnisse = [mappe.Kenntnis(bereich="Schwerpunkte", begriffe=woertlich), *(k for k in cv.kenntnisse if k.begriffe)]
    weich = [w for w in (mappe._zeigewort(a.begriff) for a in punkte if a.beleg and _weich(a.begriff))
             if mappe.fehlt(w, im_text)]
    if weich:
        gruppe = next((k for k in cv.kenntnisse if k.bereich == "Arbeitsweise"), None)
        if not gruppe:
            gruppe = mappe.Kenntnis(bereich="Arbeitsweise", begriffe=[])
            cv.kenntnisse.append(gruppe)
        gruppe.begriffe += weich[:5]
    saetze = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", profil)
    while len(saetze) > 2 and len(" ".join(saetze).split()) > 95:
        saetze.remove(min(saetze[1:], key=treffer))

    return mappe.Entwurf(
        anforderungen=punkte, kurzprofil=" ".join(saetze), lebenslauf=cv,
        zitate=zitate[:3], stellentyp=typ, empfaenger=_empfaenger(s), fehlende_unterlagen=[],
        zeugnisse=zeugnisfolge(zeugnisse, typ, gute), bewerbungsweg=_weg(s["beschreibung"]),
        fassungen=_fassungen(s, e, typ, punkte, gute, zitate, muster,
                              {b for k in cv.kenntnisse if k.bereich != "Arbeitsweise" for b in k.begriffe}))


def _empfaenger(s) -> list:
    anrede, name = ansprechpartner(s["beschreibung"])
    return [z for z in (s["firma"], f"{anrede} {name}".strip(), *_anschrift(s["beschreibung"])) if z]


def _weg(text: str) -> str:
    mail = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+\w", text)
    return f"per Mail an {mail.group(0)}" if mail else ""


def per_du(s, e) -> bool:
    """Feste Einstellung, sonst so, wie die Anzeige anspricht."""
    if e.anrede != "auto":
        return e.anrede == "du"
    text = s["beschreibung"]
    return (len(re.findall(r"\b([Dd]u|[Dd]ich|[Dd]ir|[Dd]eine?[nrms]?|[Ee]uch)\b", text))
            > len(re.findall(r"\b(Sie|Ihnen|Ihre?[nrms]?)\b", text)))


BAUSTEINE = {
    "sie": ("Über eine Einladung zum Gespräch freue ich mich.", "Gern komme ich für einen Probetag vorbei.",
            "Telefonisch erreichen Sie mich am besten nachmittags.", "In fehlende Themen arbeite ich mich zügig ein."),
    "du": ("Über ein Gespräch mit euch freue ich mich.", "Gern komme ich für einen Probetag vorbei.",
           "Telefonisch erreicht ihr mich am besten nachmittags.", "In fehlende Themen arbeite ich mich zügig ein.")}


def angaben_saetze(s, e) -> str:
    """Eintritt, Umfang und Gehalt aus den Einstellungen."""
    eintritt, umfang, teile = e.eintritt.strip(" ."), e.umfang.strip(" ."), []
    if eintritt or umfang:
        teile.append("Ich kann " + (f"{eintritt} anfangen" if eintritt else "") + (", " if eintritt and umfang else "")
                     + (f"in {umfang}" if eintritt and umfang else f"in {umfang} arbeiten" if umfang else "") + ".")
    gefragt = re.search(r"gehaltsvorstellung|gehaltswunsch|gehaltsangabe|gehaltserwartung|salary expectation", s["beschreibung"], re.I)
    if e.gehaltswunsch.strip() and (e.gehalt_nennen == "immer" or e.gehalt_nennen == "gefragt" and gefragt):
        wert = e.gehaltswunsch.strip(" .")
        teile.append(f"Meine Gehaltsvorstellung: {wert}{'' if 'brutto' in wert.lower() else ' brutto im Monat'}.")
    return " ".join(teile)


def _fassungen(s, e, typ, punkte, gute, zitate, muster, fachlich: set) -> list:
    text, du = s["beschreibung"], per_du(s, e)
    anrede, name = ansprechpartner(text)
    if name:
        nach = name.split()[-1]
        titel = "".join(t for t in re.findall(r"(?:Prof|Dr)\. ", name))
        gruss = f"Hallo {name}," if du else f"Sehr geehrte{'' if anrede == 'Frau' else 'r'} {anrede} {titel}{nach},"
    else:
        gruss = "Hallo zusammen," if du else "Sehr geehrte Damen und Herren,"
    stelle = kurztitel(s["titel"], s["firma"])
    nummer = re.search(r"(?i)\b(referenz(?:nummer|nr\.?)?|kennziffer|kennzahl|stellen-?id|job-?id)\s*:?\s*([\w/.-]*\d[\w/-]*)", text)
    betreff = f"Bewerbung: {stelle}" + (f", {nummer.group(1)} {nummer.group(2)}" if nummer else "")

    themen = _themen(punkte)
    worte = [w for w, _ in themen]
    sein = "Eure" if du else "Ihre"
    kern = f"mich interessiert {sein.lower() if du else sein} Stelle „{stelle}“."
    if len(worte) >= 2:
        kern += f" {sein} Anzeige nennt unter anderem {_liste(worte[:4])}. Darin bringe ich Erfahrung mit."
    offen = [a.begriff for a in punkte if not a.beleg]
    ohne = ""
    if typ != "Ausbildung" and gute and any(re.search(r"ausbildung", normal(b)) for b in offen):
        ohne = "Statt einer abgeschlossenen Berufsausbildung bringe ich praktische Erfahrung mit."
    zitat = f"Aus meinem Zeugnis ({zitate[0].quelle}): „{zitate[0].text}“" if zitate and e.zeugniszitat else ""
    frei = " ".join(t for t in (angaben_saetze(s, e), "" if e.eintritt or e.umfang else _verfuegbar(e.angaben)) if t)
    ende = " ".join(t for t in (frei, "Über ein Gespräch freue ich mich.") if t)
    kenntnisse = list(dict.fromkeys(a.beleg for a in punkte if a.beleg in fachlich and not _wort(a.begriff)))
    mehr = f"An Kenntnissen bringe ich mit: {', '.join(kenntnisse[:6])}." if kenntnisse else ""
    naechste = f"Am nächsten an {'eurer' if du else 'Ihrer'} Stelle ist meine Arbeit als"

    def fassung(*absaetze):
        return mappe.Fassung(betreff=betreff, anrede=gruss, absaetze=[a for a in absaetze if a])

    einzeln, benutzt = [], set()
    alle = themen + [(_wort(a.begriff), a.beleg) for a in punkte if a.beleg in fachlich and _wort(a.begriff)]
    for wort, beleg in alle:
        if beleg not in benutzt and len(einzeln) < 4:
            benutzt.add(beleg)
            einzeln.append(f"{wort[0].upper() + wort[1:]}: {beleg.replace(': ', ', also ', 1)}.")
    stationen = [_station_satz(st, muster, b) for st, b in zip(gute, (naechste, "Dazu kommt meine Zeit als"))]
    return [
        fassung(kern, *stationen, " ".join(t for t in (mehr, ohne) if t), zitat, ende),
        fassung(f"{sein.lower() if du else sein} Anzeige für die Stelle „{stelle}“ habe ich mit meinem Lebenslauf "
                "abgeglichen. Das bringe ich mit:", *einzeln, mehr, ohne, zitat, ende),
        fassung(kern, *[_station_satz(st, muster, naechste, 1) for st in gute[:1]], ohne, ende)]


def _themen(punkte: list) -> list:
    """(Wort, Beleg) für Anforderungen, die eine Station im Lebenslauf belegt, wichtigste zuerst."""
    return list({_wort(a.begriff): a.beleg for a in reversed(punkte) if _wort(a.begriff)
                 and a.beleg.endswith(")") and not a.beleg.startswith("„")}.items())[::-1]


def _weich(begriff: str) -> bool:
    """Eigenschaft statt Kenntnis, gehört nicht in die Kenntnisliste."""
    hier = next((t[0] for t in THEMEN if re.fullmatch(t[0], normal(begriff))), "")
    return any(hier.startswith(w) or f"({w}" in hier for w in WEICH)


def _wort(begriff: str) -> str:
    """Das Wort für den Fließtext, leer bei Themen, die nur auf die Profilseite gehören."""
    return next((t[2] for t in THEMEN if len(t) > 2 and re.fullmatch(t[0], normal(begriff))), "")


# Vergleich -----------------------------------------------------------------
def vergleichen(entwurf: mappe.Entwurf) -> mappe.Vergleich:
    """Zählt nach festen Regeln: genannte Schlagwörter, konkrete Belege, Länge."""
    belegt = [a for a in entwurf.anforderungen if a.beleg]
    ergebnisse = []
    for f in entwurf.fassungen:
        text = " ".join(f.absaetze)
        genannt = [a for a in belegt if (_wort(a.begriff) or a.begriff) in text or a.beleg in text]
        anteil = len(genannt) / len(belegt) if belegt else 0
        worte = len(text.split())
        konkret = min(100, 40 + 8 * len(re.findall(r"\d+", text)) + (20 if "„" in " ".join(f.absaetze[1:]) else 0))
        laenge = 90 if 90 <= worte <= 240 else 75 if worte < 300 else 55
        ergebnisse.append(mappe.Pruefung(
            passung=round(35 + 65 * anteil), konkret=konkret, sprache=laenge, unbelegt=[],
            staerke=f"nennt {len(genannt)} von {len(belegt)} belegten Schlagwörtern",
            schwaeche=f"{worte} Wörter, Bausteintext, bitte einmal gegenlesen"))
    return mappe.Vergleich(pruefungen=ergebnisse, unterlagen_unbelegt=[],
                           begruendung="Gewählt nach Schlagwörtern, Belegen und Länge, ohne KI.")
