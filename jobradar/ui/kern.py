"""Verbindet Oberfläche, Datenbank und Hintergrundarbeit."""
import threading
from collections import deque
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .. import ansicht, mappe, scan, versand
from ..bewertung import KiFehler, stichwortnote
from ..einstellungen import Einstellungen, datenordner, schluessel_lesen
from ..ki import Gemini
from ..modell import Stelle
from ..postfach import Gmail, PostfachFehler, abgleichen
from ..speicher import Speicher


def mappenordner() -> Path:
    dokumente = Path.home() / "Documents"
    return (dokumente if dokumente.is_dir() else Path.home()) / "Jobradar Bewerbungen"


class Kern(QObject):
    geaendert = Signal()  # Stellen oder Status
    eingestellt = Signal()  # Einstellungen
    meldung = Signal(str)
    beschaeftigt = Signal(bool)
    gebaut = Signal(int, object)  # Stelle, Ergebnis
    baustand = Signal(int, str)  # Stelle, Text; leer heißt fertig
    baufehler = Signal(int, str)
    gesucht = Signal(object)
    _ruf = Signal(object)

    def __init__(self):
        super().__init__()
        self.ordner = datenordner()
        self.e = Einstellungen.laden(self.ordner)
        self.speicher = Speicher(self.ordner / "jobradar.db")
        self.laeuft, self.protokoll = False, deque(maxlen=500)
        self.warteschlange, self.baut = deque(), 0
        self.benotet = self.nochmal = False
        self._ruf.connect(lambda f: f())
        self._sichern = QTimer(self, singleShot=True, interval=700)
        self._sichern.timeout.connect(self.sichern)

    def melden(self, inhalt: str):
        self.protokoll.append(f"{datetime.now():%d.%m. %H:%M:%S}  {inhalt}")
        self.meldung.emit(inhalt)

    def im_hintergrund(self, arbeit, fertig, fehler=None):
        def lauf():
            try:
                erg = arbeit()
            except Exception as f:
                self._ruf.emit(lambda f=f: (fehler or self._unerwartet)(f))
                return
            self._ruf.emit(lambda: fertig(erg))
        threading.Thread(target=lauf, daemon=True).start()

    def _unerwartet(self, f):
        self.melden(f"Fehler: {type(f).__name__}: {f}")

    def aus_thread(self, inhalt: str):
        self._ruf.emit(lambda: self.melden(inhalt))

    # Einstellungen --------------------------------------------------------
    def spaeter_sichern(self):
        self._sichern.start()

    def sichern(self):
        """Sofort schreiben, die Noten im Hintergrund neu berechnen."""
        self._sichern.stop()
        try:
            self.e.speichern(self.ordner)
        except OSError as f:
            self.melden(f"Nicht gespeichert: {f}")
            return
        self.eingestellt.emit()
        if self.benotet:
            self.nochmal = True
            return
        self.benotet, e = True, deepcopy(self.e)

        def fertig(_):
            self.benotet = False
            self.geaendert.emit()
            if self.nochmal:
                self.nochmal = False
                self.sichern()

        def fehler(f):
            self.melden(f"Noten nicht aktualisiert: {type(f).__name__}")
            fertig(None)
        self.im_hintergrund(lambda: self.speicher.neu_benoten(lambda z: stichwortnote(ansicht.als_stelle(z), e)), fertig, fehler)

    # Suche und Postfach ---------------------------------------------------
    def _belegen(self, an: bool):
        self.laeuft = an
        self.beschaeftigt.emit(an)

    def suchen(self):
        if self.laeuft or not self.e.suchbegriffe:
            return
        self._belegen(True)
        e = deepcopy(self.e)  # Kopie, damit Änderungen den laufenden Abruf nicht treffen

        def fertig(erg):
            self._belegen(False)
            for f in erg.fehler:
                self.melden(f)
            self.melden(f"Fertig: {erg.neu} neue Stellen, {len(erg.melden)} ab Mindestnote")
            self.geaendert.emit()
            self.gesucht.emit(erg)
        self.im_hintergrund(lambda: scan.scannen(e, self.speicher, self.aus_thread), fertig,
                            lambda f: fertig(scan.Ergebnis(fehler=[f"Suche abgebrochen: {type(f).__name__}: {f}"])))

    def faellig(self) -> bool:
        return not self.laeuft and scan.faellig(self.speicher, self.e, datetime.now())

    def gmail_bereit(self) -> bool:
        return bool(self.e.mail_adresse and schluessel_lesen("gmail"))

    def postfach(self, fertig):
        """fertig(Text, erfolgreich)"""
        if self.laeuft:
            return fertig("Gerade läuft eine Suche, bitte danach noch einmal", False)
        self._belegen(True)
        gmail = Gmail(self.e.mail_adresse, schluessel_lesen("gmail"))

        def ende(inhalt, gut):
            self._belegen(False)
            self.melden(inhalt)
            self.geaendert.emit()
            fertig(inhalt, gut)
        self.im_hintergrund(
            lambda: abgleichen(self.speicher, gmail, self.aus_thread),
            lambda erg: ende(f"{erg[0]} Bewerbungsmails, {erg[1]} Stellen neu als beworben erkannt", True),
            lambda f: ende(str(f) if isinstance(f, PostfachFehler) else f"Fehler: {type(f).__name__}: {f}", False))

    # Stellen --------------------------------------------------------------
    def status(self, ids, status: str, grund: str = ""):
        for i in ids:
            self.speicher.status_setzen(i, status, grund)
        self.geaendert.emit()

    def stelle_anlegen(self, titel, firma, ort, url, beschreibung) -> int:
        s = Stelle("Eigene", f"{datetime.now():%Y%m%d%H%M%S%f}", titel.strip(), firma.strip(), ort.strip(), url.strip(),
                   beschreibung.strip(), date.today().isoformat())
        if not self.speicher.anlegen(s, *stichwortnote(s, self.e)):
            return 0
        neu = next(z["id"] for z in self.speicher.alle() if z["quelle"] == s.quelle and z["quelle_id"] == s.quelle_id)
        self.speicher.status_setzen(neu, "interessant", "Von Hand hinzugefügt")
        self.geaendert.emit()
        return neu

    def kontakt(self, s) -> str:
        return s["kontakt"] or versand.adresse_finden(s["beschreibung"])

    def nachfassen(self) -> list:
        if not self.e.nachfassen_tage:
            return []
        return self.speicher.nachfassen((date.today() - timedelta(days=self.e.nachfassen_tage)).isoformat())

    # Mappen ---------------------------------------------------------------
    def bauhindernis(self) -> str:
        e = self.e
        if not e.profiltext:
            return "Zuerst unter Einstellungen, Unterlagen das ZIP oder den Lebenslauf einlesen"
        if not e.name or not e.plz_ort:
            return "Zuerst unter Einstellungen, Unterlagen Name und Anschrift eintragen"
        return ""

    def bauen(self, ids):
        for i in ids:
            if i != self.baut and i not in self.warteschlange:
                self.warteschlange.append(i)
                self.baustand.emit(i, "Wartet")
        self._naechste()

    def _naechste(self):
        if self.baut or not self.warteschlange:
            return
        id_ = self.baut = self.warteschlange.popleft()
        s, e = dict(self.speicher.eine(id_)), deepcopy(self.e)
        schluessel = schluessel_lesen("gemini") if e.ki_mappe else ""
        unterlagen = mappe.Unterlagen(Path(e.lebenslauf) if e.lebenslauf else None, [Path(z) for z in e.zeugnisse],
                                      Path(e.unterschrift) if e.unterschrift else None)

        def melde(t):
            self._ruf.emit(lambda: self.baustand.emit(id_, t))

        def ende():
            self.baut = 0
            self.baustand.emit(id_, "")
            self.geaendert.emit()
            self._naechste()

        def fertig(erg):
            self.speicher.mappe_setzen(id_, erg["ordner"])
            self.speicher.eintragen(id_, "Bewerbungsmappe gebaut")
            if self.speicher.eine(id_)["status"] == "neu":
                self.speicher.status_setzen(id_, "interessant")
            self.melden(f"Mappe fertig: {s['titel']}")
            ende()
            self.gebaut.emit(id_, erg)

        def fehler(f):
            t = str(f) if isinstance(f, (mappe.MappeFehler, KiFehler)) else f"Mappe nicht gebaut: {type(f).__name__}: {f}"
            self.melden(t)
            ende()
            self.baufehler.emit(id_, t)
        self.im_hintergrund(lambda: mappe.bauen(s, e, Gemini(schluessel) if schluessel else None, unterlagen,
                                                mappenordner(), melde), fertig, fehler)
