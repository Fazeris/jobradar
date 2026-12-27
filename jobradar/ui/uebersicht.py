"""Startseite: Zahlen, was als Nächstes ansteht, beste neue Stellen."""
from datetime import date

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget
from qfluentwidgets import (CaptionLabel, CardWidget, FluentIcon, IconWidget, LargeTitleLabel, PrimaryPushButton,
                            PushButton, ScrollArea, StrongBodyLabel, TransparentPushButton)

from .. import ansicht
from ..postfach import mailart
from .menue import stellenmenue
from .seite import Seite
from .stil import STATUSFARBE, karte, kopf, leeren, ring, spalte, tag, text, vor, zeile, zeitpunkt

MAILFARBE = {"Einladung": "#15803D", "Absage": "#B91C1C", "Gesendet": "#2563EB", "Bestätigung": "#6B7280", "Antwort": "#B45309"}


class Kachel(CardWidget):
    def __init__(self, bild, name, farbe, tun):
        super().__init__()
        self.setBorderRadius(8)
        self.setCursor(Qt.PointingHandCursor)
        self.zahl = text("0", LargeTitleLabel)
        i = IconWidget(bild.icon(color=QColor(farbe)))
        i.setFixedSize(22, 22)
        oben = zeile(self.zahl, None, i)
        oben.setAlignment(i, Qt.AlignTop)
        self.setLayout(spalte(oben, text(name, still=True), rand=(18, 14, 18, 14), abstand=0))
        self.clicked.connect(tun)


class KleineNote(QWidget):
    def __init__(self, wert):
        super().__init__()
        self.wert = wert
        self.setFixedSize(QSize(36, 36))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ring(p, QRectF(self.rect()), self.wert)


class Zeile(CardWidget):
    """Anklickbare Stelle mit Rechtsklick-Menü."""

    def __init__(self, fenster, s, unten, *rechts):
        super().__init__()
        self.setBorderRadius(6)
        self.setCursor(Qt.PointingHandCursor)
        self.fenster, self.id = fenster, s["id"]
        self.setLayout(zeile(KleineNote(s["note"]), (spalte(text(s["titel"], StrongBodyLabel, umbruch=True),
                                                         text(unten, CaptionLabel, still=True, umbruch=True), abstand=1), 1),
                             *rechts, abstand=12, rand=(10, 8, 10, 8)))
        self.clicked.connect(lambda: fenster.stelle_zeigen(self.id))

    def contextMenuEvent(self, ev):
        stellenmenue(self.fenster, [self.id]).exec(ev.globalPos())


class Uebersicht(Seite):
    def __init__(self, fenster):
        super().__init__(fenster, "uebersicht")
        self.suchen = PrimaryPushButton(FluentIcon.SYNC, "Jetzt suchen")
        self.suchen.setToolTip("F5")
        self.suchen.clicked.connect(fenster.suchen)
        self.stand = text("", still=True)
        self.kern.beschaeftigt.connect(lambda an: self.suchen.setEnabled(not an))
        self.kacheln = {}
        kacheln = []
        for k, bild, name in (("neu", FluentIcon.TAG, "neue Stellen"), ("interessant", FluentIcon.HEART, "vorgemerkt"),
                              ("beworben", FluentIcon.SEND, "beworben"), ("antwort", FluentIcon.CHAT, "im Gespräch")):
            self.kacheln[k] = Kachel(bild, name, STATUSFARBE[k], lambda k=k: fenster.stellen_mit(k)
                                     if k == "neu" else fenster.gehe("bewerbungen"))
            kacheln.append((self.kacheln[k], 1))
        self.start = spalte(abstand=10)
        self.links, self.rechts = spalte(abstand=6), spalte(abstand=6)
        alle = TransparentPushButton("Alle ansehen")
        alle.clicked.connect(lambda: fenster.stellen_mit("neu"))
        inhalt = QWidget()
        unten = zeile((karte(zeile(text("Beste neue Stellen", StrongBodyLabel), None, alle), self.links, None), 3),
                      (karte(text("Steht an", StrongBodyLabel), 2, self.rechts, None), 2), abstand=14)
        inhalt.setLayout(spalte(kopf("Übersicht", "", self.suchen), self.stand, 6, self.start, zeile(*kacheln, abstand=14), 4,
                                unten, None, rand=(28, 22, 28, 24), abstand=8))
        rolle = ScrollArea()
        rolle.setWidget(inhalt)
        rolle.setWidgetResizable(True)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolle.enableTransparentBackground()
        self.setLayout(spalte(rolle))

    def auffrischen(self):
        e, sp = self.kern.e, self.kern.speicher
        zahlen = sp.zahlen()
        for k, kachel in self.kacheln.items():
            kachel.zahl.setText(str(zahlen.get(k, 0)))
        letzte = zeitpunkt(sp.merker("letzter_scan"))
        self.stand.setText(f"{'Letzte Suche ' + letzte if letzte else 'Noch keine Suche'}, automatisch alle {e.intervall_stunden} Stunden")
        self._start(e)
        leeren(self.links)
        heute = date.today()
        beste = ansicht.sortiert(sp.liste("neu", e.mindestnote), "Relevanz", heute)[:6]
        for s in beste:
            self.links.addWidget(Zeile(self.fenster, s, " · ".join(t for t in (
                s["firma"], s["ort"], s["gehalt"], vor(s["datum"] or s["gefunden"])) if t)))
        if not beste:
            self.links.addWidget(text("Noch keine passende neue Stelle. „Jetzt suchen“ startet einen Durchlauf."
                                      if e.suchbegriffe else "Zuerst oben die Unterlagen einlesen.", still=True, umbruch=True))
        leeren(self.rechts)
        for s in self.kern.nachfassen()[:4]:
            k = PushButton("Nachfassen")
            k.clicked.connect(lambda *_, i=s["id"]: self.fenster.versenden(i, nachfassen=True))
            self.rechts.addWidget(Zeile(self.fenster, s, f"{s['firma']}, beworben am {tag(s['beworben_am'])}, keine Antwort", k))
        for s in ansicht.sortiert([z for z in sp.liste("interessant") if z["mappe"] and not z["weg"]], "Relevanz", heute)[:4]:
            k = PushButton("Bewerben")
            k.clicked.connect(lambda *_, i=s["id"]: self.fenster.versenden(i))
            self.rechts.addWidget(Zeile(self.fenster, s, f"{s['firma']}, Mappe ist fertig", k))
        for m in [m for m in sp.bewerbungsmails() if mailart(m) == "Einladung"][:3]:
            self.rechts.addWidget(text(f"Mögliche Einladung vom {tag(m['datum'])}: {m['betreff']}", CaptionLabel, umbruch=True))
        if not self.rechts.count():
            self.rechts.addWidget(text("Nichts offen. Hier erscheinen fertige Mappen und Bewerbungen, bei denen du "
                                       "nachfassen kannst.", still=True, umbruch=True))

    def _start(self, e):
        """Was zum Loslegen noch fehlt."""
        leeren(self.start)
        offen = []
        if not e.profiltext or not e.lebenslauf:
            k = PrimaryPushButton(FluentIcon.FOLDER_ADD, "ZIP einlesen")
            k.clicked.connect(self.fenster.zip_waehlen)
            offen.append(("Unterlagen einlesen", "ZIP mit Lebenslauf, Zeugnissen und Unterschrift auswählen oder ins Fenster ziehen.", k))
        elif not self.kern.gmail_bereit():
            k = PushButton(FluentIcon.MAIL, "Gmail verbinden")
            k.clicked.connect(lambda: self.fenster.einstellung("konten"))
            offen.append(("Gmail verbinden", "Dann erkennt Jobradar, wo du dich schon beworben hast, und verschickt Bewerbungen direkt.", k))
        for titel, hinweis, k in offen:
            self.start.addWidget(karte(zeile((spalte(text(titel, StrongBodyLabel), text(hinweis, still=True, umbruch=True),
                                                     abstand=2), 1), k, abstand=16)))
