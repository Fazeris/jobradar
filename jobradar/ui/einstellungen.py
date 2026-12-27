"""Seite „Einstellungen“. Jede Änderung wird sofort gespeichert."""
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import (CaptionLabel, CheckBox, ComboBox, FluentIcon, LineEdit, PasswordLineEdit,
                            PlainTextEdit, PopUpAniStackedWidget, PrimaryPushButton, PushButton, ScrollArea, SegmentedWidget,
                            SpinBox, StrongBodyLabel, SwitchButton)

from .. import BAU, autostart, unterlagen
from ..bewertung import KiFehler
from ..einstellungen import schluessel_lesen, schluessel_setzen
from ..ki import Gemini
from ..profil import VORLAGEN
from .kern import mappenordner
from .stil import Marken, adresse_oeffnen, datei_oeffnen, karte, kopf, spalte, text, zeile

REITER = (("suche", "Suche"), ("wuensche", "Wünsche"), ("unterlagen", "Unterlagen"), ("konten", "Konten"),
          ("programm", "Programm"))


class RadSperre(QObject):
    """Beim Scrollen der Seite sollen Zahlen und Auswahlfelder nicht mitlaufen."""

    def eventFilter(self, w, ev):
        if ev.type() == QEvent.Wheel and not w.hasFocus():
            ev.ignore()
            return True
        return False


class Einstellungsseite(QWidget):
    def __init__(self, fenster):
        super().__init__(fenster)
        self.setObjectName("einstellungen")
        self.fenster, self.kern = fenster, fenster.kern
        self.sperre, self.lesen, self.laedt = RadSperre(self), [], False
        self.reiter, self.stapel = SegmentedWidget(), PopUpAniStackedWidget()
        for n, (k, name) in enumerate(REITER):
            self.reiter.addItem(k, name)
            self.stapel.addWidget(self._rolle(getattr(self, f"_{k}")()))
        self.reiter.currentItemChanged.connect(lambda k: self.stapel.setCurrentIndex([r for r, _ in REITER].index(k)))
        self.reiter.setCurrentItem("suche")
        self.setLayout(spalte(kopf("Einstellungen", "Änderungen gelten sofort"), 4, zeile(self.reiter, None), (self.stapel, 1),
                              rand=(28, 22, 16, 16)))
        self.auffrischen()

    def zeige(self, k):
        self.reiter.setCurrentItem(k)

    # Bausteine ------------------------------------------------------------
    @staticmethod
    def _rolle(teile):
        innen = QWidget()
        innen.setLayout(spalte(*teile, None, rand=(0, 6, 14, 14), abstand=12))
        r = ScrollArea()
        r.setWidget(innen)
        r.setWidgetResizable(True)
        r.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        r.enableTransparentBackground()
        return r

    @staticmethod
    def _reihe(titel, hinweis, *feld):
        links = spalte(text(titel), *([text(hinweis, CaptionLabel, still=True, umbruch=True)] if hinweis else []), abstand=1)
        return zeile((links, 1), *feld, abstand=16)

    def _abschnitt(self, titel, *teile):
        return karte(text(titel, StrongBodyLabel), *teile, abstand=12)

    def _binden(self, name, feld, signal, holen, setzen):
        """Feld und Einstellung verbinden, in beide Richtungen."""
        def geaendert(*_):
            if not self.laedt and holen() != getattr(self.kern.e, name):
                setattr(self.kern.e, name, holen())
                self.kern.spaeter_sichern()
        signal.connect(geaendert)
        self.lesen.append(lambda: setzen(getattr(self.kern.e, name)))
        return feld

    def _schalter(self, name):
        s = SwitchButton()
        s.setOnText("An")
        s.setOffText("Aus")
        return self._binden(name, s, s.checkedChanged, s.isChecked, s.setChecked)

    def _zahl(self, name, von, bis, einheit="", schritt=1, null=""):
        s = SpinBox()
        s.setRange(von, bis)
        s.setSingleStep(schritt)
        s.setSuffix(f" {einheit}" if einheit else "")
        s.setSpecialValueText(null)
        s.setFixedWidth(170)
        s.setFocusPolicy(Qt.StrongFocus)
        s.installEventFilter(self.sperre)
        return self._binden(name, s, s.valueChanged, s.value, s.setValue)

    def _wahl(self, name, werte):
        c = ComboBox()
        c.setFixedWidth(210)
        c.installEventFilter(self.sperre)
        for k, t in werte:
            c.addItem(t, userData=k)
        return self._binden(name, c, c.currentIndexChanged, c.currentData,
                            lambda w: c.setCurrentIndex(max(0, [k for k, _ in werte].index(w) if w in dict(werte) else 0)))

    def _text(self, name, hinweis="", breite=300):
        f = LineEdit()
        f.setPlaceholderText(hinweis)
        f.setFixedWidth(breite)
        return self._binden(name, f, f.textEdited, lambda: f.text().strip(), f.setText)

    def _feld(self, name, hinweis, hoehe=90):
        f = PlainTextEdit()
        f.setPlaceholderText(hinweis)
        f.setFixedHeight(hoehe)
        return self._binden(name, f, f.textChanged, lambda: f.toPlainText().strip(), f.setPlainText)

    def _marken(self, name, hinweis):
        m = Marken(hinweis=hinweis)
        return self._binden(name, m, m.geaendert, lambda: list(m.liste), m.setzen)

    def _haken(self, name, werte):
        felder = {}
        for k, t in werte:
            felder[k] = CheckBox(t)
            self._binden(name, felder[k], felder[k].stateChanged, lambda: [k for k, f in felder.items() if f.isChecked()],
                         lambda w, k=k: felder[k].setChecked(k in w))
        return zeile(*felder.values(), abstand=14)

    @staticmethod
    def _link(titel, adresse):
        k = PushButton(FluentIcon.LINK, titel)
        k.clicked.connect(lambda: adresse_oeffnen(adresse))
        return k

    # Seiten ---------------------------------------------------------------
    def _suche(self):
        begriffe = self._marken("suchbegriffe", "Beruf oder Tätigkeit, Eingabetaste fügt hinzu")
        vorlagen = []
        for name, worte in VORLAGEN.items():
            k = PushButton(FluentIcon.ADD, name)
            k.setToolTip(", ".join(worte))
            k.clicked.connect(lambda *_, w=worte: begriffe.ergaenzen(w))
            vorlagen.append(k)
        yield self._abschnitt("Wonach suchen", begriffe, text("Fertige Gruppen hinzufügen", CaptionLabel, still=True),
                              zeile(*vorlagen[:4], None), zeile(*vorlagen[4:], None))
        yield self._abschnitt(
            "Wo und wie", self._reihe("Ort", "Leer sucht in ganz Deutschland", self._text("ort", breite=210)),
            self._reihe("Umkreis", "", self._zahl("umkreis", 0, 200, "km", 5)),
            self._reihe("Homeoffice-Stellen bundesweit", "Zusätzlich zum Umkreis", self._schalter("remote")),
            self._reihe("Art der Stelle", "", self._haken("angebote", (("arbeit", "Arbeit"), ("ausbildung", "Ausbildung, duales Studium")))),
            self._reihe("Arbeitszeit", "Nichts angehakt heißt alles", self._haken("arbeitszeit", (
                ("vz", "Vollzeit"), ("tz", "Teilzeit"), ("mj", "Minijob")))),
            self._reihe("Zeitarbeit einbeziehen", "", self._schalter("zeitarbeit")))
        yield self._abschnitt("Nie zeigen", text("Wörter im Titel oder Firmennamen", CaptionLabel, still=True),
                              self._marken("ausschluss", "zum Beispiel Außendienst"))
        yield self._abschnitt(
            "Ablauf", self._reihe("Automatisch suchen alle", "", self._zahl("intervall_stunden", 1, 168, "Stunden")),
            self._reihe("Melden ab Note", "Darunter kommt keine Windows-Meldung", self._zahl("mindestnote", 0, 100, "", 5)),
            self._reihe("Alte Anzeigen verbergen nach", "", self._zahl("hoechstalter", 0, 365, "Tagen", 7, "nie")))

    def _wuensche(self):
        yield self._abschnitt(
            "Was die Note verändert",
            self._reihe("Homeoffice", "", self._wahl("homeoffice", (("egal", "Egal"), ("lieber", "Lieber mit"), ("unbedingt", "Unbedingt")))),
            self._reihe("Mindestgehalt brutto im Monat", "Zählt nur, wenn die Anzeige ein Gehalt nennt",
                        self._zahl("mindestgehalt", 0, 15000, "€", 100, "egal")),
            self._reihe("Öffentlichen Dienst bevorzugen", "", self._schalter("oeffentlich")),
            self._reihe("Firmen verbergen, bei denen ich mich schon beworben habe", "Nur neue Stellen", self._schalter("firmen_verbergen")))
        yield self._abschnitt("Wunschfirmen", self._marken("wunschfirmen", "Firma, Eingabetaste fügt hinzu"))
        yield self._abschnitt("Kenntnisse", text("Kommen sie in einer Anzeige vor, steigt die Note", CaptionLabel, still=True),
                              self._marken("kenntnisse", "zum Beispiel CRM"))
        yield self._abschnitt("In eigenen Worten", text("Nutzt nur Gemini", CaptionLabel, still=True),
                              self._feld("wuensche", "Was dir bei einer Stelle wichtig ist"))

    def _unterlagen(self):
        paket = PrimaryPushButton(FluentIcon.FOLDER_ADD, "ZIP einlesen")
        paket.clicked.connect(self.fenster.zip_waehlen)
        yield karte(self._reihe("Alles auf einmal", "ZIP mit Lebenslauf, Zeugnissen und Unterschrift. Geht auch, indem du es ins "
                                "Fenster ziehst.", paket))
        self.dateien = {}
        reihen = []
        for name, titel in (("lebenslauf", "Lebenslauf (PDF)"), ("zeugnisse", "Zeugnisse (PDF, mehrere)"),
                            ("unterschrift", "Unterschrift (PNG)")):
            self.dateien[name] = text("", CaptionLabel, still=True, umbruch=True)
            k, zeigen = PushButton("Auswählen"), PushButton("Ansehen")
            k.clicked.connect(lambda *_, n=name: self._datei(n))
            zeigen.clicked.connect(lambda *_, n=name: self._ansehen(n))
            reihen.append(zeile((spalte(text(titel), self.dateien[name], abstand=1), 1), zeigen, k, abstand=10))
        yield self._abschnitt("Dateien", *reihen)
        yield self._abschnitt(
            "Absender", *(self._reihe(t, "", self._text(n)) for n, t in (
                ("name", "Name"), ("strasse", "Straße und Nummer"), ("plz_ort", "PLZ und Ort"), ("telefon", "Telefon"),
                ("mail", "E-Mail"))))
        yield self._abschnitt(
            "Anschreiben", text("Eintritt, Gehaltswunsch oder anderes, was im Anschreiben stehen soll", CaptionLabel, still=True),
            self._feld("angaben", "zum Beispiel: Eintritt ab sofort möglich, Vollzeit"),
            self._reihe("Lebenslauf je Stelle neu setzen", "Aus heißt: deine PDF wird unverändert eingebunden",
                        self._schalter("lebenslauf_neu")))
        yield self._abschnitt("Text aus dem Lebenslauf", text("Daraus entstehen die Mappen. Fehler hier verbessern.", CaptionLabel,
                                                              still=True), self._feld("profiltext", "", 260))

    def _datei(self, name):
        arten = "Bild (*.png *.jpg *.jpeg)" if name == "unterschrift" else "PDF (*.pdf)"
        if name == "zeugnisse":
            wahl = QFileDialog.getOpenFileNames(self, "Zeugnisse wählen", "", arten)[0]
        else:
            wahl = [d for d in (QFileDialog.getOpenFileName(self, "Datei wählen", "", arten)[0],) if d]
        if not wahl:
            return
        e = self.kern.e
        try:
            unterlagen.dateien_ablegen(self.kern.ordner, e, name, wahl)
            if name == "lebenslauf":
                unterlagen.profil_lesen(e, e.lebenslauf)
        except unterlagen.UnterlagenFehler as f:
            self.fenster.hinweis("Nicht übernommen", str(f), "error")
        self.kern.sichern()
        self.auffrischen()

    def _ansehen(self, name):
        wert = getattr(self.kern.e, name)
        pfad = Path(wert[0]).parent if isinstance(wert, list) and wert else wert
        if pfad:
            datei_oeffnen(pfad)

    def _geheim(self, name, hinweis=""):
        f = PasswordLineEdit()
        f.setPlaceholderText(hinweis)
        f.setFixedWidth(300)
        self.lesen.append(lambda: f.setText(schluessel_lesen(name)))
        return f

    def _merken(self, name, wert) -> bool:
        try:
            schluessel_setzen(name, wert.strip())
            return True
        except Exception as f:  # keyring meldet je nach Windows verschiedene Fehler
            self.fenster.hinweis("Nicht gespeichert", f"Windows nimmt den Schlüssel nicht an: {type(f).__name__}", "error")
            return False

    def _konten(self):
        self.g_mail = self._geheim("gmail", "16 Buchstaben")
        verbinden, trennen = PrimaryPushButton(FluentIcon.ACCEPT, "Verbinden und prüfen"), PushButton("Trennen")
        self.m_stand = text("", CaptionLabel, still=True, umbruch=True)

        def an():
            if not self.kern.e.mail_adresse or not self.g_mail.text().strip():
                return self.m_stand.setText("Bitte Adresse und App-Passwort eintragen")
            if self._merken("gmail", self.g_mail.text()):
                self.kern.sichern()
                verbinden.setEnabled(False)
                self.m_stand.setText("Prüfe …")
                self.kern.postfach(lambda t, gut: (verbinden.setEnabled(True), self.m_stand.setText(t)))

        def ab():
            if self._merken("gmail", ""):
                self.g_mail.clear()
                self.kern.speicher.postfach_vergessen()
                self.m_stand.setText("Getrennt, gelesene Mails sind gelöscht")
                self.kern.geaendert.emit()
        verbinden.clicked.connect(an)
        trennen.clicked.connect(ab)
        yield self._abschnitt(
            "Gmail", text("Erkennt, wo du dich schon beworben hast, und verschickt Bewerbungen. Gelesen werden nur Mails, die nach "
                          "Bewerbung aussehen. Verschickt wird nur, wenn du auf Senden klickst.", still=True, umbruch=True),
            self._reihe("Gmail-Adresse", "", self._text("mail_adresse")),
            self._reihe("App-Passwort", "Nicht dein normales Passwort. Google erstellt es auf der verlinkten Seite.", self.g_mail),
            zeile(self._link("App-Passwort erstellen", "https://myaccount.google.com/apppasswords"), None, trennen, verbinden),
            self.m_stand)

        self.g_ki = self._geheim("gemini")
        testen, k_stand = PrimaryPushButton(FluentIcon.ACCEPT, "Speichern und testen"), text("", CaptionLabel, still=True, umbruch=True)

        def test():
            wert = self.g_ki.text().strip()
            if not self._merken("gemini", wert):
                return
            if not wert:
                return k_stand.setText("Entfernt. Mappen entstehen aus Textbausteinen.")
            testen.setEnabled(False)
            k_stand.setText("Prüfe …")

            def fehler(f):
                testen.setEnabled(True)
                k_stand.setText(str(f) if isinstance(f, KiFehler) else f"Fehler: {type(f).__name__}")
            self.kern.im_hintergrund(lambda: len(Gemini(wert).verfuegbar()),
                                     lambda n: (testen.setEnabled(True), k_stand.setText(f"Funktioniert, {n} Modelle verfügbar")), fehler)
        testen.clicked.connect(test)
        yield self._abschnitt(
            "Google Gemini (freiwillig)", text(
                "Schreibt Anschreiben freier als die Textbausteine. Den Schlüssel gibt es kostenlos, mit begrenzter Zahl an Anfragen "
                "pro Tag. Ist das Limit erreicht, baut Jobradar mit Textbausteinen weiter. Lebenslauf und Anzeige gehen dafür an "
                "Google, ohne Straße, Telefon und Mail.", still=True, umbruch=True),
            self._reihe("Schlüssel", "", self.g_ki),
            zeile(self._link("Kostenlosen Schlüssel erstellen", "https://aistudio.google.com/apikey"), None, testen), k_stand,
            self._reihe("Mappen von Gemini schreiben lassen", "", self._schalter("ki_mappe")),
            self._reihe("Neue Stellen von Gemini benoten lassen", "Verbraucht viele Anfragen", self._schalter("ki_aktiv")),
            self._reihe("Höchstens je Suche", "", self._zahl("ki_limit", 1, 200, "Stellen")))

        a, b, sichern = self._geheim("adzuna_id"), self._geheim("adzuna_key"), PushButton(FluentIcon.SAVE, "Speichern")
        sichern.clicked.connect(lambda: self._merken("adzuna_id", a.text()) and self._merken("adzuna_key", b.text())
                                and self.fenster.hinweis("Gespeichert"))
        yield self._abschnitt("Adzuna (freiwillig)", text("Eine Jobbörse mehr, Schlüssel nach kostenloser Anmeldung.", still=True),
                              self._reihe("App-ID", "", a), self._reihe("App-Key", "", b),
                              zeile(self._link("Schlüssel holen", "https://developer.adzuna.com/"), None, sichern))

    def _programm(self):
        self.start = SwitchButton()
        self.start.setOnText("An")
        self.start.setOffText("Aus")
        self.start.setChecked(autostart.aktiv())
        self.start.setEnabled(autostart.moeglich())
        self.start.checkedChanged.connect(autostart.setzen)
        ordner, daten = PushButton(FluentIcon.FOLDER, "Öffnen"), PushButton(FluentIcon.FOLDER, "Öffnen")

        def mappen():
            mappenordner().mkdir(parents=True, exist_ok=True)
            datei_oeffnen(mappenordner())
        ordner.clicked.connect(mappen)
        daten.clicked.connect(lambda: datei_oeffnen(self.kern.ordner))
        yield self._abschnitt(
            "Programm", self._reihe("Aussehen", "", self._wahl("aussehen", (("System", "Wie Windows"), ("Hell", "Hell"), ("Dunkel", "Dunkel")))),
            self._reihe("Mit Windows starten", "Läuft dann unten rechts neben der Uhr", self.start),
            self._reihe("Ans Nachfassen erinnern nach", "Bewerbungen ohne Antwort", self._zahl("nachfassen_tage", 0, 90, "Tagen", 1, "nie")))
        yield self._abschnitt("Ordner", self._reihe("Bewerbungsmappen", str(mappenordner()), ordner),
                              self._reihe("Daten von Jobradar", str(self.kern.ordner), daten))
        self.protokoll = PlainTextEdit()
        self.protokoll.setReadOnly(True)
        self.protokoll.setFixedHeight(230)
        self.protokoll.setPlainText("\n".join(self.kern.protokoll))
        self.kern.meldung.connect(lambda _: self.protokoll.appendPlainText(self.kern.protokoll[-1]))
        yield self._abschnitt("Protokoll", self.protokoll)
        yield karte(text(f"Jobradar {'Version ' + str(BAU) if BAU else 'aus dem Quelltext'}", StrongBodyLabel),
                    text("Aktualisiert sich beim Start von selbst. Freie Software unter GPL 3, Oberfläche mit PySide6 und "
                         "QFluentWidgets.", still=True, umbruch=True),
                    zeile(self._link("Quelltext", "https://github.com/Fazeris/jobradar"), None))

    def auffrischen(self):
        self.laedt = True
        for f in self.lesen:
            f()
        self.laedt = False
        for name, feld in self.dateien.items():
            wert = getattr(self.kern.e, name)
            da = wert if isinstance(wert, list) else [wert] if wert else []
            feld.setText(", ".join(Path(d).name for d in da) or "noch nichts gewählt")
