"""Farben und kleine Bausteine der Oberfläche."""
import re
from datetime import date, datetime

from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FlowLayout, FluentIcon, InfoBar, InfoBarIcon, InfoBarPosition, LineEdit,
                            SimpleCardWidget, SubtitleLabel, TransparentToolButton, isDarkTheme)

from .start import logo  # noqa: F401

AKZENT = "#D9480F"
STATUS = {"neu": "Neu", "interessant": "Vorgemerkt", "beworben": "Beworben", "antwort": "Im Gespräch",
          "absage": "Absage", "ausgeblendet": "Verworfen"}
OFFLINE = "Nicht mehr online"
STATUSFARBE = {"neu": "#6B7280", "interessant": "#B7791F", "beworben": "#2563EB", "antwort": "#15803D",
               "absage": "#B91C1C", "ausgeblendet": "#6B7280"}
STATUSBILD = {"neu": FluentIcon.TAG, "interessant": FluentIcon.HEART, "beworben": FluentIcon.SEND,
              "antwort": FluentIcon.CHAT, "absage": FluentIcon.CLOSE, "ausgeblendet": FluentIcon.DELETE}


def textfarbe() -> QColor:
    return QColor("#F5F5F5" if isDarkTheme() else "#1B1B1B")


def leise() -> QColor:
    return QColor("#A8A8A8" if isDarkTheme() else "#5F6368")


def notenfarbe(note: int) -> QColor:
    hell, dunkel = (("#15803D", "#4ADE80") if note >= 80 else ("#B45309", "#FBBF24") if note >= 60 else
                    ("#6B7280", "#9CA3AF"))
    return QColor(dunkel if isDarkTheme() else hell)


def schrift(px: int, fett: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI", "Inter", "Noto Sans"])
    f.setPixelSize(px)
    f.setWeight(QFont.DemiBold if fett else QFont.Normal)
    return f


def text(inhalt="", art=BodyLabel, still=False, umbruch=False, waehlbar=False):
    """Beschriftung ohne HTML: Titel und Firmen kommen von fremden Seiten."""
    t = art()
    t.setTextFormat(Qt.PlainText)
    t.setText(inhalt)
    if still:
        t.setTextColor(QColor("#5F6368"), QColor("#A8A8A8"))
    if umbruch:
        t.setWordWrap(True)
        t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        t.setMinimumWidth(60)
    if waehlbar:
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return t


def zeile(*teile, abstand=8, rand=(0, 0, 0, 0)) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(abstand)
    h.setContentsMargins(*rand)
    fuellen(h, teile)
    return h


def spalte(*teile, abstand=8, rand=(0, 0, 0, 0)) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(abstand)
    v.setContentsMargins(*rand)
    fuellen(v, teile)
    return v


def fuellen(anordnung, teile):
    for t in teile:
        if t is None:
            anordnung.addStretch(1)
        elif isinstance(t, int):
            anordnung.addSpacing(t)
        elif isinstance(t, QWidget):
            anordnung.addWidget(t)
        elif isinstance(t, tuple):
            (anordnung.addWidget if isinstance(t[0], QWidget) else anordnung.addLayout)(t[0], t[1])
        else:
            anordnung.addLayout(t)


def leeren(anordnung):
    while anordnung.count():
        teil = anordnung.takeAt(0)
        w = teil if isinstance(teil, QWidget) else teil.widget()  # FlowLayout gibt das Widget selbst zurück
        if w:
            w.hide()
            w.deleteLater()
        elif teil.layout():
            leeren(teil.layout())


def karte(*teile, rand=(18, 16, 18, 16), abstand=8) -> SimpleCardWidget:
    k = SimpleCardWidget()
    k.setBorderRadius(8)
    k.setLayout(spalte(*teile, rand=rand, abstand=abstand))
    return k


class Schild(QLabel):
    """Kleine farbige Marke, zum Beispiel der Status."""

    def __init__(self, inhalt="", farbe="#6B7280", eltern=None):
        super().__init__(eltern)
        self.setTextFormat(Qt.PlainText)
        self.setFont(schrift(12, True))
        self.setContentsMargins(9, 3, 9, 3)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.farbe = QColor(farbe)
        self.setText(inhalt)

    def setzen(self, inhalt, farbe):
        self.farbe = QColor(farbe)
        self.setText(inhalt)
        self.setVisible(bool(inhalt))
        self.adjustSize()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        marke(p, QRectF(self.rect()), self.text(), self.farbe, self.font())


def marke(p: QPainter, r: QRectF, inhalt: str, farbe: QColor, font: QFont):
    grund = QColor(farbe)
    grund.setAlpha(60 if isDarkTheme() else 28)
    p.setPen(Qt.NoPen)
    p.setBrush(grund)
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    p.setFont(font)
    p.setPen(QColor(farbe).lighter(165) if isDarkTheme() else farbe)
    p.drawText(r, Qt.AlignCenter, inhalt)


class Note(QWidget):
    """Note als Ring."""

    def __init__(self, groesse=56, eltern=None):
        super().__init__(eltern)
        self.setFixedSize(groesse, groesse)
        self.wert = 0

    def setzen(self, wert: int):
        self.wert = wert
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ring(p, QRectF(self.rect()), self.wert)


def ring(p: QPainter, r: QRectF, wert: int):
    from PySide6.QtGui import QPen
    breite = max(3.0, r.width() / 14)
    innen = r.adjusted(breite, breite, -breite, -breite)
    farbe = notenfarbe(wert)
    spur = QColor(farbe)
    spur.setAlpha(45)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(spur, breite))
    p.drawEllipse(innen)
    p.setPen(QPen(farbe, breite, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(innen, 90 * 16, -int(360 * 16 * wert / 100))
    p.setPen(textfarbe())
    p.setFont(schrift(int(r.width() * 0.33), True))
    p.drawText(r, Qt.AlignCenter, str(wert))


class Marken(QWidget):
    """Liste kurzer Begriffe: tippen und Eingabetaste fügt hinzu, das Kreuz entfernt."""
    geaendert = Signal()

    def __init__(self, begriffe=(), hinweis="Hinzufügen und Eingabetaste", eltern=None):
        super().__init__(eltern)
        self.liste = []
        self.feld = LineEdit(self)
        self.feld.setPlaceholderText(hinweis)
        self.feld.setClearButtonEnabled(True)
        self.feld.returnPressed.connect(self._neu)
        self.flaeche = QWidget(self)
        self.fluss = FlowLayout(self.flaeche)
        self.fluss.setContentsMargins(0, 0, 0, 0)
        self.fluss.setHorizontalSpacing(6)
        self.fluss.setVerticalSpacing(6)
        self.setLayout(spalte(self.feld, self.flaeche))
        self.setzen(begriffe)

    def _neu(self):
        neu = [t.strip() for t in re.split(r"[;,\n]", self.feld.text()) if t.strip()]
        self.feld.clear()
        self.ergaenzen(neu)

    def ergaenzen(self, neu):
        neu = [n for n in neu if n.lower() not in {b.lower() for b in self.liste}]
        if neu:
            self.setzen([*self.liste, *neu])
            self.geaendert.emit()

    def setzen(self, begriffe):
        self.liste = list(dict.fromkeys(begriffe))
        while self.fluss.count():
            teil = self.fluss.takeAt(0)
            teil = teil if isinstance(teil, QWidget) else teil.widget()
            teil.hide()
            teil.deleteLater()
        for b in self.liste:
            self.fluss.addWidget(self._marke(b))
        self.flaeche.setVisible(bool(self.liste))
        self.updateGeometry()

    def _marke(self, begriff):
        f = QFrame(self.flaeche)
        f.setObjectName("marke")
        f.setStyleSheet("#marke{background:rgba(128,128,128,0.14);border-radius:13px;}")
        weg = TransparentToolButton(FluentIcon.CLOSE, f)
        weg.setFixedSize(20, 20)
        from PySide6.QtCore import QSize
        weg.setIconSize(QSize(8, 8))
        weg.setToolTip("Entfernen")
        weg.clicked.connect(lambda: self._weg(begriff))
        f.setLayout(zeile(text(begriff, CaptionLabel), weg, abstand=2, rand=(11, 3, 4, 3)))
        return f

    def _weg(self, begriff):
        self.setzen([b for b in self.liste if b != begriff])
        self.geaendert.emit()


class Auswahl(ComboBox):
    """Ein „&“ im Text soll ein „&“ bleiben und kein Tastenkürzel werden."""

    def setText(self, inhalt):
        super().setText(inhalt.replace("&", "&&"))


class Teileliste(QWidget):
    """Liste zum An- und Abhaken, mit Pfeilen für die Reihenfolge."""
    geaendert = Signal()

    def __init__(self, eintraege=(), ordnen=True, eltern=None):
        super().__init__(eltern)
        self.ordnen, self.eintraege = ordnen, []
        self.setLayout(spalte(abstand=2))
        self.setzen(eintraege)

    def setzen(self, eintraege):
        """eintraege: (Kennung, Beschriftung, an) oder (Kennung, Beschriftung, an, Erklärung)"""
        self.eintraege = [list(z) for z in eintraege]
        leeren(self.layout())
        for n, (k, name, an, *mehr) in enumerate(self.eintraege):
            h = CheckBox(name.replace("&", "&&"))
            h.setChecked(an)
            h.stateChanged.connect(lambda _, n=n, h=h: self._haken(n, h.isChecked()))
            reihe = [h]
            if mehr and mehr[0]:
                reihe.append(text(mehr[0], CaptionLabel, still=True))
            reihe.append(None)
            if self.ordnen:
                for bild, um, hinweis in ((FluentIcon.UP, -1, "Nach oben"), (FluentIcon.DOWN, 1, "Nach unten")):
                    b = TransparentToolButton(bild)
                    b.setFixedSize(26, 26)
                    b.setToolTip(hinweis)
                    b.setEnabled(0 <= n + um < len(self.eintraege))
                    b.clicked.connect(lambda *_, n=n, um=um: self._schieben(n, um))
                    reihe.append(b)
            w = QWidget()
            w.setLayout(zeile(*reihe, abstand=4))
            w.setFixedHeight(28)
            self.layout().addWidget(w)

    def _haken(self, n, an):
        self.eintraege[n][2] = an
        self.geaendert.emit()

    def _schieben(self, n, um):
        self.eintraege.insert(n + um, self.eintraege.pop(n))
        self.setzen(self.eintraege)
        self.geaendert.emit()

    def an(self) -> list:
        return [z[0] for z in self.eintraege if z[2]]


def teile_eintraege(teile: list) -> list:
    """Bestandteile der Mappe, gewählte zuerst und in ihrer Reihenfolge."""
    from ..mappe import TEILE
    return [(k, TEILE[k], k in teile) for k in [*(t for t in teile if t in TEILE), *(t for t in TEILE if t not in teile)]]


def wahlfeld(werte, wert, breite=210):
    """Auswahlfeld mit (Kennung, Beschriftung)"""
    c = Auswahl()
    c.setFixedWidth(breite)
    for k, t in werte:
        c.addItem(t, userData=k)
    c.setCurrentIndex(max(0, next((i for i, (k, _) in enumerate(werte) if k == wert), 0)))
    return c


def vorschaubild(datei, breite: int):
    """Erste Seite einer PDF oder ein Bild als kleine Vorschau, leer wenn nicht lesbar."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QPixmap
    from PySide6.QtPdf import QPdfDocument
    if str(datei).lower().endswith(".pdf"):
        d = QPdfDocument(None)
        d.load(str(datei))
        if not d.pageCount():
            return QPixmap()
        m = d.pagePointSize(0)
        bild = d.render(0, QSize(breite * 2, int(breite * 2 * m.height() / max(1, m.width()))))
        d.close()
        weiss = QPixmap(bild.size())
        weiss.fill(QColor("white"))
        p = QPainter(weiss)
        p.drawImage(0, 0, bild)
        p.end()
    else:
        weiss = QPixmap(str(datei))
        if weiss.isNull():
            return weiss
        weiss = weiss.scaledToWidth(breite * 2, Qt.SmoothTransformation)
    weiss.setDevicePixelRatio(2)
    return weiss


class Leer(QWidget):
    """Hinweis, wenn eine Seite noch nichts zeigt."""

    def __init__(self, bild, titel, hinweis, knopf=None):
        super().__init__()
        from qfluentwidgets import IconWidget
        i = IconWidget(bild)
        i.setFixedSize(40, 40)
        self.titel, self.hinweis = text(titel, SubtitleLabel), text(hinweis, still=True)
        for t in (self.titel, self.hinweis):
            t.setAlignment(Qt.AlignCenter)
        self.hinweis.setWordWrap(True)
        self.hinweis.setFixedWidth(420)
        v = spalte(None, abstand=10)
        v.addWidget(i, 0, Qt.AlignHCenter)
        v.addWidget(self.titel, 0, Qt.AlignHCenter)
        v.addWidget(self.hinweis, 0, Qt.AlignHCenter)
        if knopf:
            v.addWidget(knopf, 0, Qt.AlignHCenter)
        v.addStretch(1)
        self.setLayout(v)

    def showEvent(self, ereignis):
        super().showEvent(ereignis)
        self.passen()

    def passen(self):
        self.hinweis.setFixedHeight(self.hinweis.heightForWidth(420))


def kopf(titel: str, hinweis: str = "", *rechts):
    from qfluentwidgets import TitleLabel
    links = spalte(text(titel, TitleLabel), *([text(hinweis, still=True)] if hinweis else []), abstand=2)
    return zeile(links, None, *rechts)


def hinweis(eltern, titel, inhalt="", art="success", dauer=3500, knopf=None):
    bild = {"success": InfoBarIcon.SUCCESS, "info": InfoBarIcon.INFORMATION, "warning": InfoBarIcon.WARNING}.get(art, InfoBarIcon.ERROR)
    for alt in eltern.findChildren(InfoBar):  # nur die neueste, sonst stapeln sie sich über dem Inhalt
        alt.close()
    leiste = InfoBar(bild, titel, inhalt, duration=dauer, position=InfoBarPosition.BOTTOM_RIGHT, parent=eltern)
    for feld in (leiste.titleLabel, leiste.contentLabel):
        feld.setTextFormat(Qt.PlainText)
    if knopf:
        leiste.addWidget(knopf)
        knopf.clicked.connect(leiste.close)
        leiste.adjustSize()
    leiste.show()
    return leiste


def adresse_oeffnen(url: str) -> bool:
    return url.lower().startswith(("https://", "http://")) and QDesktopServices.openUrl(QUrl(url))


def datei_oeffnen(pfad) -> bool:
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(pfad)))


def kopieren(inhalt: str):
    QGuiApplication.clipboard().setText(inhalt)


def tag(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if len(iso or "") >= 10 else ""


def vor(iso: str) -> str:
    try:
        tage = (date.today() - date.fromisoformat(iso[:10])).days
    except (ValueError, TypeError):
        return ""
    return "heute" if tage <= 0 else "gestern" if tage == 1 else f"vor {tage} Tagen"


def zeitpunkt(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d.%m. %H:%M") if iso else ""


