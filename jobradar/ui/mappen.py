"""Seite „Mappen“: PDF ansehen, Fassungen vergleichen, Text ändern, verschicken."""
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QFileDialog, QSplitter, QStackedWidget, QWidget
from qfluentwidgets import (Action, CaptionLabel, FluentIcon, PlainTextEdit, PrimaryPushButton, PushButton,
                            RoundMenu, ScrollArea, SegmentedWidget, SmoothScrollBar, StrongBodyLabel, TransparentToolButton,
                            isDarkTheme, qconfig)

from .. import mappe
from .seite import Seite
from .stil import Auswahl, Leer, Note, datei_oeffnen, karte, leeren, spalte, text, zeile


class PdfAnsicht(QPdfView):
    def __init__(self, seite):
        super().__init__(seite)
        self.seite = seite
        self.dokument = QPdfDocument(self)
        self.puffer = None
        self.setDocument(self.dokument)
        self.setPageMode(QPdfView.PageMode.MultiPage)
        self.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.setFrameShape(QPdfView.NoFrame)
        self.balken = SmoothScrollBar(Qt.Vertical, self), SmoothScrollBar(Qt.Horizontal, self)
        self.faerben()

    def faerben(self, *_):
        pal = self.palette()
        for rolle in (QPalette.Dark, QPalette.Window, QPalette.Base):
            pal.setColor(rolle, "#1F1F1F" if isDarkTheme() else "#E4E4E4")
        self.setPalette(pal)
        self.viewport().update()

    def laden(self, datei) -> bool:
        # Aus dem Speicher: so bleibt die Datei frei und lässt sich ändern.
        try:
            inhalt = Path(datei).read_bytes()
        except OSError:
            self.dokument.close()
            return False
        self.dokument.close()
        self.puffer = QBuffer(self)
        self.puffer.setData(QByteArray(inhalt))
        self.puffer.open(QBuffer.ReadOnly)
        self.dokument.load(self.puffer)
        return True

    def springen(self, seite: int):
        self.pageNavigator().jump(seite, QPointF(), 0)

    def groesse(self, faktor):
        if self.zoomMode() != QPdfView.ZoomMode.Custom and self.dokument.pageCount():
            breite = self.dokument.pagePointSize(0).width() * self.logicalDpiX() / 72
            self.setZoomFactor(max(0.2, (self.viewport().width() - 12) / breite))
            self.setZoomMode(QPdfView.ZoomMode.Custom)
        self.setZoomFactor(max(0.25, min(4, self.zoomFactor() * faktor)))

    def einpassen(self):
        self.setZoomMode(QPdfView.ZoomMode.FitToWidth)

    def wheelEvent(self, ev):
        if ev.modifiers() & Qt.ControlModifier:
            self.groesse(1.1 if ev.angleDelta().y() > 0 else 1 / 1.1)
            ev.accept()
        else:
            super().wheelEvent(ev)

    def contextMenuEvent(self, ev):
        self.seite.dateimenue().exec(ev.globalPos())


class Mappen(Seite):
    def __init__(self, fenster):
        super().__init__(fenster, "mappen")
        self.id, self.erg, self.nr, self.wunsch = 0, None, 0, 0
        self.wahl = Auswahl()
        self.wahl.setMinimumWidth(260)
        self.wahl.currentIndexChanged.connect(self._gewechselt)
        self.fassungen = SegmentedWidget()
        for n in range(3):
            self.fassungen.addItem(str(n), f"Fassung {n + 1}")
        self.fassungen.currentItemChanged.connect(lambda k: self._fassung(int(k)))
        self.senden = PrimaryPushButton(FluentIcon.SEND, "Bewerben")
        self.senden.clicked.connect(lambda: fenster.versenden(self.id, self.nr))
        mehr = TransparentToolButton(FluentIcon.MORE)
        mehr.setToolTip("Öffnen, speichern, kopieren (auch per Rechtsklick)")
        mehr.clicked.connect(lambda: self.dateimenue().exec(mehr.mapToGlobal(mehr.rect().bottomLeft())))
        self.pdf = PdfAnsicht(self)
        qconfig.themeChanged.connect(self.pdf.faerben)
        knoepfe = []
        for bild, hinweis, tun in ((FluentIcon.ZOOM_OUT, "Kleiner", lambda: self.pdf.groesse(1 / 1.2)),
                                   (FluentIcon.ZOOM_IN, "Größer (Strg und Mausrad)", lambda: self.pdf.groesse(1.2)),
                                   (FluentIcon.FIT_PAGE, "Ganze Breite", self.pdf.einpassen)):
            k = TransparentToolButton(bild)
            k.setToolTip(hinweis)
            k.clicked.connect(lambda *_, t=tun: t())
            knoepfe.append(k)
        self.seitenzahl = text("", CaptionLabel, still=True)
        self.pdf.pageNavigator().currentPageChanged.connect(lambda _: self._seite())
        self.pdf.dokument.pageCountChanged.connect(lambda _: self._seite())
        for name, n in (("Deckblatt", 0), ("Anschreiben", 1), ("Profil", 2)):
            k = PushButton(name)
            k.setFixedHeight(28)
            k.clicked.connect(lambda *_, n=n: self.pdf.springen(n))
            knoepfe.insert(n, k)
        links = karte(zeile(*knoepfe[:3], None, self.seitenzahl, *knoepfe[3:]), (self.pdf, 1), rand=(10, 8, 10, 10))
        self.reiter = SegmentedWidget()
        self.reiter.addItem("bewertung", "Bewertung")
        self.reiter.addItem("text", "Text ändern")
        self.reiter.currentItemChanged.connect(lambda k: self.stapel.setCurrentIndex(k == "text"))
        self.note, self.fazit = Note(56), text("", umbruch=True)
        self.punkte = spalte(abstand=6)
        innen = QWidget()
        innen.setLayout(spalte(zeile(self.note, (self.fazit, 1), abstand=14), 6, self.punkte, None, rand=(0, 6, 10, 0)))
        rolle = ScrollArea()
        rolle.setWidget(innen)
        rolle.setWidgetResizable(True)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolle.enableTransparentBackground()
        self.feld = PlainTextEdit()
        self.uebernehmen = PrimaryPushButton(FluentIcon.SAVE, "In die PDF übernehmen")
        self.uebernehmen.clicked.connect(self._uebernehmen)
        aendern = QWidget()
        aendern.setLayout(spalte(text("Betreff, Anrede und Absätze durch Leerzeilen trennen. Grußformel und Unterschrift "
                                      "kommen von selbst dazu.", CaptionLabel, still=True, umbruch=True), (self.feld, 1),
                                 self.uebernehmen, rand=(0, 6, 0, 0)))
        self.stapel = QStackedWidget()
        self.stapel.addWidget(rolle)
        self.stapel.addWidget(aendern)
        self.reiter.setCurrentItem("bewertung")
        rechts = karte(zeile(self.reiter, None), (self.stapel, 1))
        teiler = QSplitter(Qt.Horizontal)
        teiler.addWidget(links)
        teiler.addWidget(rechts)
        teiler.setSizes([720, 380])
        teiler.setChildrenCollapsible(False)
        teiler.setStyleSheet("QSplitter::handle{background:transparent;}")
        voll = QWidget()
        voll.setLayout(spalte(zeile((self.wahl, 1), self.fassungen, self.senden, mehr, abstand=10), 4, (teiler, 1)))
        k = PrimaryPushButton("Stellen ansehen")
        k.clicked.connect(lambda: fenster.gehe("stellen"))
        self.haupt = QStackedWidget()
        self.haupt.addWidget(voll)
        self.haupt.addWidget(Leer(FluentIcon.DOCUMENT, "Noch keine Mappe", "Bei einer Stelle auf „Mappe bauen“ klicken. Es "
                                  "entstehen drei Fassungen, die beste ist vorausgewählt.", k))
        self.setLayout(spalte(self.haupt, rand=(24, 20, 24, 20)))

    def zeige(self, id_):
        self.wunsch = id_
        self.neu()

    def auffrischen(self):
        stellen = [s for s in self.kern.speicher.alle() if s["mappe"] and (Path(s["mappe"]) / "vergleich.json").exists()]
        stellen.sort(key=lambda s: (Path(s["mappe"]) / "vergleich.json").stat().st_mtime, reverse=True)
        self.haupt.setCurrentIndex(0 if stellen else 1)
        if not stellen:
            self.id, self.erg = 0, None
            return
        ids = [s["id"] for s in stellen]
        ziel = self.wunsch if self.wunsch in ids else self.id if self.id in ids else ids[0]
        neu = bool(self.wunsch) or ziel != self.id
        self.wunsch = 0
        self.wahl.blockSignals(True)
        self.wahl.clear()
        for s in stellen:
            self.wahl.addItem(f"{s['titel']}, {s['firma']}", userData=s["id"])
        self.wahl.setCurrentIndex(ids.index(ziel))
        self.wahl.blockSignals(False)
        if neu:
            self._laden(ziel)

    def _gewechselt(self, n):
        if n >= 0 and self.wahl.itemData(n) != self.id:
            self._laden(self.wahl.itemData(n))

    def _laden(self, id_):
        s = self.kern.speicher.eine(id_)
        self.id, self.erg = id_, mappe.laden(s["mappe"])
        if not self.erg:
            return self.fenster.hinweis("Mappe nicht lesbar", "Bitte neu bauen.", "error")
        for n, f in enumerate(self.erg["fassungen"]):
            self.fassungen.items[str(n)].setText(f"Fassung {n + 1}" + (" ★" if n == self.erg["beste"] else ""))
        self.nr = -1
        beste = str(self.erg["beste"])
        if self.fassungen.currentRouteKey() == beste:
            self._fassung(int(beste))
        else:
            self.fassungen.setCurrentItem(beste)

    def pfad(self) -> Path:
        return Path(self.erg["ordner"]) / self.erg["fassungen"][self.nr]["datei"]

    def _fassung(self, nr):
        if not self.erg or nr == self.nr or nr >= len(self.erg["fassungen"]):
            return
        self.nr = nr
        f = self.erg["fassungen"][nr]
        if not self.pdf.laden(self.pfad()):
            self.fenster.hinweis("PDF fehlt", "Die Datei wurde verschoben oder gelöscht.", "error")
        self.note.setzen(f["note"])
        self.fazit.setText(f"{f['ansatz']}\n{f['seiten']} Seiten" + (", von dir geändert" if f.get("geaendert") else ""))
        self.feld.setPlainText(f["text"])
        leeren(self.punkte)

        def punkt(titel, *inhalt):
            inhalt = [i for i in inhalt if i]
            if inhalt:
                self.punkte.addWidget(text(titel, StrongBodyLabel))
                for i in inhalt:
                    self.punkte.addWidget(text(str(i), umbruch=True, waehlbar=True))
                self.punkte.addSpacing(6)
        punkt("Vor dem Absenden prüfen", *f["maengel"])
        punkt("Warum diese die beste ist" if nr == self.erg["beste"] else "Vergleich", self.erg["begruendung"])
        punkt("Stark", f["staerke"])
        punkt("Schwächer", f["schwaeche"])
        punkt("Passung", f"Passung {f['passung']}, konkret {f['konkret']}, Sprache {f['sprache']}. "
              f"{f['abgedeckt']} belegte Anforderungen genannt.")
        punkt("Ohne Beleg im Lebenslauf", ", ".join(self.erg.get("ohne_beleg") or []))
        punkt("Fehlt laut Anzeige", *(self.erg.get("fehlend") or []))
        punkt("Hinweise", *(self.erg.get("hinweise") or []))
        punkt("Bewerbungsweg", self.erg.get("bewerbungsweg"))

    def _seite(self):
        gesamt = self.pdf.dokument.pageCount()
        self.seitenzahl.setText(f"Seite {self.pdf.pageNavigator().currentPage() + 1} von {gesamt}" if gesamt else "")

    def _uebernehmen(self):
        ordner, nr, inhalt, e = self.erg["ordner"], self.nr, self.feld.toPlainText(), self.kern.e
        self.uebernehmen.setEnabled(False)

        def fertig(erg):
            self.uebernehmen.setEnabled(True)
            if not self.erg or self.erg["ordner"] != ordner:
                return
            self.erg = mappe.laden(ordner)
            self.nr = -1
            self._fassung(nr)
            self.pdf.springen(1)
            maengel = erg["fassungen"][nr]["maengel"]
            self.fenster.hinweis("Übernommen", " ".join(maengel), "warning" if maengel else "success")

        def fehler(f):
            self.uebernehmen.setEnabled(True)
            self.fenster.hinweis("Nicht übernommen", str(f), "error")
        self.kern.im_hintergrund(lambda: mappe.brief_aendern(ordner, nr, inhalt, e), fertig, fehler)

    def dateimenue(self) -> RoundMenu:
        m = RoundMenu(parent=self)
        if not self.erg:
            return m
        pfad = self.pfad()

        def kopie():
            daten = QMimeData()
            daten.setUrls([QUrl.fromLocalFile(str(pfad))])
            QGuiApplication.clipboard().setMimeData(daten)
            self.fenster.hinweis("PDF kopiert", "Im Ordner oder in einer Mail mit Strg+V einfügen.")

        def speichern():
            ziel = QFileDialog.getSaveFileName(self, "Speichern unter", str(Path.home() / pfad.name), "PDF (*.pdf)")[0]
            if ziel:
                try:
                    Path(ziel).write_bytes(pfad.read_bytes())
                    self.fenster.hinweis("Gespeichert", ziel)
                except OSError as f:
                    self.fenster.hinweis("Nicht gespeichert", str(f), "error")
        for bild, titel, tun in (
                (FluentIcon.SEND, "Mit dieser Fassung bewerben", lambda: self.fenster.versenden(self.id, self.nr)),
                (FluentIcon.VIEW, "Im PDF-Programm öffnen", lambda: datei_oeffnen(pfad)),
                (FluentIcon.FOLDER, "Ordner öffnen", lambda: datei_oeffnen(pfad.parent)),
                (FluentIcon.COPY, "PDF kopieren", kopie), (FluentIcon.SAVE_AS, "Speichern unter", speichern),
                (FluentIcon.TAG, "Zur Stelle", lambda: self.fenster.stelle_zeigen(self.id)),
                (FluentIcon.SYNC, "Neu bauen", lambda: self.fenster.mappe_bauen([self.id]))):
            m.addAction(Action(bild, titel, triggered=lambda *_, t=tun: t()))
        return m


