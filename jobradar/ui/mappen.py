"""Seite „Mappen“: PDF ansehen, Fassungen vergleichen, Text ändern, verschicken."""
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QFile, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QFileDialog, QSplitter, QStackedWidget, QWidget
from qfluentwidgets import (Action, CaptionLabel, ComboBox, FlowLayout, FluentIcon, PrimaryPushButton, PushButton,
                            RoundMenu, ScrollArea, SegmentedWidget, SmoothScrollBar, StrongBodyLabel, TransparentToolButton,
                            isDarkTheme, qconfig)

from .. import baukasten, mappe
from .bauen import DESIGN, FARBE, SCHRIFT, feld
from .schreiben import Schreibfeld
from .seite import Seite
from .stil import (OFFLINE, STATUS, STATUSFARBE, Auswahl, Leer, Note, Schild, Teileliste, datei_oeffnen, karte, leeren, spalte,
                   teile_eintraege, text, wahlfeld, zeile, zeitpunkt)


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


FILTER = ("Offene Mappen", "Beworben", "Nicht mehr online", "Alle Mappen")


def _passt(s, art: str) -> bool:
    if art == FILTER[0]:
        return s["status"] in ("neu", "interessant") and not s["weg"]
    if art == FILTER[1]:
        return s["status"] in ("beworben", "antwort", "absage")
    return art == FILTER[3] or bool(s["weg"]) and s["status"] in ("neu", "interessant")


class Mappen(Seite):
    def __init__(self, fenster):
        super().__init__(fenster, "mappen")
        self.id, self.erg, self.nr, self.wunsch = 0, None, 0, 0
        self.wahl = Auswahl()
        self.wahl.setMinimumWidth(260)
        self.wahl.currentIndexChanged.connect(self._gewechselt)
        self.filter = ComboBox()
        for f in FILTER:
            self.filter.addItem(f, userData=f)
        self.filter.setFixedWidth(190)
        self.filter.currentIndexChanged.connect(lambda _: self.auffrischen())
        self.schild, self.anzeige, self.empfaenger = Schild(), Schild(), text("", CaptionLabel, still=True)
        self.pruefen = PushButton(FluentIcon.UPDATE, "Prüfen")
        self.pruefen.setToolTip("Ist die Anzeige noch online? Sucht auch die Mailadresse.")
        self.pruefen.clicked.connect(lambda: fenster.neu_pruefen(self.id))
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
        sprungleiste = QWidget()
        self.spruenge = FlowLayout(sprungleiste)
        self.spruenge.setContentsMargins(0, 0, 0, 0)
        links = karte(zeile((sprungleiste, 1), self.seitenzahl, *knoepfe), (self.pdf, 1), rand=(10, 8, 10, 10))
        self.reiter = SegmentedWidget()
        self.reiter.addItem("bewertung", "Bewertung")
        self.reiter.addItem("text", "Anschreiben")
        self.reiter.addItem("lebenslauf", "Lebenslauf")
        self.reiter.addItem("aussehen", "Aussehen")
        self.reiter.currentItemChanged.connect(self._reiter)
        self.note, self.fazit = Note(56), text("", umbruch=True)
        self.punkte = spalte(abstand=6)
        innen = QWidget()
        innen.setLayout(spalte(zeile(self.note, (self.fazit, 1), abstand=14), 6, self.punkte, None, rand=(0, 6, 10, 0)))
        rolle = ScrollArea()
        rolle.setWidget(innen)
        rolle.setWidgetResizable(True)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolle.enableTransparentBackground()
        self.feld, self.cv = Schreibfeld(self.kern), Schreibfeld(self.kern)
        self.uebernehmen, baustein = self._sichern(self._brief), PushButton(FluentIcon.ADD, "Textbaustein")
        baustein.clicked.connect(lambda: self._bausteine().exec(baustein.mapToGlobal(baustein.rect().topLeft())))
        brief = self._blatt("Betreff, Anrede und Absätze durch Leerzeilen trennen. Grußformel und Unterschrift kommen von selbst "
                            "dazu.", (self.feld, 1), zeile(baustein, None, self.uebernehmen))
        self.cv_uebernehmen = self._sichern(self._lebenslauf)
        lebenslauf = self._blatt("Gilt nur für diese Mappe, für alle drei Fassungen. Überschriften in Großbuchstaben, Stationen mit "
                                 "Zeitraum am Anfang, Punkte mit Strich.", (self.cv, 1), zeile(None, self.cv_uebernehmen))
        self.teile, self.zeugnisse = Teileliste(), Teileliste()
        self.design, self.farbe, self.schrift = (wahlfeld(w, "", 200) for w in (DESIGN, FARBE, SCHRIFT))
        self.a_uebernehmen, standard = self._sichern(self._aussehen), PushButton("Als Standard merken")
        standard.clicked.connect(self._standard)
        aussehen = QWidget()
        aussehen.setLayout(spalte(
            text("Aufbau", StrongBodyLabel), self.teile, 6, text("Zeugnisse", StrongBodyLabel), self.zeugnisse, 6,
            text("Gestaltung", StrongBodyLabel), feld("Design", self.design), feld("Farbe", self.farbe), feld("Schrift", self.schrift), None,
            rand=(0, 6, 10, 0)))
        a_rolle = ScrollArea()
        a_rolle.setWidget(aussehen)
        a_rolle.setWidgetResizable(True)
        a_rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        a_rolle.enableTransparentBackground()
        self.stapel = QStackedWidget()
        for w in (rolle, brief, lebenslauf, self._blatt("", (a_rolle, 1), zeile(standard, None, self.a_uebernehmen))):
            self.stapel.addWidget(w)
        self.reiter.setCurrentItem("bewertung")
        rechts = karte(zeile(self.reiter, None), (self.stapel, 1))
        teiler = QSplitter(Qt.Horizontal)
        teiler.addWidget(links)
        teiler.addWidget(rechts)
        teiler.setSizes([660, 440])
        teiler.setChildrenCollapsible(False)
        teiler.setStyleSheet("QSplitter::handle{background:transparent;}")
        voll = QWidget()
        voll.setLayout(spalte(zeile(self.fassungen, None, self.schild, self.anzeige, self.empfaenger, self.pruefen, abstand=8), 4,
                              (teiler, 1)))
        self.keine = Leer(FluentIcon.DOCUMENT, "Hier ist gerade keine Mappe", "Oben eine andere Auswahl treffen.")
        self.mitte = QStackedWidget()
        self.mitte.addWidget(voll)
        self.mitte.addWidget(self.keine)
        alles = QWidget()
        alles.setLayout(spalte(zeile(self.filter, (self.wahl, 1), self.senden, mehr, abstand=10), 4, (self.mitte, 1)))
        k = PrimaryPushButton("Stellen ansehen")
        k.clicked.connect(lambda: fenster.gehe("stellen"))
        self.haupt = QStackedWidget()
        self.haupt.addWidget(alles)
        self.haupt.addWidget(Leer(FluentIcon.DOCUMENT, "Noch keine Mappe", "Bei einer Stelle auf „Mappe bauen“ klicken. Es "
                                  "entstehen drei Fassungen, die beste ist vorausgewählt.", k))
        self.setLayout(spalte(self.haupt, rand=(24, 20, 24, 20)))

    @staticmethod
    def _blatt(hinweis, *teile):
        w = QWidget()
        w.setLayout(spalte(*([text(hinweis, CaptionLabel, still=True, umbruch=True)] if hinweis else []), *teile, rand=(0, 6, 0, 0)))
        return w

    @staticmethod
    def _sichern(tun):
        k = PrimaryPushButton(FluentIcon.SAVE, "Übernehmen")
        k.clicked.connect(lambda: tun())
        return k

    def _reiter(self, k):
        self.stapel.setCurrentIndex(["bewertung", "text", "lebenslauf", "aussehen"].index(k))
        teil = {"text": "anschreiben", "lebenslauf": "lebenslauf"}.get(k)
        if self.erg and teil in self.erg.get("seiten", {}):
            self.pdf.springen(self.erg["seiten"][teil])

    def _bausteine(self) -> RoundMenu:
        m, e = RoundMenu(parent=self), self.kern.e
        s = {"beschreibung": self.erg.get("anzeige", "")}
        du = self.erg["fassungen"][self.nr]["anrede"].startswith(("Hallo", "Hi", "Liebe"))
        eigene = [z.strip() for z in e.bausteine.splitlines() if z.strip()]
        fertige = [baukasten.angaben_saetze(s, e), *baukasten.BAUSTEINE["du" if du else "sie"]]
        for satz in [*eigene, *(f for f in fertige if f)]:
            m.addAction(Action(FluentIcon.ADD, satz if len(satz) < 70 else satz[:67] + "…",
                               triggered=lambda *_, z=satz: self.feld.einfuegen(z)))
        m.addSeparator()
        m.addAction(Action(FluentIcon.EDIT, "Eigene Sätze anlegen", triggered=lambda *_: self.fenster.einstellung("mappe")))
        return m

    def _standard(self):
        for k, w in (("teile", self.teile.an()), ("design", self.design.currentData()), ("farbe", self.farbe.currentData()),
                     ("schrift", self.schrift.currentData())):
            setattr(self.kern.e, k, w)
        self.kern.sichern()
        self.fenster.seiten["einstellungen"].auffrischen()
        self.fenster.hinweis("Als Standard gemerkt", "Gilt ab der nächsten Mappe.")

    def zeige(self, id_):
        self.wunsch = id_
        self.neu()

    def auffrischen(self):
        self.kern.mappen_abgleichen()
        stellen = [s for s in self.kern.speicher.alle() if s["mappe"] and (Path(s["mappe"]) / "vergleich.json").exists()]
        stellen.sort(key=lambda s: (Path(s["mappe"]) / "vergleich.json").stat().st_mtime, reverse=True)
        self.haupt.setCurrentIndex(0 if stellen else 1)
        if not stellen:
            self.id, self.erg = 0, None
            return
        if self.wunsch and not any(s["id"] == self.wunsch and _passt(s, self.filter.currentData()) for s in stellen):
            self.filter.blockSignals(True)
            self.filter.setCurrentIndex(3)
            self.filter.blockSignals(False)
        for n, art in enumerate(FILTER):
            self.filter.setItemText(n, f"{art} ({sum(_passt(s, art) for s in stellen)})")
        stellen = [s for s in stellen if _passt(s, self.filter.currentData())]
        self.mitte.setCurrentIndex(0 if stellen else 1)
        self.senden.setEnabled(bool(stellen))
        if not stellen:
            self.wahl.blockSignals(True)
            self.wahl.clear()
            self.wahl.blockSignals(False)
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
        self._stand()

    def _stand(self):
        """Status der Stelle, Anzeige und Empfänger zur gezeigten Mappe"""
        s = self.kern.speicher.eine(self.id)
        self.schild.setzen(STATUS[s["status"]], STATUSFARBE[s["status"]])
        self.anzeige.setzen(*((OFFLINE, "#B91C1C") if s["weg"] else ("Online", "#15803D") if s["geprueft"] and s["online"] else ("", "#6B7280")))
        self.anzeige.setToolTip(f"Zuletzt geprüft {zeitpunkt(s['geprueft'])}" if s["geprueft"] else "")
        mail = self.kern.kontakt(s)
        self.empfaenger.setText(mail or ("Keine Mailadresse gefunden" if s["mail_quelle"] else "Mailadresse noch nicht gesucht"))
        self.empfaenger.setToolTip(self.kern.fundort(s))
        self.senden.setText("Nochmal senden" if s["status"] in ("beworben", "antwort", "absage") else "Bewerben")

    def _gewechselt(self, n):
        if n >= 0 and self.wahl.itemData(n) != self.id:
            self._laden(self.wahl.itemData(n))
            self._stand()

    def _laden(self, id_):
        s = self.kern.speicher.eine(id_)
        self.id, self.erg = id_, mappe.laden(s["mappe"])
        if not self.erg:
            return self.fenster.hinweis("Mappe nicht lesbar", "Bitte neu bauen.", "error")
        for n, f in enumerate(self.erg["fassungen"]):
            self.fassungen.items[str(n)].setText(f"Fassung {n + 1}" + (" ★" if n == self.erg["beste"] else ""))
        self._fuellen()
        self.nr = -1
        beste = str(self.erg["beste"])
        if self.fassungen.currentRouteKey() == beste:
            self._fassung(int(beste))
        else:
            self.fassungen.setCurrentItem(beste)

    def _fuellen(self):
        """Felder, die für alle Fassungen gleich sind"""
        neu = "entwurf" in self.erg
        for k in (self.uebernehmen, self.cv_uebernehmen, self.a_uebernehmen):
            k.setEnabled(neu)
            k.setToolTip("" if neu else "Mit einer älteren Version gebaut. Zum Bearbeiten neu bauen.")
        self.cv.setzen(mappe.lebenslauf_text(self.erg) if neu else "", self.kern.e.profiltext + self.erg.get("anzeige", ""))
        a = self.erg.get("aussehen", {})
        self.teile.setzen(teile_eintraege(a.get("teile", [])))
        drin = a.get("zeugnisse", [])
        self.zeugnisse.setzen([(z, mappe.lesbar(Path(z).stem)[:40], z in drin)
                               for z in [*drin, *(z for z in self.kern.e.zeugnisse if z not in drin)]])
        for c, k in ((self.design, "design"), (self.farbe, "farbe"), (self.schrift, "schrift")):
            c.setCurrentIndex(max(0, c.findData(a.get(k))))
        leeren(self.spruenge)
        for teil, seite in self.erg.get("seiten", {}).items():
            k = PushButton(mappe.TEILE[teil].replace("seite", ""))
            k.setFixedHeight(28)
            k.clicked.connect(lambda *_, n=seite: self.pdf.springen(n))
            self.spruenge.addWidget(k)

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
        self.feld.setzen(f["text"], f"{self.kern.e.profiltext} {self.kern.e.ort} {self.erg.get('anzeige', '')}")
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
        punkt("Zahlen", f"Passung {f['passung']}, konkret {f['konkret']}, Sprache {f['sprache']}, {len(f['text'].split())} Wörter")
        belegt = [a["begriff"] for a in self.erg.get("entwurf", {}).get("anforderungen", []) if a["beleg"].strip()]
        offen = f.get("nicht_genannt") or []
        punkt("Schlagwörter der Anzeige, die in der Mappe stehen", ", ".join(b for b in belegt if b not in offen))
        punkt("Belegt, aber noch nicht genannt", ", ".join(offen))
        punkt("Ohne Beleg im Lebenslauf", ", ".join(self.erg.get("ohne_beleg") or []))
        punkt("Fehlt laut Anzeige", *(self.erg.get("fehlend") or []))
        punkt("Hinweise", *(self.erg.get("hinweise") or []))
        s = self.kern.speicher.eine(self.id)
        mail = self.kern.kontakt(s)
        punkt("Bewerbungsweg", f"Per Mail an {mail} ({self.kern.fundort(s)})" if mail else self.erg.get("bewerbungsweg"))

    def _seite(self):
        gesamt = self.pdf.dokument.pageCount()
        self.seitenzahl.setText(f"Seite {self.pdf.pageNavigator().currentPage() + 1} von {gesamt}" if gesamt else "")

    def _brief(self):
        ordner, nr, inhalt, e = self.erg["ordner"], self.nr, self.feld.inhalt(), self.kern.e
        self._uebernehmen(self.uebernehmen, lambda: mappe.brief_aendern(ordner, nr, inhalt, e), "anschreiben")

    def _lebenslauf(self):
        ordner, inhalt, e = self.erg["ordner"], self.cv.inhalt(), self.kern.e
        self._uebernehmen(self.cv_uebernehmen, lambda: mappe.lebenslauf_aendern(ordner, inhalt, e), "lebenslauf")

    def _aussehen(self):
        ordner, e = self.erg["ordner"], self.kern.e
        neu = {"teile": self.teile.an(), "zeugnisse": self.zeugnisse.an(), "design": self.design.currentData(),
               "farbe": self.farbe.currentData(), "schrift": self.schrift.currentData()}
        self._uebernehmen(self.a_uebernehmen, lambda: mappe.aussehen_aendern(ordner, neu, e), "")

    def _uebernehmen(self, knopf, arbeit, teil):
        ordner, nr, brief = self.erg["ordner"], self.nr, self.feld.inhalt()
        offen = teil != "anschreiben" and brief != self.erg["fassungen"][nr]["text"]
        knopf.setEnabled(False)

        def fertig(erg):
            knopf.setEnabled(True)
            erg, abweichung = erg if isinstance(erg, tuple) else (erg, [])
            if not self.erg or self.erg["ordner"] != ordner:
                return
            self.erg = mappe.laden(ordner)
            if teil != "anschreiben":
                self._fuellen()
            self.nr = -1
            self._fassung(nr)
            if offen:  # noch nicht übernommener Text im Anschreiben bleibt stehen
                self.feld.feld.setPlainText(brief)
            self.pdf.springen(self.erg["seiten"].get(teil, 0))
            warnung = [*erg["fassungen"][nr]["maengel"], *(f"Steht so nicht in deinem Lebenslauf: {a}" for a in abweichung[:3])]
            self.fenster.hinweis("Übernommen", "\n".join(warnung), "warning" if warnung else "success", 8000 if warnung else 4000)

        def fehler(f):
            knopf.setEnabled(True)
            self.fenster.hinweis("Nicht übernommen", str(f), "error")
        self.kern.im_hintergrund(arbeit, fertig, fehler)

    def _loeschen(self):
        """In den Papierkorb, die Stelle bleibt."""
        ordner, id_ = self.erg["ordner"], self.id
        self.pdf.dokument.close()
        if not QFile.moveToTrash(ordner):
            self.pdf.laden(self.pfad())
            return self.fenster.hinweis("Nicht gelöscht", "Der Ordner ist noch in einem anderen Programm geöffnet.", "error")
        self.kern.speicher.mappe_setzen(id_, "")
        self.kern.speicher.eintragen(id_, "Mappe gelöscht")
        self.kern.geaendert.emit()
        self.fenster.hinweis("Mappe gelöscht", "Liegt im Papierkorb. Die Stelle bleibt in der Liste.")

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
                (FluentIcon.SYNC, "Neu bauen", lambda: self.fenster.mappe_bauen([self.id])),
                (FluentIcon.DELETE, "Mappe löschen", self._loeschen)):
            m.addAction(Action(bild, titel, triggered=lambda *_, t=tun: t()))
        return m


