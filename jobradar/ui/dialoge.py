"""Versand mit Vorschau und Eingabe eigener Stellen."""
import tempfile
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import QSizePolicy
from shiboken6 import isValid
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, IndeterminateProgressBar, LineEdit, MessageBoxBase,
                            PlainTextEdit, PushButton, SubtitleLabel)

from ..modell import kurztitel
from .. import mappe, pruefen, versand
from ..einstellungen import schluessel_lesen
from .stil import datei_oeffnen, tag, text, zeile


class Versand(MessageBoxBase):
    def __init__(self, fenster, s, fassung=None, nachfassen=False):
        super().__init__(fenster)
        self.fenster, self.kern, self.s, self.nachfassen = fenster, fenster.kern, s, nachfassen
        e = self.kern.e
        self.sucht = False
        self.erg = mappe.laden(s["mappe"]) if s["mappe"] else None
        self.an, self.betreff, self.text = LineEdit(), LineEdit(), PlainTextEdit()
        self.an.setPlaceholderText("Mailadresse der Firma")
        self.an.setText(self.kern.kontakt(s))
        self.text.setMinimumHeight(230)
        self.fassung = ComboBox()
        self.fassung.addItem("Keine PDF anhängen", userData=-1)
        for n, f in enumerate(self.erg["fassungen"] if self.erg else []):
            self.fassung.addItem(f"Mappe, Fassung {n + 1} (Note {f['note']}{', beste' if n == self.erg['beste'] else ''})", userData=n)
        if self.erg and not nachfassen:
            self.fassung.setCurrentIndex(1 + (self.erg["beste"] if fassung is None else fassung))
        ansehen = PushButton("Ansehen")
        ansehen.clicked.connect(lambda: self.anhang() and datei_oeffnen(self.anhang()))
        self.fassung.currentIndexChanged.connect(lambda _: self._fuellen())
        self.hinweis, self.balken = text("", CaptionLabel, umbruch=True), IndeterminateProgressBar(start=False)
        self.balken.hide()
        for t in (text("Nachfassen" if nachfassen else "Bewerbung verschicken", SubtitleLabel),
                  text(f"{s['titel']}, {s['firma']}", still=True, umbruch=True)):
            self.viewLayout.addWidget(t)
        for name, feld in (("An", self.an), ("Betreff", self.betreff)):
            b = text(name, BodyLabel)
            b.setFixedWidth(56)
            self.viewLayout.addLayout(zeile(b, (feld, 1)))
        self.viewLayout.addWidget(self.text)
        b = text("Anhang", BodyLabel)
        b.setFixedWidth(56)
        self.viewLayout.addLayout(zeile(b, (self.fassung, 1), ansehen))
        self.viewLayout.addWidget(self.hinweis)
        self.viewLayout.addWidget(self.balken)
        self.widget.setMinimumWidth(620)
        self.yesButton.hide()
        self.cancelButton.setText("Abbrechen")
        self.senden = self.yesButton.__class__(FluentIcon.SEND, "Jetzt senden")
        self.entwurf, self.programm = PushButton("Als Gmail-Entwurf"), PushButton("Im Mailprogramm")
        self.entwurf.setToolTip("Legt die Mail mit Anhang in Gmail unter Entwürfe ab")
        self.programm.setToolTip("Öffnet die Mail mit Anhang in Outlook oder einem anderen Mailprogramm")
        for n, (k, tun) in enumerate(((self.senden, self._senden), (self.entwurf, self._entwurf), (self.programm, self._programm))):
            k.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.buttonLayout.insertWidget(n, k, 1)
            k.clicked.connect(tun)
        self.bereit = self.kern.gmail_bereit()
        self.senden.setEnabled(self.bereit)
        self.entwurf.setEnabled(self.bereit)
        self.an.textChanged.connect(lambda _: self._fuellen())
        self._fuellen()
        if not nachfassen and not (self.an.text() and pruefen.frisch(s, 1)):
            self._pruefen()
        if not e.mail_adresse and not e.mail:
            self.programm.setEnabled(False)

    def _pruefen(self):
        """Beim Öffnen: Anzeige noch da, und falls die Adresse fehlt, danach suchen."""
        self.sucht = True
        self._fuellen()

        def fertig(s, _):
            if not isValid(self):
                return
            self.s, self.sucht = s, False
            if not self.an.text():
                self.an.setText(self.kern.kontakt(s))
            self._fuellen()

        def fehler(_):
            if isValid(self):
                self.sucht = False
                self._fuellen()
        self.kern.pruefe(self.s["id"], fertig, fehler=fehler)

    def anhang(self):
        n = self.fassung.currentData()
        return Path(self.erg["ordner"]) / self.erg["fassungen"][n]["datei"] if self.erg and n is not None and n >= 0 else None

    def _fuellen(self):
        e, s, n = self.kern.e, self.s, self.fassung.currentData()
        anrede = self.erg["fassungen"][n if n is not None and n >= 0 else self.erg["beste"]].get("anrede", "") if self.erg else ""
        stelle = kurztitel(s["titel"], s["firma"])
        if self.nachfassen:
            neu = versand.nachfasstext(stelle, s["beworben_am"], anrede, e)
            titel = f"Nachfrage zu meiner Bewerbung: {stelle}"
        else:
            neu, titel = versand.bewerbungstext(stelle, anrede, e), versand.betreff(stelle, e.name)
            if self.anhang() is None:
                neu = neu.replace("Anschreiben, Lebenslauf und Zeugnisse sind in einer PDF zusammengefasst.\n\n", "")
        # Eigene Änderungen am Text nicht überschreiben
        if not self.text.toPlainText() or self.text.toPlainText() == getattr(self, "vorgabe", None):
            self.text.setPlainText(neu)
            self.vorgabe = neu
        if not self.betreff.text():
            self.betreff.setText(titel)
            self.betreff.setCursorPosition(0)
        warnung = []
        if not self.bereit:
            warnung.append("Für „Jetzt senden“ zuerst unter Einstellungen, Konten Gmail verbinden.")
        if s["weg"]:
            warnung.append(f"Die Anzeige ist nicht mehr online (seit {tag(s['weg'])}). Die Stelle ist vermutlich vergeben.")
        if self.sucht:
            warnung.append("Prüft gerade, ob die Anzeige noch online ist" + ("." if self.an.text() else " und sucht die Mailadresse."))
        elif not self.an.text():
            warnung.append("Keine Mailadresse gefunden, weder in der Anzeige noch auf der Firmenseite. Viele Firmen nehmen "
                           "Bewerbungen nur über ihr Portal an, bitte über „Im Browser öffnen“ nachsehen.")
        elif self.an.text() == self.kern.kontakt(s) and "prüfen" in self.kern.fundort(s):
            warnung.append(f"Die Adresse stammt {self.kern.fundort(s)}. In der Anzeige steht keine.")
        if s["status"] in ("beworben", "antwort", "absage") and not self.nachfassen:
            warnung.append(f"Hier hast du dich schon beworben{', am ' + tag(s['beworben_am']) if s['beworben_am'] else ''}.")
        if not self.nachfassen and self.anhang() is None:
            warnung.append("Es ist keine Mappe angehängt.")
        elif self.anhang():
            warnung += self.erg["fassungen"][n]["maengel"]
        self.hinweis.setText("\n".join(warnung))
        self.hinweis.setVisible(bool(warnung))

    def _nachricht(self):
        try:
            return versand.nachricht(self.kern.e, self.an.text(), self.betreff.text(), self.text.toPlainText(), self.anhang())
        except versand.VersandFehler as f:
            self._melden(str(f))
            return None

    def _melden(self, inhalt):
        self.hinweis.setText(inhalt)
        self.hinweis.show()

    def _belegt(self, an):
        for k in (self.senden, self.entwurf, self.programm, self.cancelButton, self.text, self.an, self.betreff, self.fassung):
            k.setEnabled(not an)
        self.balken.setVisible(an)
        self.balken.start() if an else self.balken.stop()

    def _gmail(self, tun, fertig):
        n = self._nachricht()
        if not n:
            return
        self._belegt(True)
        adresse, passwort = self.kern.e.mail_adresse, schluessel_lesen("gmail")

        def fehler(f):
            self._belegt(False)
            self._melden(str(f) if isinstance(f, versand.VersandFehler) else f"Fehler: {type(f).__name__}: {f}")

        def gut(_):
            self._belegt(False)
            fertig()
            self.accept()
        self.kern.im_hintergrund(lambda: tun(adresse, passwort, n), gut, fehler)

    def _senden(self):
        an = self.an.text().strip()

        def fertig():
            self.kern.speicher.feld_setzen(self.s["id"], "kontakt", an)
            if self.nachfassen:
                self.kern.speicher.feld_setzen(self.s["id"], "nachgefasst", date.today().isoformat())
                self.kern.speicher.eintragen(self.s["id"], f"Nachgefasst per Mail an {an}")
            elif self.s["status"] in ("neu", "interessant", "ausgeblendet"):
                self.kern.speicher.status_setzen(self.s["id"], "beworben", f"Beworben per Mail an {an}")
            else:
                self.kern.speicher.eintragen(self.s["id"], f"Mail an {an} verschickt")
            self.kern.geaendert.emit()
            self.fenster.hinweis("Verschickt", f"An {an}. Liegt in Gmail unter „Gesendet“.")
        self._gmail(versand.senden, fertig)

    def _entwurf(self):
        self._gmail(versand.als_entwurf, lambda: self._offen("Liegt in Gmail unter „Entwürfe“."))

    def _programm(self):
        n = self._nachricht()
        if not n:
            return
        try:
            datei = versand.als_datei(n, Path(tempfile.mkdtemp(prefix="jobradar-")) / "Bewerbung.eml")
        except OSError as f:
            return self._melden(f"Mail nicht angelegt: {f}")
        if not datei_oeffnen(datei):
            return self._melden("Auf diesem PC ist kein Mailprogramm eingerichtet. „Als Gmail-Entwurf“ geht auch ohne.")
        self._offen("Die Mail ist im Mailprogramm offen.")
        self.accept()

    def _offen(self, wo):
        """Noch nicht verschickt, deshalb bleibt der Status, bis man es bestätigt."""
        k = PushButton("Als nachgefasst eintragen" if self.nachfassen else "Als beworben eintragen")
        i, nach, kern = self.s["id"], self.nachfassen, self.kern

        def tun():
            if nach:
                kern.speicher.feld_setzen(i, "nachgefasst", date.today().isoformat())
                kern.speicher.eintragen(i, "Nachgefasst")
                kern.geaendert.emit()
            else:
                kern.status([i], "beworben")
        k.clicked.connect(tun)
        self.fenster.hinweis("Mail vorbereitet", wo, dauer=20000, knopf=k)


class NeueStelle(MessageBoxBase):
    """Stelle von LinkedIn, Indeed oder aus der Zeitung selbst eintragen."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.titel, self.firma, self.ort, self.url, self.inhalt = LineEdit(), LineEdit(), LineEdit(), LineEdit(), PlainTextEdit()
        self.viewLayout.addWidget(text("Stelle einfügen", SubtitleLabel))
        self.viewLayout.addWidget(text("Für Anzeigen von LinkedIn, Indeed, StepStone oder von der Firmenseite. Je vollständiger der "
                                       "Text, desto besser die Mappe.", still=True, umbruch=True))
        for feld, name in ((self.titel, "Stellentitel"), (self.firma, "Firma"), (self.ort, "Ort"), (self.url, "Link")):
            feld.setPlaceholderText(name)
            self.viewLayout.addWidget(feld)
        self.inhalt.setPlaceholderText("Text der Anzeige einfügen")
        self.inhalt.setMinimumHeight(200)
        self.viewLayout.addWidget(self.inhalt)
        self.widget.setMinimumWidth(600)
        self.yesButton.setText("Hinzufügen")
        self.cancelButton.setText("Abbrechen")

    def validate(self) -> bool:
        fehlt = [f for f in (self.titel, self.firma) if not f.text().strip()]
        for f in (self.titel, self.firma):
            f.setError(f in fehlt)
        return not fehlt
