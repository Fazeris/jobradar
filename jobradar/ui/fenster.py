"""Hauptfenster, Taskleistensymbol, Tastenkürzel und alle Aktionen, die mehrere Seiten brauchen."""
from PySide6.QtCore import QEvent, QSize, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QSystemTrayIcon
from qfluentwidgets import (Action, FluentIcon, FluentWindow, NavigationItemPosition, PushButton, SystemTrayMenu, Theme,
                            setTheme, setThemeColor)

from .. import unterlagen
from .bauen import Bauen
from .bewerbungen import Bewerbungen
from .dialoge import NeueStelle, Versand
from .einstellungen import Einstellungsseite
from .kern import Kern
from .mappen import Mappen
from .postfach import Postfach
from .start import programm
from .stellen import Stellen
from .stil import AKZENT, OFFLINE, STATUS, adresse_oeffnen, hinweis, logo
from .uebersicht import Uebersicht

__all__ = ["Fenster", "programm"]
THEMEN = {"System": Theme.AUTO, "Hell": Theme.LIGHT, "Dunkel": Theme.DARK}


class Fenster(FluentWindow):
    def __init__(self, hintergrund=False):
        self.kern = Kern()
        setThemeColor(AKZENT)
        setTheme(THEMEN.get(self.kern.e.aussehen, Theme.AUTO))
        super().__init__()
        self.setWindowTitle("Jobradar")
        self.setWindowIcon(logo())
        platz = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(980, platz.width()), min(640, platz.height()))
        self.resize(min(1320, int(platz.width() * 0.92)), min(860, int(platz.height() * 0.92)))
        self.move(platz.center() - self.rect().center())
        self.beendet, self.dialog = False, None
        self.setAcceptDrops(True)

        self.seiten = {"uebersicht": Uebersicht(self), "stellen": Stellen(self), "bewerbungen": Bewerbungen(self),
                       "mappen": Mappen(self), "postfach": Postfach(self), "einstellungen": Einstellungsseite(self)}
        for k, bild, name in (("uebersicht", FluentIcon.HOME, "Übersicht"), ("stellen", FluentIcon.SEARCH, "Stellen"),
                              ("bewerbungen", FluentIcon.LAYOUT, "Bewerbungen"), ("mappen", FluentIcon.DOCUMENT, "Mappen"),
                              ("postfach", FluentIcon.MAIL, "Postfach")):
            self.addSubInterface(self.seiten[k], bild, name)
        self.navigationInterface.addItem("suchen", FluentIcon.SYNC, "Jetzt suchen", self.suchen, selectable=False,
                                         position=NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.seiten["einstellungen"], FluentIcon.SETTING, "Einstellungen", NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(190)
        self.navigationInterface.setMinimumExpandWidth(1180)
        if self.width() >= 1180:
            self.navigationInterface.expand(useAni=False)
        self.titleBar.iconLabel.setFixedSize(QSize(20, 20))
        self.titleBar.setIcon(logo())

        for taste, tun in (("F5", self.suchen), ("Ctrl+N", self.stelle_einfuegen), ("Ctrl+F", self._suchfeld),
                           *((f"Ctrl+{n}", lambda k=k: self.gehe(k)) for n, k in enumerate(self.seiten, 1))):
            QShortcut(QKeySequence(taste), self).activated.connect(tun)

        k = self.kern
        k.gesucht.connect(self._gesucht)
        k.gebaut.connect(self._gebaut)
        k.verschwunden.connect(self._verschwunden)
        k.baufehler.connect(lambda _, t: self.hinweis("Mappe nicht gebaut", t, "error"))
        k.eingestellt.connect(self._aussehen)
        k.meldung.connect(self._stand)
        k.beschaeftigt.connect(lambda an: None if an else self._stand(""))

        self.symbol = QSystemTrayIcon(logo(), self)
        self.symbol.setToolTip("Jobradar")
        m = SystemTrayMenu(parent=self)
        m.addActions([Action(FluentIcon.HOME, "Öffnen", triggered=lambda *_: self.zeigen()),
                      Action(FluentIcon.SYNC, "Jetzt suchen", triggered=lambda *_: self.suchen()),
                      Action(FluentIcon.CLOSE, "Beenden", triggered=lambda *_: self.beenden())])
        self.symbol.setContextMenu(m)
        self.symbol.activated.connect(lambda grund: self.zeigen() if grund in (
            QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.symbol.messageClicked.connect(lambda: (self.zeigen(), self.stellen_mit("neu")))
        self.symbol.show()

        self.uhr = QTimer(self, interval=60_000)
        self.uhr.timeout.connect(self._zeitplan)
        self.uhr.start()
        QTimer.singleShot(3000, self._zeitplan)
        if not hintergrund:
            self.show()

    # Fenster --------------------------------------------------------------
    def zeigen(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def ruht(self) -> bool:
        """Nichts offen und nichts läuft, dann darf ein Update neu starten."""
        k = self.kern
        return not self.isVisible() and not k.laeuft and not k.baut and not k.prueft and not k._sichern.isActive()

    def closeEvent(self, ev):
        self.seiten["stellen"].detail._notiz_sichern()
        if self.beendet or not QSystemTrayIcon.isSystemTrayAvailable():
            self.beenden()
            return ev.accept()
        ev.ignore()
        self.hide()
        if not self.kern.speicher.merker("schliessen_erklaert"):
            self.kern.speicher.merken("schliessen_erklaert", "ja")
            self.symbol.showMessage("Jobradar läuft weiter", "Es sucht im Hintergrund. Beenden geht mit Rechtsklick auf das Symbol.", logo())

    def beenden(self):
        self.beendet = True
        if self.kern._sichern.isActive():
            self.kern.e.speichern(self.kern.ordner)
        self.seiten["stellen"].detail._notiz_sichern()
        self.symbol.hide()
        QApplication.quit()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "seiten") \
                and self.kern.e.aussehen == "System":
            setTheme(Theme.AUTO, lazy=True)

    def _aussehen(self):
        from qfluentwidgets import qconfig
        thema = THEMEN.get(self.kern.e.aussehen, Theme.AUTO)
        if qconfig.themeMode.value != thema:
            setTheme(thema)

    def dragEnterEvent(self, ev):
        if any(u.toLocalFile().lower().endswith(".zip") for u in ev.mimeData().urls()):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        self.zip_einlesen(next(u.toLocalFile() for u in ev.mimeData().urls() if u.toLocalFile().lower().endswith(".zip")))

    def hinweis(self, titel, inhalt="", art="success", dauer=4000, knopf=None):
        if self.isVisible():
            return hinweis(self, titel, inhalt, art, 12000 if art == "error" else dauer, knopf)

    def gehe(self, k):
        self.switchTo(self.seiten[k])

    def einstellung(self, k):
        self.seiten["einstellungen"].zeige(k)
        self.gehe("einstellungen")

    def _suchfeld(self):
        self.gehe("stellen")
        self.seiten["stellen"].suche.setFocus()
        self.seiten["stellen"].suche.selectAll()

    def _stand(self, inhalt):
        kurz = inhalt if len(inhalt) < 80 else inhalt[:77] + "…"
        self.setWindowTitle(f"Jobradar   {kurz}" if inhalt and self.kern.laeuft else "Jobradar")

    # Suche ----------------------------------------------------------------
    def _zeitplan(self):
        if self.kern.faellig():
            self.kern.suchen()
        elif self.kern.pruefung_faellig():
            self.kern.nachpruefen()

    def suchen(self):
        if self.kern.laeuft:
            return self.hinweis("Suche läuft schon", "Der Stand steht oben in der Titelzeile.", "info")
        if not self.kern.e.suchbegriffe:
            self.einstellung("suche")
            return self.hinweis("Noch keine Suchbegriffe", "Hier eintragen oder unter Unterlagen das ZIP einlesen.", "warning")
        self.hinweis("Suche gestartet", "Dauert ein paar Minuten, du kannst weiterarbeiten.", "info")
        self.kern.suchen()

    def _gesucht(self, erg):
        if erg.melden:
            beste = erg.melden[0]
            n = len(erg.melden)
            titel = f"{n} passende neue Stelle{'n' if n > 1 else ''}"
            if self.isActiveWindow():
                k = PushButton("Ansehen")
                k.clicked.connect(lambda: self.stellen_mit("neu"))
                self.hinweis(titel, f"{beste['titel']}, {beste['firma']}", dauer=10000, knopf=k)
            else:
                self.symbol.showMessage(titel, f"{beste['titel']}, {beste['firma']}", logo())
        elif self.isActiveWindow():
            self.hinweis("Suche fertig", f"{erg.neu} neue Stellen, keine ab Note {self.kern.e.mindestnote}.", "info")

    def _verschwunden(self, stellen):
        n = len(stellen)
        titel = "Vorgemerkte Stelle ist nicht mehr online" if n == 1 else f"{n} vorgemerkte Stellen sind nicht mehr online"
        inhalt = "\n".join(f"{s['titel'][:50]}, {s['firma'][:30]}" for s in stellen[:3])
        if self.isActiveWindow():
            k = PushButton("Ansehen")
            k.clicked.connect(lambda: self.stellen_mit("weg"))
            self.hinweis(titel, inhalt, "warning", 12000, k)
        else:
            self.symbol.showMessage(titel, inhalt, logo())

    def neu_pruefen(self, id_):
        self.hinweis("Wird geprüft", "Anzeige und Mailadresse, dauert bis zu einer Minute.", "info")

        def fertig(s, _):
            mail = self.kern.kontakt(s)
            self.hinweis("Nicht mehr online" if s["weg"] else "Geprüft",
                         f"{s['titel'][:50]}\n" + (f"{mail}, {self.kern.fundort(s)}" if mail else "Keine Mailadresse gefunden"),
                         "warning" if s["weg"] else "success", 6000)
        self.kern.pruefe(id_, fertig)

    def postfach_pruefen(self):
        if not self.kern.gmail_bereit():
            return self.einstellung("konten")
        self.kern.postfach(lambda t, gut: self.hinweis("Postfach geprüft" if gut else "Postfach", t, "success" if gut else "error"))

    # Stellen --------------------------------------------------------------
    def stelle_zeigen(self, id_):
        self.gehe("stellen")
        self.seiten["stellen"].zeige(id_)

    def stellen_mit(self, status):
        s = self.seiten["stellen"]
        s.suche.clear()
        s.w_status.setCurrentText({**STATUS, "weg": OFFLINE}[status])
        self.gehe("stellen")

    def stellen_suchen(self, inhalt):
        s = self.seiten["stellen"]
        s.w_status.setCurrentText("Alle")
        for b in s.filter.values():
            b.setChecked(False)
        s.suche.setText(inhalt)
        self.gehe("stellen")

    def anzeige(self, id_):
        s = self.kern.speicher.eine(id_)
        if s["url"] and not adresse_oeffnen(s["url"]):
            self.hinweis("Link lässt sich nicht öffnen", s["url"], "error")

    def status(self, ids, status):
        vorher = {i: self.kern.speicher.eine(i)["status"] for i in ids}
        vorher = {i: s for i, s in vorher.items() if s != status}
        if not vorher:
            return
        self.kern.status(vorher, status)
        k = PushButton("Rückgängig")

        def zurueck():
            for i, s in vorher.items():
                self.kern.speicher.status_setzen(i, s)
            self.kern.geaendert.emit()
        k.clicked.connect(zurueck)
        self.hinweis(STATUS[status], f"{len(vorher)} Stellen" if len(vorher) > 1 else
                     self.kern.speicher.eine(next(iter(vorher)))["titel"][:60], dauer=6000, knopf=k)

    def firma_merken(self, firma, gut):
        e = self.kern.e
        liste = e.wunschfirmen if gut else e.ausschluss
        if firma.lower() not in (f.lower() for f in liste):
            liste.append(firma)
        if not gut:
            for z in self.kern.speicher.liste("neu"):
                if z["firma"] == firma:
                    self.kern.speicher.status_setzen(z["id"], "ausgeblendet", "Firma ausgeschlossen")
        self.kern.sichern()
        self.seiten["einstellungen"].auffrischen()
        self.hinweis("Wunschfirma gemerkt" if gut else "Firma ausgeschlossen", f"{firma}. Änderbar unter Einstellungen.")

    def stelle_einfuegen(self):
        d = NeueStelle(self)
        if d.exec():
            neu = self.kern.stelle_anlegen(d.titel.text(), d.firma.text(), d.ort.text(), d.url.text(), d.inhalt.toPlainText())
            if neu:
                self.stelle_zeigen(neu)
            else:
                self.hinweis("Gibt es schon", "Diese Stelle ist bereits in der Liste.", "info")

    # Mappen und Versand ---------------------------------------------------
    def mappe_bauen(self, ids):
        grund = self.kern.bauhindernis()
        if grund:
            self.einstellung("unterlagen")
            return self.hinweis("Es fehlt noch etwas", grund, "warning", 8000)
        aenderung = None
        if len(ids) == 1:
            self.dialog = Bauen(self, self.kern.speicher.eine(ids[0]))
            ja = self.dialog.exec()
            aenderung = self.dialog.aenderung() if ja else None
            self.dialog = None
            if not ja:
                return
            self.seiten["einstellungen"].auffrischen()
        self.kern.bauen(ids, aenderung)
        self.hinweis("Mappe wird gebaut" if len(ids) == 1 else f"{len(ids)} Mappen werden gebaut", "Meldet sich, wenn sie fertig ist.", "info")

    def mappe_zeigen(self, id_):
        self.gehe("mappen")
        self.seiten["mappen"].zeige(id_)

    def _gebaut(self, id_, erg):
        m = self.seiten["mappen"]
        if m.id == id_:
            m.id = 0
        if m.isVisible():
            m.zeige(id_)
            return self.hinweis("Mappe fertig", erg["titel"][:60], dauer=2500)
        k = PushButton("Ansehen")
        k.clicked.connect(lambda: self.mappe_zeigen(id_))
        if self.isVisible():
            self.hinweis("Mappe fertig", f"{erg['titel'][:50]}, beste Fassung: Note {erg['fassungen'][erg['beste']]['note']}",
                         dauer=10000, knopf=k)
        else:
            self.symbol.showMessage("Mappe fertig", f"{erg['titel']}, {erg['firma']}", logo())

    def versenden(self, id_, fassung=None, nachfassen=False):
        self.dialog = Versand(self, self.kern.speicher.eine(id_), fassung, nachfassen)
        self.dialog.exec()
        self.dialog = None

    def zip_waehlen(self):
        datei = QFileDialog.getOpenFileName(self, "ZIP wählen", "", "ZIP (*.zip)")[0]
        if datei:
            self.zip_einlesen(datei)

    def zip_einlesen(self, datei):
        try:
            inhalt = unterlagen.paket_einlesen(self.kern.ordner, self.kern.e, datei)
        except unterlagen.UnterlagenFehler as f:
            return self.hinweis("Nicht eingelesen", str(f), "error")
        self.kern.sichern()
        self.seiten["einstellungen"].auffrischen()
        self.hinweis("Eingelesen", inhalt, dauer=8000)


