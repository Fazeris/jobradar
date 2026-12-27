"""Seite „Stellen“: Liste mit Filtern links, Details rechts."""
import html
import re
from datetime import date, datetime

from PySide6.QtCore import QAbstractListModel, QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QListView, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QToolTip, QWidget
from qfluentwidgets import (CaptionLabel, ComboBox, DropDownPushButton, FlowLayout, FluentIcon, IndeterminateProgressBar, PlainTextEdit,
                            PrimaryPushButton, PushButton, RoundMenu, Action, SearchLineEdit, SegmentedWidget,
                            SmoothScrollDelegate, SubtitleLabel, TextBrowser, TogglePushButton, TransparentToolButton,
                            isDarkTheme, qconfig, themeColor)

from .. import ansicht
from ..bewertung import BEHOERDE
from ..ki import JE_MAPPE
from ..modell import normal
from .menue import stellenmenue
from .stil import (OFFLINE, STATUS, STATUSBILD, STATUSFARBE, Leer, Note, Schild, karte, leise, marke, ring, schrift, spalte, text,
                   tag, textfarbe, vor, zeile, zeitpunkt)

ZEILE = Qt.UserRole + 1


def _absatz(z: str) -> str:
    """Einfache Auszeichnung der Arbeitsagentur (## Titel, **fett**, * Punkt) als HTML. z ist schon maskiert."""
    if re.match(r"#+ ", z):
        return f"<b>{z.lstrip('# ').replace('**', '')}</b>"
    z = re.sub(r"^[*•·-]+ +", "•&nbsp; ", z)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", z).replace("**", "")


class Modell(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.zeilen = []

    def rowCount(self, _=QModelIndex()):
        return len(self.zeilen)

    def data(self, i, rolle=Qt.DisplayRole):
        if not i.isValid():
            return None
        z = self.zeilen[i.row()]
        if rolle == ZEILE:
            return z
        if rolle in (Qt.DisplayRole, Qt.AccessibleTextRole):
            return f"{z['titel']}, {z['firma']}, Note {z['note']}"
        return None

    def setzen(self, zeilen):
        self.beginResetModel()
        self.zeilen = zeilen
        self.endResetModel()


class Zeichner(QStyledItemDelegate):
    HOEHE = 82

    def sizeHint(self, *_):
        return QSize(200, self.HOEHE)

    def paint(self, p: QPainter, o, i):
        z = i.data(ZEILE)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 2, -10, -2)
        gewaehlt, drueber = o.state & QStyle.State_Selected, o.state & QStyle.State_MouseOver
        dunkel = isDarkTheme()
        if gewaehlt or drueber:
            grund = QColor(255, 255, 255, 22 if gewaehlt else 11) if dunkel else QColor(0, 0, 0, 15 if gewaehlt else 7)
            p.setPen(Qt.NoPen)
            p.setBrush(grund)
            p.drawRoundedRect(r, 8, 8)
        if gewaehlt:
            p.setBrush(themeColor())
            p.drawRoundedRect(QRectF(r.left(), r.top() + 24, 3, r.height() - 48), 1.5, 1.5)
        ring(p, QRectF(r.left() + 14, r.top() + 17, 44, 44), z["note"])
        links, breite = r.left() + 72, r.width() - 84
        f = schrift(14, True)
        p.setFont(f)
        p.setPen(textfarbe())
        p.drawText(QRectF(links, r.top() + 8, breite, 21), Qt.AlignVCenter,
                   QFontMetrics(f).elidedText(z["titel"], Qt.ElideRight, int(breite)))
        f = schrift(12)
        p.setFont(f)
        p.setPen(leise())
        p.drawText(QRectF(links, r.top() + 29, breite, 18), Qt.AlignVCenter, QFontMetrics(f).elidedText(
            " · ".join(t for t in (z["firma"], z["ort"]) if t), Qt.ElideRight, int(breite)))
        marken = [(OFFLINE, "#B91C1C")] if z["weg"] else []
        if z["status"] != "neu":
            marken.append((STATUS[z["status"]], STATUSFARBE[z["status"]]))
        if z["mappe"]:
            marken.append(("Mappe", "#7C3AED"))
        if z["bewerbung"].startswith("Firma"):
            marken.append(("Firma bekannt", "#B45309"))
        if z["remote"]:
            marken.append(("Homeoffice", "#0E7490"))
        if z["gehalt"]:
            marken.append((z["gehalt"].replace(" (je Jahr)", "/Jahr").replace(" (je Monat)", "/Monat"), "#4B5563"))
        marken.append((vor(z["datum"] or z["gefunden"]), "#6B7280"))
        f = schrift(11, True)
        m, x = QFontMetrics(f), links
        for inhalt, farbe in marken:
            b = m.horizontalAdvance(inhalt) + 16
            if inhalt and x + b <= links + breite:
                marke(p, QRectF(x, r.top() + 51, b, 19), inhalt, QColor(farbe), f)
                x += b + 5
        if drueber:
            x = kreuz(o.rect)
            p.setBrush(QColor(128, 128, 128, 50))
            p.setPen(Qt.NoPen)
            p.drawEllipse(x)
            p.setPen(QPen(textfarbe(), 1.6))
            m = x.adjusted(8, 8, -8, -8)
            p.drawLine(m.topLeft(), m.bottomRight())
            p.drawLine(m.topRight(), m.bottomLeft())
        p.restore()


def kreuz(zeile) -> QRectF:
    """Fläche zum Verwerfen rechts in der Zeile"""
    return QRectF(zeile.right() - 44, zeile.top() + 42, 26, 26)


class Liste(QListView):
    def __init__(self, seite):
        super().__init__()
        self.seite = seite
        self.setItemDelegate(Zeichner(self))
        self.setSelectionMode(QListView.ExtendedSelection)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setFrameShape(QListView.NoFrame)
        self.setStyleSheet("QListView{background:transparent;border:none;outline:none;}")
        self.weich = SmoothScrollDelegate(self)

    def ids(self) -> list:
        return [i.data(ZEILE)["id"] for i in sorted(self.selectedIndexes(), key=lambda i: i.row())]

    def contextMenuEvent(self, ev):
        i = self.indexAt(ev.pos())
        if i.isValid():
            if not self.selectionModel().isSelected(i):
                self.setCurrentIndex(i)
            stellenmenue(self.seite.fenster, self.ids()).exec(ev.globalPos())

    def _auf_kreuz(self, ev):
        i = self.indexAt(ev.position().toPoint())
        return i if i.isValid() and ev.button() == Qt.LeftButton and kreuz(self.visualRect(i)).contains(ev.position()) else None

    def mousePressEvent(self, ev):
        i = self._auf_kreuz(ev)
        if not i:
            return super().mousePressEvent(ev)
        z = i.data(ZEILE)
        self.seite.fenster.status([z["id"]], "neu" if z["status"] == "ausgeblendet" else "ausgeblendet")

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.ids() and not self._auf_kreuz(ev):
            self.seite.detail.reiter.setCurrentItem("anzeige")

    def viewportEvent(self, ev):
        if ev.type() == QEvent.ToolTip:
            i = self.indexAt(ev.pos())
            if i.isValid() and kreuz(self.visualRect(i)).contains(ev.pos()):
                QToolTip.showText(ev.globalPos(), "Verwerfen oder zurückholen")
                return True
        return super().viewportEvent(ev)

    def keyPressEvent(self, ev):
        ids, f = self.ids(), self.seite.fenster
        if ids and ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            f.versenden(ids[0]) if ev.modifiers() & Qt.ControlModifier else self.seite.detail.reiter.setCurrentItem("anzeige")
        elif ids and ev.key() == Qt.Key_B and ev.modifiers() & Qt.ControlModifier:
            f.anzeige(ids[0])
        elif ids and ev.key() == Qt.Key_Delete:
            f.status(ids, "ausgeblendet")
        elif ids and ev.key() == Qt.Key_M and ev.modifiers() & Qt.ControlModifier:
            f.mappe_bauen(ids)
        else:
            super().keyPressEvent(ev)


class Stellen(QWidget):
    def __init__(self, fenster):
        super().__init__(fenster)
        self.setObjectName("stellen")
        self.fenster, self.kern = fenster, fenster.kern
        self.suche = SearchLineEdit()
        self.suche.setPlaceholderText("Titel, Firma oder Ort (Strg+F)")
        self.warten = QTimer(self, singleShot=True, interval=140)
        self.warten.timeout.connect(self.auffrischen)
        self.suche.textChanged.connect(lambda _: self.warten.start())
        self.zaehler = text("", CaptionLabel, still=True)
        self.w_status, self.w_sortierung = ComboBox(), ComboBox()
        self.w_status.addItems(["Alle", *STATUS.values(), OFFLINE])
        self.w_sortierung.addItems(ansicht.SORTIERUNG)
        self.w_sortierung.setCurrentText(self.kern.e.sortierung)
        self.w_status.currentTextChanged.connect(lambda _: self.auffrischen())
        self.w_sortierung.currentTextChanged.connect(self._sortieren)
        self.filter = {}
        for name, hinweis in (("Passend", "Nur ab deiner Mindestnote"), ("Homeoffice", "Homeoffice oder remote"),
                              ("Öffentlicher Dienst", "Behörden und Körperschaften"),
                              ("Mit Mailadresse", "Bewerbung direkt per Mail möglich"),
                              ("Neu heute", "Heute gefunden")):
            b = self.filter[name] = TogglePushButton(name)
            b.setToolTip(hinweis)
            b.setFixedHeight(28)
            b.setFont(schrift(12))
            b.toggled.connect(lambda _: self.auffrischen())
        self.filter["Passend"].blockSignals(True)
        self.filter["Passend"].setChecked(self.kern.e.mindestnote_anzeigen)
        self.filter["Passend"].blockSignals(False)
        neu = TransparentToolButton(FluentIcon.ADD)
        neu.setToolTip("Stelle von LinkedIn, Indeed oder woanders einfügen (Strg+N)")
        neu.clicked.connect(fenster.stelle_einfuegen)
        streifen = QWidget()
        fluss = FlowLayout(streifen)
        fluss.setContentsMargins(0, 0, 0, 0)
        fluss.setHorizontalSpacing(6)
        fluss.setVerticalSpacing(6)
        for b in self.filter.values():
            fluss.addWidget(b)
        self.modell, self.liste = Modell(), Liste(self)
        self.liste.setModel(self.modell)
        self.liste.selectionModel().selectionChanged.connect(lambda *_: self._zeigen())
        self.leer = Leer(FluentIcon.SEARCH, "Keine Stelle passt zu den Filtern",
                         "Filter „Passend“ ausschalten oder den Suchtext leeren.")
        self.stapel = QStackedWidget()
        self.stapel.addWidget(self.liste)
        self.stapel.addWidget(self.leer)
        links = QWidget()
        links.setMinimumWidth(340)
        links.setLayout(spalte(zeile((self.suche, 1), neu), zeile((self.w_status, 1), (self.w_sortierung, 1)), streifen,
                               self.zaehler, (self.stapel, 1), rand=(0, 0, 6, 0)))
        self.detail = Detail(fenster)
        teiler = QSplitter(Qt.Horizontal)
        teiler.addWidget(links)
        teiler.addWidget(self.detail)
        teiler.setStretchFactor(0, 5)
        teiler.setStretchFactor(1, 7)
        teiler.setSizes([440, 640])
        teiler.setChildrenCollapsible(False)
        teiler.setStyleSheet("QSplitter::handle{background:transparent;}")
        self.setLayout(spalte(teiler, rand=(24, 20, 24, 20)))
        self.kern.geaendert.connect(self.auffrischen)
        self.auffrischen()

    def _sortieren(self, nach):
        self.kern.e.sortierung = nach
        self.kern.e.speichern(self.kern.ordner)
        self.auffrischen()
        self.liste.scrollToTop()

    def auffrischen(self):
        e, heute = self.kern.e, date.today()
        status = {OFFLINE: "weg", **{v: k for k, v in STATUS.items()}}.get(self.w_status.currentText(), "")
        an = {k for k, b in self.filter.items() if b.isChecked()}
        if e.mindestnote_anzeigen != ("Passend" in an):
            e.mindestnote_anzeigen = "Passend" in an
            e.speichern(self.kern.ordner)
        funde = self.kern.speicher.liste(status, e.mindestnote if "Passend" in an else 0)
        if "Homeoffice" in an:
            funde = [z for z in funde if z["remote"] or re.search(r"home ?office|remote|mobiles arbeiten|telearbeit",
                                                                  normal(z["titel"] + " " + z["beschreibung"]))]
        if "Öffentlicher Dienst" in an:
            funde = [z for z in funde if BEHOERDE.search(normal(z["firma"]))]
        if "Mit Mailadresse" in an:
            funde = [z for z in funde if self.kern.kontakt(z)]
        if "Neu heute" in an:
            funde = [z for z in funde if z["gefunden"][:10] == heute.isoformat()]
        funde = ansicht.auswahl(funde, e, self.suche.text(), heute)
        gewaehlt, stand = set(self.liste.ids()), self.liste.verticalScrollBar().value()
        zeile_vorher = self.liste.currentIndex().row()
        self.liste.selectionModel().blockSignals(True)
        self.modell.setzen(funde)
        self.liste.selectionModel().blockSignals(False)
        treffer = [n for n, z in enumerate(funde) if z["id"] in gewaehlt]
        if funde and not treffer:
            treffer = [max(0, min(zeile_vorher, len(funde) - 1))]
        self._waehlen(treffer)
        self.liste.verticalScrollBar().setValue(stand)
        self.stapel.setCurrentIndex(0 if funde else 1)
        letzte = zeitpunkt(self.kern.speicher.merker("letzter_scan"))
        letzte = f"letzte Suche {letzte}" if letzte else "noch keine Suche"
        self.zaehler.setText(f"{len(funde)} Stelle{'' if len(funde) == 1 else 'n'} · {letzte}")
        self._zeigen()

    def _waehlen(self, nummern):
        wahl = QItemSelection()
        for n in nummern:
            wahl.select(self.modell.index(n), self.modell.index(n))
        auswahl = self.liste.selectionModel()
        if nummern:
            auswahl.setCurrentIndex(self.modell.index(nummern[0]), QItemSelectionModel.NoUpdate)
        auswahl.select(wahl, QItemSelectionModel.ClearAndSelect)

    def zeige(self, id_: int):
        """Diese Stelle auswählen, notfalls die Filter lösen."""
        def suchen():
            return next((n for n, z in enumerate(self.modell.zeilen) if z["id"] == id_), None)
        if suchen() is None:
            for w in (self.suche, self.w_status, *self.filter.values()):
                w.blockSignals(True)
            self.suche.clear()
            for b in self.filter.values():
                b.setChecked(False)
            s = self.kern.speicher.eine(id_)
            self.w_status.setCurrentText(STATUS["ausgeblendet"] if s and s["status"] == "ausgeblendet"
                                         else OFFLINE if s and s["weg"] else "Alle")
            for w in (self.suche, self.w_status, *self.filter.values()):
                w.blockSignals(False)
            self.auffrischen()
        n = suchen()
        if n is not None:
            self._waehlen([n])
            self.liste.scrollTo(self.modell.index(n), QListView.PositionAtCenter)
            self.liste.setFocus()

    def _zeigen(self):
        ids = self.liste.ids()
        self.detail.zeigen(self.kern.speicher.eine(ids[0]) if len(ids) == 1 else None, len(ids))


class Detail(QStackedWidget):
    REITER = (("anzeige", "Anzeige"), ("passung", "Passung"), ("notiz", "Notiz"), ("verlauf", "Verlauf"))

    def __init__(self, fenster):
        super().__init__()
        self.fenster, self.kern, self.s = fenster, fenster.kern, None
        self.stand = {}
        self.note, self.titel, self.meta = Note(58), text("", SubtitleLabel, umbruch=True), text("", still=True, umbruch=True)
        self.schild, self.hinweis = Schild(), text("", CaptionLabel, umbruch=True)
        self.hinweis.setTextColor(QColor("#B45309"), QColor("#FBBF24"))
        self.k_mappe, self.k_senden = PrimaryPushButton(FluentIcon.ADD_TO, "Mappe bauen"), PushButton(FluentIcon.SEND, "Bewerben")
        self.k_anzeige = PushButton(FluentIcon.LINK, "Im Browser öffnen")
        self.k_weg = PushButton(FluentIcon.DELETE, "Verwerfen")
        self.k_weg.setToolTip("Passt nicht (Entf). Lässt sich rückgängig machen.")
        self.k_weg.clicked.connect(lambda: fenster.status([self.s["id"]], "neu" if self.s["status"] == "ausgeblendet" else "ausgeblendet"))
        self.k_status = DropDownPushButton(FluentIcon.TAG, "Status")
        self.k_mehr = TransparentToolButton(FluentIcon.MORE)
        self.k_mehr.setToolTip("Mehr (auch per Rechtsklick)")
        self.k_mappe.clicked.connect(self._mappe)
        self.k_senden.clicked.connect(lambda: fenster.versenden(self.s["id"]))
        self.k_anzeige.clicked.connect(lambda: fenster.anzeige(self.s["id"]))
        self.k_mehr.clicked.connect(lambda: stellenmenue(fenster, [self.s["id"]]).exec(
            self.k_mehr.mapToGlobal(self.k_mehr.rect().bottomLeft())))
        self.baustand, self.balken = text("", CaptionLabel, still=True), IndeterminateProgressBar(start=False)
        self.k_ohne = PushButton("Ohne Gemini fertig bauen")
        self.k_ohne.setToolTip("Nimmt sofort die Textbausteine, dauert etwa eine Sekunde")
        self.k_ohne.clicked.connect(self.kern.ohne_gemini)
        self.takt = QTimer(self, interval=1000)
        self.takt.timeout.connect(self._bauzeile)
        self.reiter = SegmentedWidget()
        for k, name in self.REITER:
            self.reiter.addItem(k, name)
        self.reiter.currentItemChanged.connect(self._reiter)
        qconfig.themeChanged.connect(lambda *_: self.s and self._reiter(self.reiter.currentRouteKey() or "anzeige", False))
        self.browser = TextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setFont(schrift(14))
        self.f_notiz = PlainTextEdit()
        self.f_notiz.setPlaceholderText("Telefonat, Ansprechpartner, Gehalt, Termin …")
        self.notieren = QTimer(self, singleShot=True, interval=500)
        self.notieren.timeout.connect(self._notiz_sichern)
        self.f_notiz.textChanged.connect(self.notieren.start)
        self.inhalt = QStackedWidget()
        self.inhalt.addWidget(self.browser)
        self.inhalt.addWidget(self.f_notiz)
        oben = zeile(self.note, (spalte(self.titel, self.meta, zeile(self.schild, None), self.hinweis, abstand=5), 1), self.k_mehr,
                     abstand=16)
        oben.setAlignment(self.note, Qt.AlignTop)
        oben.setAlignment(self.k_mehr, Qt.AlignTop)
        leiste = QWidget()
        fluss = FlowLayout(leiste)
        fluss.setContentsMargins(0, 0, 0, 0)
        for w in (self.k_mappe, self.k_senden, self.k_weg, self.k_status, self.k_anzeige):
            fluss.addWidget(w)
        k = karte(oben, 4, leiste, zeile((self.baustand, 1), self.k_ohne), self.balken,
                  4, zeile(self.reiter, None), (self.inhalt, 1), rand=(22, 20, 22, 18), abstand=8)
        self.nichts = Leer(FluentIcon.SEARCH, "Keine Stelle ausgewählt", "Links eine Stelle anklicken.")
        self.addWidget(k)
        self.addWidget(self.nichts)
        self.reiter.setCurrentItem("anzeige")
        self.kern.baustand.connect(self._baustand)

    def zeigen(self, s, anzahl=1):
        if self.notieren.isActive():
            self._notiz_sichern()
        wechsel = not (s and self.s and s["id"] == self.s["id"])
        self.s = s
        if not s:
            self.nichts.titel.setText(f"{anzahl} Stellen ausgewählt" if anzahl > 1 else "Keine Stelle ausgewählt")
            self.nichts.hinweis.setText("Rechtsklick auf die Auswahl: Status setzen, Mappen bauen oder verwerfen."
                                        if anzahl > 1 else "Links eine Stelle anklicken.")
            self.nichts.passen()
            self.setCurrentIndex(1)
            return
        self.setCurrentIndex(0)
        self.note.setzen(s["note"])
        self.titel.setText(s["titel"])
        self.meta.setText("  ·  ".join(t for t in (s["firma"], s["ort"], "Homeoffice" if s["remote"] else "", s["gehalt"],
                                                 s["quelle"], vor(s["datum"] or s["gefunden"])) if t))
        self.schild.setzen(STATUS[s["status"]], STATUSFARBE[s["status"]])
        h = s["bewerbung"]
        h = f"Bei dieser Firma schon beworben, Mail vom {h[7:]}" if h.startswith("Firma") else h
        if s["weg"]:
            h = f"Die Anzeige ist nicht mehr online, bemerkt am {tag(s['weg'])}." + (f"\n{h}" if h else "")
        self.hinweis.setText(h)
        self.hinweis.setVisible(bool(h))
        self.k_mappe.setText("Mappe ansehen" if s["mappe"] else "Mappe bauen")
        self.k_mappe.setIcon(FluentIcon.DOCUMENT if s["mappe"] else FluentIcon.ADD_TO)
        self.k_anzeige.setEnabled(bool(s["url"]))
        self.k_weg.setText("Zurückholen" if s["status"] == "ausgeblendet" else "Verwerfen")
        self.k_status.setText(STATUS[s["status"]])
        m = RoundMenu(parent=self)
        for k, name in STATUS.items():
            m.addAction(Action(STATUSBILD[k], name, triggered=lambda *_, k=k: self.fenster.status([self.s["id"]], k)))
        self.k_status.setMenu(m)
        self._bauzeile()
        if wechsel:
            self.f_notiz.blockSignals(True)
            self.f_notiz.setPlainText(s["notiz"])
            self.f_notiz.blockSignals(False)
        self._reiter(self.reiter.currentRouteKey() or "anzeige", wechsel)

    def _reiter(self, name, oben=True):
        if not self.s:
            return
        self.inhalt.setCurrentIndex(1 if name == "notiz" else 0)
        if name == "notiz":
            return
        stand = self.browser.verticalScrollBar().value()
        self.browser.setHtml({"anzeige": self._anzeige, "passung": self._passung, "verlauf": self._verlauf}[name]())
        self.browser.verticalScrollBar().setValue(0 if oben else stand)

    def _treffer(self):
        t = f" {normal(self.s['titel'] + ' ' + self.s['beschreibung'])} "
        return [k for k in self.kern.e.kenntnisse if normal(k) and f" {normal(k)} " in t]

    def _anzeige(self) -> str:
        roh = self.s["beschreibung"]
        if not roh:
            return "<p>Zu dieser Stelle ist kein Text geladen. Mit „Im Browser öffnen“ geht es zur Seite.</p>"
        inhalt = html.escape(roh)
        farbe = "#5C3A1C" if isDarkTheme() else "#FFE3D1"
        worte = sorted((html.escape(k) for k in self._treffer()), key=len, reverse=True)
        if worte:
            inhalt = re.sub(r"(?<!\w)(" + "|".join(map(re.escape, worte)) + r")(?!\w)",
                            rf'<span style="background-color:{farbe}">\1</span>', inhalt, flags=re.I)
        return "".join(f'<p style="margin:0 0 8px 0;line-height:145%">{_absatz(z.strip())}</p>'
                       for z in inhalt.split("\n") if z.strip(" *#-_"))

    def _passung(self) -> str:
        punkte = [p for p in re.split(r"\. (?=[A-ZÄÖÜ„])", self.s["grund"]) if p]
        treffer = self._treffer()
        kontakt = self.kern.kontakt(self.s)
        return ("<h3>Warum diese Note</h3>" + "".join(f"<p>• {html.escape(p)}</p>" for p in punkte) +
                "<h3>Deine Kenntnisse in der Anzeige</h3><p>" + (html.escape(", ".join(treffer)) or "Keine wörtlich genannt") +
                "</p><h3>Bewerbungsweg</h3><p>" +
                html.escape(f"Per Mail an {kontakt} ({self.kern.fundort(self.s)})" if kontakt else
                            "Keine Mailadresse gefunden, auch nicht auf der Firmenseite. Vermutlich nur über das Bewerbungsportal."
                            if self.s["mail_quelle"] else "Noch keine Mailadresse gesucht. Passiert beim Bauen der Mappe oder per Rechtsklick.")
                + "</p>")

    def _verlauf(self) -> str:
        teile = [(z["zeit"], z["text"]) for z in self.kern.speicher.verlauf(self.s["id"])]
        teile.append((self.s["gefunden"], f"Gefunden bei {self.s['quelle']}"))
        return "".join(f"<p><b>{zeitpunkt(z)}</b><br>{html.escape(t)}</p>" for z, t in teile)

    def _notiz_sichern(self):
        self.notieren.stop()
        if self.s:
            self.kern.speicher.feld_setzen(self.s["id"], "notiz", self.f_notiz.toPlainText().strip())

    def _mappe(self):
        if self.s["mappe"]:
            self.fenster.mappe_zeigen(self.s["id"])
        else:
            self.fenster.mappe_bauen([self.s["id"]])

    def _baustand(self, id_, stand):
        if stand:
            self.stand[id_] = stand
        else:
            self.stand.pop(id_, None)
        self._bauzeile()

    def _bauzeile(self):
        stand = self.stand.get(self.s["id"], "") if self.s else ""
        gemini = stand.startswith("Gemini")
        if gemini:
            dauer = int((datetime.now() - self.kern.baubeginn).total_seconds())
            stand += f" · {dauer} s, höchstens {JE_MAPPE // 60} Minuten"
        self.k_ohne.setVisible(gemini)
        self.takt.start() if gemini else self.takt.stop()
        self.baustand.setText(stand)
        self.baustand.setVisible(bool(stand))
        self.balken.setVisible(bool(stand))
        self.balken.start() if stand else self.balken.stop()
        self.k_mappe.setEnabled(not stand)
