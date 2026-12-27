"""Verbindet Oberfläche, Datenbank und Hintergrundarbeit."""
import threading
from collections import deque
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .. import ansicht, mappe, pruefen, scan, versand
from ..bewertung import KiFehler, stichwortnote
from ..einstellungen import Einstellungen, datenordner, schluessel_lesen
from ..ki import JE_MAPPE, Gemini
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
    verschwunden = Signal(object)  # vorgemerkte Stellen, deren Anzeige weg ist
    _ruf = Signal(object)

    def __init__(self):
        super().__init__()
        self.ordner = datenordner()
        self.e = Einstellungen.laden(self.ordner)
        self.speicher = Speicher(self.ordner / "jobradar.db")
        self.laeuft, self.protokolldatei = False, self.ordner / "protokoll.txt"
        self.protokoll = deque(self._altes_protokoll(), maxlen=2000)
        self.warteschlange, self.baut = deque(), 0
        self.baubeginn, self.gemini = datetime.now(), None
        self.benotet = self.nochmal = self.prueft = False
        self._ruf.connect(lambda f: f())
        self._sichern = QTimer(self, singleShot=True, interval=700)
        self._sichern.timeout.connect(self.sichern)

    def _altes_protokoll(self) -> list:
        try:
            zeilen = self.protokolldatei.read_text(encoding="utf-8").splitlines()[-1500:]
            self.protokolldatei.write_text("".join(f"{z}\n" for z in zeilen), encoding="utf-8")
            return zeilen
        except OSError:
            return []

    def melden(self, inhalt: str):
        self.protokoll.append(f"{datetime.now():%d.%m. %H:%M:%S}  {inhalt}")
        try:
            with open(self.protokolldatei, "a", encoding="utf-8") as f:
                f.write(self.protokoll[-1] + "\n")
        except OSError:
            pass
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
                self.melden(f"Achtung: {f}")
            self.melden(f"Fertig: {erg.neu} neue Stellen, {len(erg.melden)} ab Mindestnote")
            self.geaendert.emit()
            self.gesucht.emit(erg)
            self.nachpruefen()
        self.im_hintergrund(lambda: scan.scannen(e, self.speicher, self.aus_thread), fertig,
                            lambda f: fertig(scan.Ergebnis(fehler=[f"Suche abgebrochen: {type(f).__name__}: {f}"])))

    def faellig(self) -> bool:
        return not self.laeuft and scan.faellig(self.speicher, self.e, datetime.now())

    def nachpruefen(self):
        """Im Hintergrund: sind die Anzeigen noch online, und an wen geht die Bewerbung?"""
        if self.prueft:
            return
        self.prueft, note = True, self.e.mindestnote
        self.speicher.merken("letzte_pruefung", datetime.now().isoformat())

        def fertig(weg):
            self.prueft = False
            self.geaendert.emit()
            if weg:
                self.verschwunden.emit(weg)

        def fehler(f):
            self.melden(f"Anzeigen nicht geprüft: {type(f).__name__}: {f}")
            fertig([])
        self.im_hintergrund(lambda: pruefen.durchgang(self.speicher, note, self.aus_thread), fertig, fehler)

    def pruefung_faellig(self) -> bool:
        zuletzt = self.speicher.merker("letzte_pruefung")
        return not self.laeuft and not self.prueft and (
            not zuletzt or datetime.now() - datetime.fromisoformat(zuletzt) > timedelta(hours=12))

    def pruefe(self, id_, fertig, mail=True, fehler=None):
        """Eine Stelle sofort prüfen. fertig(Stelle, neu verschwunden)"""
        def arbeit():
            weg = pruefen.pruefe(self.speicher, self.speicher.eine(id_))
            s = self.speicher.eine(id_)
            if mail and not self.kontakt(s):
                pruefen.suche_mail(self.speicher, s)
            return weg

        def gut(weg):
            self.geaendert.emit()
            fertig(self.speicher.eine(id_), weg)
        self.im_hintergrund(arbeit, gut, fehler)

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
            self.melden(f"Status {status}: {self.speicher.eine(i)['titel'][:70]}")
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
        return s["kontakt"] or versand.adresse_finden(s["beschreibung"]) or s["mail"]

    def fundort(self, s) -> str:
        """Woher die Adresse kommt, damit man ihr nicht blind traut."""
        if s["kontakt"]:
            return "von dir benutzt"
        if versand.adresse_finden(s["beschreibung"]) or s["mail_quelle"] == "Anzeige":
            return "aus der Anzeige"
        return f"von {s['mail_quelle']}, bitte prüfen" if s["mail"] else ""

    def mappen_abgleichen(self):
        aus, ein = mappe.abgleichen(self.speicher, mappenordner())
        if aus or ein:
            self.melden(f"Mappen abgeglichen: {aus} gelöschte ausgetragen, {ein} wieder zugeordnet")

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

    def bauen(self, ids, aenderung=None):
        """aenderung: Einstellungen, die nur für diese Mappe gelten"""
        for i in ids:
            if i != self.baut and i not in (w for w, _ in self.warteschlange):
                self.warteschlange.append((i, aenderung or {}))
                self.baustand.emit(i, "Wartet")
        self._naechste()

    def ohne_gemini(self):
        """Nicht länger warten, die laufende Mappe entsteht aus Textbausteinen."""
        if self.gemini:
            self.gemini.stopp.set()

    def _naechste(self):
        if self.baut or not self.warteschlange:
            return
        id_, aenderung = self.warteschlange.popleft()
        self.baut = id_
        s, e = dict(self.speicher.eine(id_)), replace(deepcopy(self.e), **aenderung)
        beginn = self.baubeginn = datetime.now()
        self.melden(f"Mappe: {s['titel'][:70]}, {s['firma'][:40]}, {'mit Gemini' if e.ki_mappe and schluessel_lesen('gemini') else 'mit Textbausteinen'}")
        schluessel = schluessel_lesen("gemini") if e.ki_mappe else ""
        unterlagen = mappe.Unterlagen(Path(e.lebenslauf) if e.lebenslauf else None, [Path(z) for z in e.zeugnisse],
                                      Path(e.unterschrift) if e.unterschrift else None)

        def melde(t):
            self._ruf.emit(lambda: (self.baustand.emit(id_, t), self.melden(f"    {t}")))

        def ende():
            self.baut, self.gemini = 0, None
            self.baustand.emit(id_, "")
            self.geaendert.emit()
            self._naechste()

        def fertig(erg):
            self.speicher.mappe_setzen(id_, erg["ordner"])
            self.speicher.eintragen(id_, "Bewerbungsmappe gebaut")
            if self.speicher.eine(id_)["status"] == "neu":
                self.speicher.status_setzen(id_, "interessant")
            f = erg["fassungen"][erg["beste"]]
            self.melden(f"Mappe fertig nach {(datetime.now() - beginn).total_seconds():.0f} s: beste Fassung {erg['beste'] + 1} mit Note "
                        f"{f['note']}, {f['abgedeckt']} von {erg['keywords']} Schlagwörtern belegt und genannt, {f['seiten']} Seiten")
            for h in erg["hinweise"]:
                self.melden(f"    {h}")
            ende()
            self.gebaut.emit(id_, erg)
            if not self.kontakt(self.speicher.eine(id_)):
                self.im_hintergrund(lambda: pruefen.suche_mail(self.speicher, self.speicher.eine(id_)),
                                    lambda _: self.geaendert.emit())

        def fehler(f):
            t = str(f) if isinstance(f, (mappe.MappeFehler, KiFehler)) else f"Mappe nicht gebaut: {type(f).__name__}: {f}"
            self.melden(t)
            ende()
            self.baufehler.emit(id_, t)
        ki = self.gemini = Gemini(schluessel) if schluessel else None
        if ki:
            ki.frist_setzen(JE_MAPPE)

        def arbeit():
            if not s["weg"] and not pruefen.frisch(s, 2):
                melde("Prüft, ob die Anzeige noch online ist")
                if pruefen.pruefe(self.speicher, s):
                    raise mappe.MappeFehler("Die Anzeige ist nicht mehr online, deshalb wurde keine Mappe gebaut. "
                                            "Noch einmal auf „Mappe bauen“ klicken baut sie trotzdem.")
            return mappe.bauen(s, e, ki, unterlagen, mappenordner(), melde)
        self.im_hintergrund(arbeit, fertig, fehler)
