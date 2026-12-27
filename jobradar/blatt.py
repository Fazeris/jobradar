"""Die Seiten der Bewerbungsmappe als PDF: Deckblatt, Anschreiben, Profil, Lebenslauf, Anlagen."""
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
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

SCHRIFT = Path(__file__).parent / "schrift"
DUNKEL, AKZENT, GRAU, LINIE = "#16213a", "#0f766e", "#667085", "#d5d9df"
BREITE, HOEHE = A4
LINKS, RECHTS = 24 * mm, BREITE - 22 * mm
SPALTE = 34 * mm


@dataclass
class Absender:
    name: str
    strasse: str
    ort: str
    telefon: str
    mail: str
    geboren: str = ""

    def zeilen(self) -> list:
        return [z for z in (", ".join(t for t in (self.strasse, self.ort) if t), self.telefon, self.mail) if z]


for _name in ("Light", "Regular", "SemiBold"):
    pdfmetrics.registerFont(TTFont(f"P-{_name}", str(SCHRIFT / f"Poppins-{_name}.ttf")))


def _stil(name="P-Light", groesse=9.5, farbe=DUNKEL, zeile=1.5, **k):
    return ParagraphStyle(name, fontName=name, fontSize=groesse, leading=groesse * zeile, textColor=farbe, **k)


def _absatz(text, stil):
    return Paragraph(escape(text), stil)


def _gesperrt(c, x, y, text, groesse=8.5, farbe=AKZENT):
    c.setFillColor(farbe)
    c.setFont("P-SemiBold", groesse)
    c.drawString(x, y, text.upper(), charSpace=1.5)


def _leinwand(titel, ab):
    puffer = io.BytesIO()
    c = Canvas(puffer, pagesize=A4)
    c.setTitle(titel)
    c.setAuthor(ab.name)
    return puffer, c


def _kopf(c, ab, unterzeile=""):
    """Gleicher Briefkopf auf Anschreiben, Profil und Lebenslauf."""
    c.setFillColor(DUNKEL)
    c.setFont("P-SemiBold", 20)
    c.drawString(LINKS, HOEHE - 25 * mm, ab.name)
    c.setFillColor(GRAU)
    if unterzeile:
        c.setFont("P-Light", 9.5)
        c.drawString(LINKS, HOEHE - 31 * mm, unterzeile[:62])
    c.setFont("P-Light", 8)
    for i, zeile in enumerate(ab.zeilen()):
        c.drawRightString(RECHTS, HOEHE - 21.5 * mm - i * 4.6 * mm, zeile)
    c.setStrokeColor(DUNKEL)
    c.setLineWidth(0.8)
    c.line(LINKS, HOEHE - 36 * mm, RECHTS, HOEHE - 36 * mm)


def gruss(anrede: str) -> str:
    if anrede.startswith("Dear"):
        return "Kind regards"
    return "Mit freundlichen Grüßen" if anrede.startswith("Sehr") else "Viele Grüße"


def anschreiben(fassung, empfaenger: list, ab: Absender, unterzeile: str, unterschrift, datum: datetime,
                anlagen: list) -> tuple:
    """(PDF, passt auf eine Seite?)"""
    for groesse in (10.3, 10, 9.6, 9.2, 8.8):
        puffer, c = _leinwand(fassung.betreff, ab)
        _kopf(c, ab, unterzeile)
        c.setFillColor(DUNKEL)
        c.setFont("P-Regular", 9.8)
        for i, zeile in enumerate(empfaenger):
            c.drawString(LINKS, HOEHE - 53 * mm - i * 5 * mm, zeile[:62])
        c.setFont("P-Light", 9.5)
        ort = re.sub(r"^\d+\s*", "", ab.ort)
        c.drawRightString(RECHTS, HOEHE - 84 * mm, f"{ort}, {datum:%d.%m.%Y}".strip(", "))
        text = _stil(groesse=groesse, zeile=1.55)
        y = HOEHE - 94 * mm
        for inhalt, stil, abstand in ((fassung.betreff, _stil("P-SemiBold", groesse + 1.7, zeile=1.35), 6),
                                      (fassung.anrede, text, 3), *((a, text, 2.8) for a in fassung.absaetze)):
            p = _absatz(inhalt, stil)
            _, h = p.wrap(RECHTS - LINKS, HOEHE)
            p.drawOn(c, LINKS, y - h)
            y -= h + abstand * mm
        y -= 4 * mm
        c.setFont("P-Light", groesse)
        c.setFillColor(DUNKEL)
        c.drawString(LINKS, y, gruss(fassung.anrede))
        if unterschrift:
            bild = ImageReader(str(unterschrift))
            b, h = bild.getSize()
            faktor = min(48 * mm / b, 19 * mm / h)
            y -= 1.5 * mm + h * faktor
            c.drawImage(bild, LINKS, y, b * faktor, h * faktor, mask="auto")
        else:
            y -= 8 * mm
        y -= 5 * mm
        c.setFont("P-Regular", groesse)
        c.drawString(LINKS, y, ab.name)
        if anlagen:
            p = _absatz("Anlagen: " + ", ".join(anlagen), _stil(groesse=7.8, farbe=GRAU))
            _, h = p.wrap(RECHTS - LINKS, HOEHE)
            y -= 6 * mm + h
            p.drawOn(c, LINKS, y)
        c.save()
        if y >= 16 * mm:
            return puffer.getvalue(), True
    return puffer.getvalue(), False


def deckblatt(ab: Absender, titel: str, firma: str, unterzeile: str, inhalt: list) -> bytes:
    """inhalt: (Bezeichnung, erste Seite)"""
    puffer, c = _leinwand(f"Bewerbung {ab.name}", ab)
    y = HOEHE - 72 * mm
    _gesperrt(c, LINKS, y, "Bewerbung", 9.5)
    p = _absatz(titel, _stil("P-SemiBold", 25 if len(titel) < 60 else 19, zeile=1.25))
    _, h = p.wrap(RECHTS - LINKS, HOEHE)
    p.drawOn(c, LINKS, y - 5 * mm - h)
    y -= 5 * mm + h
    if firma:
        p = _absatz(firma, _stil(groesse=13, farbe=GRAU))
        _, h = p.wrap(RECHTS - LINKS, HOEHE)
        p.drawOn(c, LINKS, y - 3 * mm - h)
        y -= 3 * mm + h
    y -= 14 * mm
    c.setStrokeColor(AKZENT)
    c.setLineWidth(2)
    c.line(LINKS, y, LINKS + 22 * mm, y)
    y -= 14 * mm
    c.setFillColor(DUNKEL)
    c.setFont("P-SemiBold", 15)
    c.drawString(LINKS, y, ab.name)
    c.setFillColor(GRAU)
    c.setFont("P-Light", 9.5)
    for i, zeile in enumerate([unterzeile, *ab.zeilen()] if unterzeile else ab.zeilen()):
        c.drawString(LINKS, y - 7 * mm - i * 5.4 * mm, zeile)
    y = max(24 * mm + len(inhalt) * 7.6 * mm, 34 * mm)
    _gesperrt(c, LINKS, y + 8 * mm, "Inhalt")
    c.setLineWidth(0.5)
    c.setStrokeColor(LINIE)
    c.line(LINKS, y + 5 * mm, RECHTS, y + 5 * mm)
    for bezeichnung, seite in inhalt:
        c.setFillColor(DUNKEL)
        c.setFont("P-Light", 9.5)
        c.drawString(LINKS, y, bezeichnung[:85])
        c.setFillColor(GRAU)
        c.drawRightString(RECHTS, y, str(seite))
        c.line(LINKS, y - 2.6 * mm, RECHTS, y - 2.6 * mm)
        y -= 7.6 * mm
    c.save()
    return puffer.getvalue()


def _ueberschrift(text):
    p = _absatz(text.upper(), ParagraphStyle("u", fontName="P-SemiBold", fontSize=8.5, leading=12, textColor=AKZENT,
                                             charSpace=1.5))
    return Table([[p]], colWidths=[RECHTS - LINKS], spaceBefore=4.5 * mm, spaceAfter=2 * mm, style=TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINIE), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 0)]))


def _zeile(links, rechts, breite=SPALTE, unten=2.6, linie=False):
    stil = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), unten * mm / 2 if linie else 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), unten * mm)]
    if linie:
        stil.append(("LINEBELOW", (0, 0), (-1, -1), 0.4, LINIE))
    return Table([[links, rechts]], colWidths=[breite, RECHTS - LINKS - breite], style=TableStyle(stil))


def _fliessend(teile, ab, unterzeile, fuss) -> bytes:
    puffer = io.BytesIO()

    def seite(c, doc):
        oben = doc.page == 1
        if oben:
            _kopf(c, ab, unterzeile)
        c.setFillColor(GRAU)
        c.setFont("P-Light", 7.5)
        c.drawString(LINKS, 11 * mm, f"{ab.name}, {fuss}")

    doc = BaseDocTemplate(puffer, pagesize=A4, title=f"{fuss} {ab.name}", author=ab.name)
    rand = {"leftPadding": 0, "rightPadding": 0, "topPadding": 0, "bottomPadding": 0}
    doc.addPageTemplates([
        PageTemplate("erste", [Frame(LINKS, 18 * mm, RECHTS - LINKS, HOEHE - 57 * mm, **rand)], onPage=seite,
                     autoNextPageTemplate="weitere"),
        PageTemplate("weitere", [Frame(LINKS, 18 * mm, RECHTS - LINKS, HOEHE - 38 * mm, **rand)], onPage=seite)])
    doc.build(teile)
    return puffer.getvalue()


def profil(ab, unterzeile, kurzprofil: str, belege: list, zitate: list) -> bytes:
    """belege: (Anforderung der Anzeige, Beleg aus dem Lebenslauf)"""
    t = [_ueberschrift("Kurzprofil"), _absatz(kurzprofil, _stil(groesse=9.8, zeile=1.6))]
    if belege:
        t.append(_ueberschrift("Ihre Anforderungen, meine Erfahrung"))
        t += [_zeile(_absatz(a, _stil("P-SemiBold", 9)), _absatz(b, _stil(groesse=9)), 58 * mm, 1.7, True)
              for a, b in belege]
    if zitate:
        block = [_ueberschrift("Aus meinen Zeugnissen")]
        for text, quelle in zitate:
            block.append(Table([[[_absatz(f"„{text.strip('„“”')}“", _stil(groesse=9.3, zeile=1.55)),
                                  _absatz(quelle, _stil(groesse=7.8, farbe=GRAU))]]], colWidths=[RECHTS - LINKS],
                               spaceBefore=2 * mm, spaceAfter=2 * mm, style=TableStyle([
                                   ("LINEBEFORE", (0, 0), (0, -1), 1.4, AKZENT), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)])))
        t.append(KeepTogether(block))
    return _fliessend(t, ab, unterzeile, "Profil")


def lebenslauf(ab, unterzeile, cv) -> bytes:
    klein, fett = _stil(groesse=8.6, farbe=GRAU, zeile=1.45), _stil("P-SemiBold", 9.4, zeile=1.4)
    firma, punkt = _stil("P-Regular", 8.8, AKZENT, 1.45), _stil(groesse=8.8, zeile=1.45, leftIndent=9, bulletIndent=0)
    t = []
    if ab.geboren:
        t += [_ueberschrift("Persönliche Daten"), _zeile(_absatz("Geburtsdatum", klein), _absatz(ab.geboren, punkt), unten=0)]
    for abschnitt in cv.abschnitte:
        for i, s in enumerate(abschnitt.stationen):
            rechts = [_absatz(s.titel, fett), _absatz(s.firma, firma)]
            rechts += [Paragraph(escape(p), punkt, bulletText="–") for p in s.punkte]
            zeile = _zeile(_absatz(s.zeitraum, klein), rechts)
            t.append(KeepTogether([_ueberschrift(abschnitt.titel), zeile]) if i == 0 else zeile)
    for i, k in enumerate(cv.kenntnisse):
        zeile = _zeile(_absatz(k.bereich, klein), _absatz(", ".join(k.begriffe), _stil(groesse=8.8, zeile=1.45)), unten=1.6)
        t.append(KeepTogether([_ueberschrift("Kenntnisse"), zeile]) if i == 0 else zeile)
    return _fliessend([*t, Spacer(1, 1)], ab, unterzeile, "Lebenslauf")
