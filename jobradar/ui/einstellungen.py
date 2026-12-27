"""Seite „Einstellungen“. Jede Änderung wird sofort gespeichert."""
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QGraphicsOpacityEffect, QLabel, QWidget
from qfluentwidgets import (Action, CaptionLabel, CheckBox, ComboBox, FlowLayout, FluentIcon, LineEdit, PasswordLineEdit,
                            PlainTextEdit, PopUpAniStackedWidget, PrimaryPushButton, PushButton, RoundMenu, ScrollArea, SegmentedWidget,
                            SpinBox, StrongBodyLabel, SwitchButton)

from .. import BAU, autostart, baukasten, unterlagen
from ..bewertung import KiFehler
from ..einstellungen import schluessel_lesen, schluessel_setzen
from ..ki import Gemini
from ..mappe import lesbar
from ..profil import VORLAGEN
from ..scan import QUELLEN
from .bauen import ANREDE, DESIGN, FARBE, SCHRIFT
from .kern import mappenordner
from .stil import (Marken, Schild, Teileliste, adresse_oeffnen, datei_oeffnen, karte, kopf, kopieren, leeren, spalte,
                   teile_eintraege, text, vorschaubild, wahlfeld, zeile)

REITER = (("suche", "Suche"), ("unterlagen", "Unterlagen"), ("mappe", "Mappe"), ("konten", "Konten"),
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
        self.sperre, self.lesen, self.laedt, self.vorschau = RadSperre(self), [], False, {}
        self.reiter, self.stapel = SegmentedWidget(), PopUpAniStackedWidget()
        for n, (k, name) in enumerate(REITER):
            self.reiter.addItem(k, name)
            self.stapel.addWidget(self._rolle(getattr(self, f"_{k}")()))
        self.reiter.currentItemChanged.connect(self._gewechselt)
        self.reiter.setCurrentItem("suche")
        self.setLayout(spalte(kopf("Einstellungen", "Änderungen gelten sofort"), 4, zeile(self.reiter, None), (self.stapel, 1),
                              rand=(28, 22, 16, 16)))
        self.auffrischen()

    def zeige(self, k):
        self.reiter.setCurrentItem(k)

    def _gewechselt(self, k):
        self.stapel.setCurrentIndex([r for r, _ in REITER].index(k))
        if k == "unterlagen":
            self._bilder()
        elif k == "suche":
            self._quellenstand()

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
        yield from self._wuensche()
        yield self._abschnitt("Nie zeigen", text("Wörter im Titel oder Firmennamen", CaptionLabel, still=True),
                              self._marken("ausschluss", "zum Beispiel Außendienst"))
        yield self._abschnitt(
            "Ablauf", self._reihe("Automatisch suchen alle", "", self._zahl("intervall_stunden", 1, 168, "Stunden")),
            self._reihe("Melden ab Note", "Darunter kommt keine Windows-Meldung", self._zahl("mindestnote", 0, 100, "", 5)),
            self._reihe("Alte Anzeigen verbergen nach", "", self._zahl("hoechstalter", 0, 365, "Tagen", 7, "nie")))
        self.quellen, reihen = {}, []
        for name in QUELLEN:
            s, stand = SwitchButton(), text("", CaptionLabel, still=True, umbruch=True)
            s.setOnText("An")
            s.setOffText("Aus")
            self._binden("quellen_aus", s, s.checkedChanged,
                         lambda n=name, s=s: [q for q in QUELLEN if (q in self.kern.e.quellen_aus if q != n else not s.isChecked())],
                         lambda w, n=name, s=s: s.setChecked(n not in w))
            self.quellen[name] = stand
            reihen.append(zeile((spalte(text(name), stand, abstand=1), 1), s, abstand=16))
        yield self._abschnitt("Jobbörsen", text("Darunter steht das Ergebnis der letzten Suche. Indeed, StepStone und LinkedIn lassen "
                                                "Programme nicht suchen. Bewerbungen dort erkennt Jobradar über deine Mails.",
                                                CaptionLabel, still=True, umbruch=True), *reihen)
        self._quellenstand()

    def _quellenstand(self):
        for name, feld in self.quellen.items():
            feld.setText(self.kern.speicher.merker(f"stand:{name}") or ("Braucht einen Schlüssel, siehe Konten" if name == "Adzuna"
                                                                       else "noch nicht durchsucht"))

    def _wuensche(self):
        yield self._abschnitt(
            "Was dir wichtig ist", text("Verändert die Note der Stellen", CaptionLabel, still=True),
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
        self.blaetter, flaechen = {}, {}
        for name in ("lebenslauf", "zeugnisse", "unterschrift"):
            w = flaechen[name] = QWidget()
            self.blaetter[name] = FlowLayout(w)
            self.blaetter[name].setContentsMargins(0, 0, 0, 0)

        def knopf(name, titel):
            k = PushButton(FluentIcon.ADD, titel)
            k.clicked.connect(lambda: self._datei(name))
            return k
        yield self._abschnitt("Lebenslauf und Unterschrift", zeile(
            flaechen["lebenslauf"], (flaechen["unterschrift"], 1), abstand=16),
            zeile(knopf("lebenslauf", "Lebenslauf (PDF)"), knopf("unterschrift", "Unterschrift (PNG)"), None))
        yield self._abschnitt("Zeugnisse", text("Anklicken zum Ansehen, verschieben, abschalten oder entfernen. Welche beiliegen, "
                                                "entscheidet Jobradar je Stelle, außer du legst es selbst fest.", CaptionLabel, still=True,
                                                umbruch=True), flaechen["zeugnisse"],
                              zeile(knopf("zeugnisse", "Zeugnis hinzufügen"), None),
                              self._reihe("Immer genau diese Auswahl und Reihenfolge", "Aus heißt: passend zur Stelle",
                                          self._schalter("zeugnisse_fest")))
        yield self._abschnitt(
            "Absender", *(self._reihe(t, "", self._text(n)) for n, t in (
                ("name", "Name"), ("strasse", "Straße und Nummer"), ("plz_ort", "PLZ und Ort"), ("telefon", "Telefon"),
                ("mail", "E-Mail"))))
        self.stationen = QWidget()
        self.stationen.setLayout(spalte(abstand=10))
        yield self._abschnitt("Was im Lebenslauf erkannt wurde", text(
            "Automatisch heißt: Jobradar entscheidet je Stelle. Kurze Stationen ohne Bezug fallen dann weg. „Nie“ nimmt die Station "
            "ganz heraus, auch aus Anschreiben und Zeugnissen.", CaptionLabel, still=True, umbruch=True), self.stationen)
        feld = self._feld("profiltext", "", 260)
        self.uhr = QTimer(self, singleShot=True, interval=1200)
        self.uhr.timeout.connect(self._stationen)
        feld.textChanged.connect(self.uhr.start)
        yield self._abschnitt("Text aus dem Lebenslauf", text("Daraus entstehen die Mappen. Fehler hier verbessern.", CaptionLabel,
                                                              still=True), feld)

    def _stationen(self):
        e = self.kern.e
        leeren(self.stationen.layout())
        wahl = baukasten.stationswahl(None, e) if e.profiltext else []
        if not wahl:
            self.stationen.layout().addWidget(text("Noch nichts erkannt", still=True))
        for z in wahl:
            c = wahlfeld((("", "Automatisch"), ("immer", "Immer"), ("nie", "Nie")), e.stationen.get(z["kennung"], ""), 140)
            c.installEventFilter(self.sperre)

            def setzen(_, k=z["kennung"], c=c):
                e.stationen.pop(k, None)
                if c.currentData():
                    e.stationen[k] = c.currentData()
                self.kern.spaeter_sichern()
            c.currentIndexChanged.connect(setzen)
            w = QWidget()
            w.setLayout(self._reihe(z["titel"], "  ·  ".join(t for t in (z["art"], z["zeitraum"], z["firma"]) if t), c))
            self.stationen.layout().addWidget(w)

    def _bilder(self):
        """Vorschaubilder der Unterlagen, erst wenn der Reiter offen ist"""
        e = self.kern.e
        for name, fluss in self.blaetter.items():
            wert = getattr(e, name)
            leeren(fluss)
            for n, d in enumerate(wert if isinstance(wert, list) else [wert] if wert else []):
                fluss.addWidget(self._blatt(name, n, d))

    def _blatt(self, name, n, datei):
        e, breite = self.kern.e, 200 if name == "unterschrift" else 104
        aus = name == "zeugnisse" and Path(datei).name in e.zeugnisse_aus
        if datei not in self.vorschau:
            self.vorschau[datei] = vorschaubild(datei, breite)
        bild = QLabel()
        bild.setPixmap(self.vorschau[datei])
        bild.setFixedSize(breite, 72 if name == "unterschrift" else 147)
        bild.setAlignment(Qt.AlignCenter)
        titel = text(lesbar(Path(datei).stem)[:44], CaptionLabel, still=aus, umbruch=True)
        titel.setFixedSize(breite, 34)
        k = karte(bild, titel, *([Schild("Aus", "#6B7280")] if aus else []), rand=(8, 8, 8, 8), abstand=6)
        k.setCursor(Qt.PointingHandCursor)
        if aus:
            blass = QGraphicsOpacityEffect(bild)
            blass.setOpacity(0.35)
            bild.setGraphicsEffect(blass)

        def menue(ev):
            m = RoundMenu(parent=self)
            eintraege = [(FluentIcon.VIEW, "Ansehen", lambda: datei_oeffnen(datei))]
            if name == "zeugnisse":
                if n:
                    eintraege.append((FluentIcon.LEFT_ARROW, "Nach vorn", lambda: self._zeugnis(n, "vor")))
                eintraege += [(FluentIcon.HIDE if not aus else FluentIcon.VIEW, "Wieder einschalten" if aus else "Nie beilegen",
                               lambda: self._zeugnis(n, "schalten")),
                              (FluentIcon.DELETE, "Entfernen", lambda: self._zeugnis(n, "weg"))]
            for b, t, tun in eintraege:
                m.addAction(Action(b, t, triggered=lambda *_, tun=tun: tun()))
            m.exec(ev.globalPosition().toPoint())
        k.mouseReleaseEvent = menue
        return k

    def _zeugnis(self, n, was):
        e = self.kern.e
        datei = Path(e.zeugnisse[n])
        if was == "vor":
            e.zeugnisse.insert(n - 1, e.zeugnisse.pop(n))
        elif was == "schalten":
            e.zeugnisse_aus.remove(datei.name) if datei.name in e.zeugnisse_aus else e.zeugnisse_aus.append(datei.name)
        else:
            e.zeugnisse.pop(n)
            if self.kern.ordner in datei.parents:  # nur die eigene Kopie, nie das Original
                datei.unlink(missing_ok=True)
        self.kern.sichern()
        self._bilder()

    def _mappe(self):
        yield self._abschnitt(
            "Aussehen", self._reihe("Design", "", self._wahl("design", DESIGN)), self._reihe("Farbe", "Für Name und Überschriften",
                                                                                            self._wahl("farbe", FARBE)),
            self._reihe("Schrift", "", self._wahl("schrift", SCHRIFT)))
        self.teile = Teileliste()
        yield self._abschnitt("Aufbau", text("Reihenfolge in der PDF. Beim Bauen lässt sich alles je Stelle ändern.", CaptionLabel,
                                             still=True), self._binden("teile", self.teile, self.teile.geaendert, self.teile.an,
                                                                       lambda w: self.teile.setzen(teile_eintraege(w))),
                              self._reihe("Lebenslauf je Stelle neu setzen", "Aus heißt: deine PDF wird unverändert eingebunden",
                                          self._schalter("lebenslauf_neu")))
        yield self._abschnitt(
            "Anschreiben",
            self._reihe("Du oder Sie", "Automatisch richtet sich nach der Anzeige", self._wahl("anrede", ANREDE)),
            self._reihe("Wann du anfangen kannst", "Ergibt: „Ich kann ab sofort anfangen, in Vollzeit.“", self._text("eintritt", "ab sofort", 210)),
            self._reihe("Umfang", "", self._text("umfang", "Vollzeit", 210)),
            self._reihe("Gehaltswunsch", "Brutto im Monat", self._text("gehaltswunsch", "zum Beispiel 2.800 Euro", 210)),
            self._reihe("Gehaltswunsch nennen", "", self._wahl("gehalt_nennen", (
                ("gefragt", "Wenn die Anzeige fragt"), ("immer", "Immer"), ("nie", "Nie")))),
            self._reihe("Satz aus einem Zeugnis zitieren", "", self._schalter("zeugniszitat")))
        yield self._abschnitt("Nie erwähnen", self._marken("nicht_erwaehnen", "Wort, Eingabetaste fügt hinzu"))
        yield self._abschnitt("Eigene Textbausteine", text("Je Zeile ein Satz. Beim Bearbeiten des Anschreibens mit einem Klick einfügbar.",
                                                           CaptionLabel, still=True, umbruch=True),
                              self._feld("bausteine", "zum Beispiel: Den Führerschein Klasse B habe ich."))
        yield self._abschnitt("Zusätzlich für Gemini", text("Was Gemini außerdem wissen soll", CaptionLabel, still=True),
                              self._feld("angaben", ""))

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
            if name == "zeugnisse":
                unterlagen.zeugnisse_ergaenzen(self.kern.ordner, e, wahl)
            else:
                unterlagen.dateien_ablegen(self.kern.ordner, e, name, wahl)
            if name == "lebenslauf":
                unterlagen.profil_lesen(e, e.lebenslauf)
        except unterlagen.UnterlagenFehler as f:
            self.fenster.hinweis("Nicht übernommen", str(f), "error")
        self.kern.sichern()
        self.auffrischen()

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
        self.protokoll.setFixedHeight(320)
        self.protokoll.setMaximumBlockCount(2000)
        self.protokoll.setPlainText("\n".join(self.kern.protokoll))
        self.kern.meldung.connect(lambda _: self.protokoll.appendPlainText(self.kern.protokoll[-1]))
        kopie, oeffnen = PushButton(FluentIcon.COPY, "Kopieren"), PushButton(FluentIcon.DOCUMENT, "Datei öffnen")
        kopie.clicked.connect(lambda: (kopieren("\n".join(self.kern.protokoll)), self.fenster.hinweis("Protokoll kopiert")))
        oeffnen.clicked.connect(lambda: datei_oeffnen(self.kern.protokolldatei))
        yield self._abschnitt("Protokoll", text("Was gesucht, gelesen, gebaut und geändert wurde", CaptionLabel, still=True),
                              self.protokoll, zeile(kopie, oeffnen, None))
        yield karte(text(f"Jobradar {'Version ' + str(BAU) if BAU else 'aus dem Quelltext'}", StrongBodyLabel),
                    text("Aktualisiert sich beim Start von selbst. Freie Software unter GPL 3, Oberfläche mit PySide6 und "
                         "QFluentWidgets.", still=True, umbruch=True),
                    zeile(self._link("Quelltext", "https://github.com/Fazeris/jobradar"), None))

    def auffrischen(self):
        self.laedt = True
        for f in self.lesen:
            f()
        self.laedt = False
        self.vorschau.clear()
        self._stationen()
        if self.reiter.currentRouteKey() == "unterlagen":
            self._bilder()
