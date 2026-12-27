"""Die Seiten der Bewerbungsmappe als PDF: Deckblatt, Anschreiben, Profil, Lebenslauf."""
import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (BaseDocTemplate, Frame, HRFlowable, KeepTogether, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

SCHRIFT = Path(__file__).parent / "schrift"
SCHWARZ, GRAU = "#1a1a1a", "#4d4d4d"
BREITE, HOEHE = A4
LINKS, RECHTS = 25 * mm, BREITE - 20 * mm
MITTE = (LINKS + RECHTS) / 2
SPALTE = 36 * mm

DESIGNS = {"sachlich": "Sachlich", "klassisch": "Klassisch", "modern": "Modern"}
FARBEN = {"schwarz": ("Schwarz", SCHWARZ), "blau": ("Dunkelblau", "#1f3a5f"), "weinrot": ("Weinrot", "#6b1f2a"),
          "gruen": ("Dunkelgrün", "#24503a"), "grau": ("Grau", "#51565c")}
SCHRIFTEN = {"auto": "Passend zum Design", "Sans": "Source Sans", "Serif": "Source Serif", "Lato": "Lato"}
EIGENE = {"sachlich": "Sans", "klassisch": "Serif", "modern": "Lato"}

for _name in ("Sans", "Serif", "Lato"):
    for _art in ("Regular", "Bold"):
        pdfmetrics.registerFont(TTFont(f"{_name}-{_art}", str(SCHRIFT / f"{_name}-{_art}.ttf")))


@dataclass
class Absender:
    name: str
    strasse: str
    ort: str
    telefon: str
    mail: str
    geboren: str = ""

    def zeilen(self) -> list:
        return [z for z in (self.strasse, self.ort, self.telefon, self.mail) if z]


class Stil:
    """Gestaltung einer Mappe: Aufbau, Farbe für Namen und Überschriften, Schrift."""

    def __init__(self, design="sachlich", farbe="schwarz", schrift="auto"):
        self.design = design if design in DESIGNS else "sachlich"
        self.farbe = FARBEN.get(farbe, FARBEN["schwarz"])[1]
        name = schrift if schrift in SCHRIFTEN and schrift != "auto" else EIGENE[self.design]
        self.normal, self.fett = f"{name}-Regular", f"{name}-Bold"
        self.faktor = {"Sans": 1.06, "Serif": 0.97, "Lato": 0.96}[name]  # gleich groß wirkende Schriften

    def absatz(self, groesse=10.0, fett=False, farbe=SCHWARZ, zeile=1.36, **k):
        g = groesse * self.faktor
        return ParagraphStyle("a", fontName=self.fett if fett else self.normal, fontSize=g, leading=g * zeile, textColor=farbe, **k)

    def stift(self, c, groesse, fett=False, farbe=SCHWARZ):
        c.setFont(self.fett if fett else self.normal, groesse * self.faktor)
        c.setFillColor(farbe)


def _p(text, stil):
    return Paragraph(escape(text), stil)


def _setzen(c, text, stil, y, x=LINKS, breite=RECHTS - LINKS) -> float:
    """Absatz ab Höhe y nach unten zeichnen, gibt die neue Höhe zurück."""
    p = _p(text, stil)
    _, h = p.wrap(breite, HOEHE)
    p.drawOn(c, x, y - h)
    return y - h


def _leinwand(titel, ab):
    puffer = io.BytesIO()
    c = Canvas(puffer, pagesize=A4)
    c.setTitle(titel)
    c.setAuthor(ab.name)
    return puffer, c


def _kopf(c, ab, st: Stil):
    """Gleicher Kopf auf Anschreiben, Profil und Lebenslauf."""
    if st.design == "klassisch":
        st.stift(c, 19, farbe=st.farbe)
        c.drawCentredString(MITTE, HOEHE - 23 * mm, ab.name)
        st.stift(c, 9.3, farbe=GRAU)
        c.drawCentredString(MITTE, HOEHE - 29.5 * mm, "  ·  ".join([", ".join(t for t in (ab.strasse, ab.ort) if t),
                                                                *(t for t in (ab.telefon, ab.mail) if t)]))
    elif st.design == "modern":
        st.stift(c, 25, True, st.farbe)
        c.drawString(LINKS, HOEHE - 25 * mm, ab.name)
        st.stift(c, 9.3, farbe=GRAU)
        c.drawString(LINKS, HOEHE - 32 * mm, "    ".join([", ".join(t for t in (ab.strasse, ab.ort) if t),
                                                         *(t for t in (ab.telefon, ab.mail) if t)]))
    else:
        st.stift(c, 10.5, True, st.farbe)
        x = RECHTS - 52 * mm
        c.drawString(x, HOEHE - 19 * mm, ab.name)
        st.stift(c, 9.6)
        for i, zeile in enumerate(ab.zeilen()):
            c.drawString(x, HOEHE - 24 * mm - i * 4.7 * mm, zeile)


def gruss(anrede: str) -> str:
    if anrede.startswith("Dear"):
        return "Kind regards"
    return "Mit freundlichen Grüßen" if anrede.startswith("Sehr") else "Viele Grüße"


def anschreiben(fassung, empfaenger: list, ab: Absender, unterschrift, datum: datetime, anlagen: list,
                st: Stil = None) -> tuple:
    """(PDF, passt auf eine Seite?)"""
    st = st or Stil()
    for groesse in (10.6, 10.2, 9.8, 9.4, 9):
        puffer, c = _leinwand(fassung.betreff, ab)
        _kopf(c, ab, st)
        st.stift(c, 10.4)
        for i, zeile in enumerate(empfaenger):
            c.drawString(LINKS, HOEHE - 52 * mm - i * 4.9 * mm, zeile[:62])
        ort = re.sub(r"^\d+\s*", "", ab.ort)
        st.stift(c, groesse)
        c.drawRightString(RECHTS, HOEHE - 86 * mm, f"{ort}, {datum:%d.%m.%Y}".strip(", "))
        text = st.absatz(groesse, zeile=1.42)
        y = _setzen(c, fassung.betreff, st.absatz(groesse + 0.6, True), HOEHE - 95 * mm) - 6.5 * mm
        for inhalt in (fassung.anrede, *fassung.absaetze):
            y = _setzen(c, inhalt, text, y) - 2.9 * mm
        y -= 4.5 * mm
        st.stift(c, groesse)
        c.drawString(LINKS, y, gruss(fassung.anrede))
        if unterschrift:
            bild = ImageReader(str(unterschrift))
            b, h = bild.getSize()
            faktor = min(48 * mm / b, 18 * mm / h)
            y -= 1.5 * mm + h * faktor
            c.drawImage(bild, LINKS, y, b * faktor, h * faktor, mask="auto")
        else:
            y -= 8 * mm
        y -= 5 * mm
        c.drawString(LINKS, y, ab.name)
        if anlagen:
            y = _setzen(c, "Anlagen: " + ", ".join(anlagen), st.absatz(8.6, farbe=GRAU), y - 7 * mm)
        c.save()
        if y >= 14 * mm:
            return puffer.getvalue(), True
    return puffer.getvalue(), False


def deckblatt(ab: Absender, titel: str, firma: str, inhalt: list, st: Stil = None) -> bytes:
    """inhalt: Bezeichnungen der folgenden Teile"""
    st = st or Stil()
    puffer, c = _leinwand(f"Bewerbung {ab.name}", ab)
    gross = 25 if len(titel) < 45 else 19
    if st.design == "klassisch":
        mitte = {"alignment": 1}
        y = _setzen(c, "Bewerbung", st.absatz(15, **mitte), HOEHE - 78 * mm) - 5 * mm
        y = _setzen(c, titel, st.absatz(gross, farbe=st.farbe, zeile=1.25, **mitte), y) - 4 * mm
        _setzen(c, firma, st.absatz(13, **mitte), y)
        y = _setzen(c, ab.name, st.absatz(14, farbe=st.farbe, **mitte), 112 * mm) - 2 * mm
        for z in ab.zeilen():
            y = _setzen(c, z, st.absatz(10.5, **mitte), y)
        if inhalt:
            _setzen(c, "Inhalt: " + ", ".join(inhalt), st.absatz(9, farbe=GRAU, **mitte), 42 * mm, LINKS + 15 * mm,
                    RECHTS - LINKS - 30 * mm)
    elif st.design == "modern":
        y = _setzen(c, ab.name, st.absatz(34, True, st.farbe, 1.15), HOEHE - 42 * mm) - 12 * mm
        y = _setzen(c, "Bewerbung als", st.absatz(12, farbe=GRAU), y) - 1 * mm
        y = _setzen(c, titel, st.absatz(gross - 6, True, zeile=1.25), y) - 1.5 * mm
        _setzen(c, f"bei {firma}" if firma else "", st.absatz(13), y)
        unten = 30 * mm + max(len(inhalt), len(ab.zeilen())) * 5.4 * mm
        for x, kopf, zeilen in ((LINKS, "Kontakt", ab.zeilen()), (MITTE + 5 * mm, "In dieser Mappe", inhalt)):
            y = _setzen(c, kopf, st.absatz(10.5, True, st.farbe), unten, x, 78 * mm) - 1.5 * mm
            for z in zeilen:
                y = _setzen(c, z, st.absatz(10), y, x, 78 * mm)
    else:
        _kopf(c, ab, st)
        y = _setzen(c, "Bewerbung als", st.absatz(13), HOEHE - 95 * mm) - 1.5 * mm
        y = _setzen(c, titel, st.absatz(gross, True, st.farbe, 1.2), y) - 2.5 * mm
        _setzen(c, f"bei {firma}" if firma else "", st.absatz(13), y)
        y = 26 * mm + len(inhalt) * 5.2 * mm
        if inhalt:
            y = _setzen(c, "Inhalt", st.absatz(10.5, True), y) - 1.5 * mm
            for z in inhalt:
                y = _setzen(c, z, st.absatz(10), y)
    c.save()
    return puffer.getvalue()


def _ueberschrift(text, st: Stil) -> list:
    if st.design == "klassisch":
        return [Spacer(1, 4.5 * mm), _p(text, st.absatz(11.5, True, st.farbe)),
                HRFlowable(width="100%", thickness=0.6, color=SCHWARZ, spaceBefore=1, spaceAfter=2.2 * mm)]
    gross = 13 if st.design == "modern" else 11.5
    return [Spacer(1, 5 * mm), _p(text, st.absatz(gross, True, st.farbe)), Spacer(1, 1.8 * mm)]


def _zeile(links, rechts, breite=SPALTE, unten=2.6):
    return Table([[links, rechts]], colWidths=[breite, RECHTS - LINKS - breite], style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, -1), 6),
        ("RIGHTPADDING", (1, 0), (1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), unten * mm)]))


def _fliessend(teile, ab, fuss, st: Stil) -> bytes:
    puffer = io.BytesIO()

    def seite(c, doc):
        if doc.page == 1:
            _kopf(c, ab, st)
        else:
            st.stift(c, 8, farbe=GRAU)
            c.drawRightString(RECHTS, 11 * mm, f"{ab.name}, {fuss}, Seite {doc.page}")

    doc = BaseDocTemplate(puffer, pagesize=A4, title=f"{fuss} {ab.name}", author=ab.name)
    rand = {"leftPadding": 0, "rightPadding": 0, "topPadding": 0, "bottomPadding": 0}
    oben = {"sachlich": 32, "klassisch": 33, "modern": 37}[st.design] * mm
    doc.addPageTemplates([
        PageTemplate("erste", [Frame(LINKS, 18 * mm, RECHTS - LINKS, HOEHE - 18 * mm - oben, **rand)], onPage=seite,
                     autoNextPageTemplate="weitere"),
        PageTemplate("weitere", [Frame(LINKS, 18 * mm, RECHTS - LINKS, HOEHE - 36 * mm, **rand)], onPage=seite)])
    doc.build(teile)
    return puffer.getvalue()


def _titel(text, st: Stil) -> list:
    """Seitentitel. Im sachlichen Design steht er links neben dem Absender."""
    if st.design == "sachlich":
        return [_p(text, st.absatz(20, True, st.farbe, 1.1)), Spacer(1, 3 * mm)]
    return []


def profil(ab, kurzprofil: str, belege: list, zitate: list, st: Stil = None) -> bytes:
    """belege: (Anforderung der Anzeige, Beleg aus dem Lebenslauf)"""
    st = st or Stil()
    t = [*_titel("Profil", st)]
    if kurzprofil:
        t += [*_ueberschrift("Kurzprofil", st), _p(kurzprofil, st.absatz(10, zeile=1.42))]
    if belege:
        zeilen = [_zeile(_p(a, st.absatz(9.8, True)), _p(b, st.absatz(9.8)), 55 * mm, 2.2) for a, b in belege]
        t += [KeepTogether([*_ueberschrift("Anforderungen der Stelle", st), zeilen[0]]), *zeilen[1:]]
    if zitate:
        block = _ueberschrift("Aus meinen Zeugnissen", st)
        for text, quelle in zitate:
            block += [_p(f"„{text.strip('„“”')}“", st.absatz(9.8, zeile=1.42)),
                      _p(quelle, st.absatz(9, farbe=GRAU)), Spacer(1, 2.5 * mm)]
        t.append(KeepTogether(block))
    return _fliessend(t, ab, "Profil", st)


def lebenslauf(ab, cv, st: Stil = None, kurzprofil: str = "") -> bytes:
    st = st or Stil()
    klein, fett = st.absatz(9.6, farbe=GRAU), st.absatz(10.2, True)
    text, punkt = st.absatz(9.6), st.absatz(9.6, leftIndent=9, bulletIndent=0)
    datum_rechts = st.absatz(9.6, farbe=GRAU, alignment=2)
    t = [*_titel("Lebenslauf", st)]
    if ab.geboren:
        t.append(_p(f"Geboren am {ab.geboren}", text) if st.design != "klassisch" else
                 _p(f"Geboren am {ab.geboren}", st.absatz(9.3, farbe=GRAU, alignment=1)))
    if kurzprofil:
        t += [*_ueberschrift("Profil", st), _p(kurzprofil, st.absatz(9.8, zeile=1.4))]
    for abschnitt in cv.abschnitte:
        for i, s in enumerate(abschnitt.stationen):
            rest = [_p(s.firma, text)] if s.firma else []
            rest += [Paragraph(escape(p), punkt, bulletText="•" if st.design != "klassisch" else "–") for p in s.punkte]
            if st.design == "modern":
                breite = RECHTS - LINKS - SPALTE
                zeile = [_zeile(_p(s.titel, fett), _p(s.zeitraum, datum_rechts), breite, 0), *rest, Spacer(1, 2.8 * mm)]
            else:
                zeile = [_zeile(_p(s.zeitraum, klein), [_p(s.titel, fett), *rest])]
            t.append(KeepTogether([*(_ueberschrift(abschnitt.titel, st) if i == 0 else []), *zeile]))
    for i, k in enumerate(cv.kenntnisse):
        zeile = _zeile(_p(k.bereich, klein if st.design != "modern" else st.absatz(9.6, True)), _p(", ".join(k.begriffe), text), unten=1.5)
        t.append(KeepTogether([*_ueberschrift("Kenntnisse", st), zeile]) if i == 0 else zeile)
    return _fliessend([*t, Spacer(1, 1)], ab, "Lebenslauf", st)
