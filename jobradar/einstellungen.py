"""Einstellungen als JSON, Zugangsschlüssel nur im Anmeldespeicher des Betriebssystems."""
import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DIENST = "Jobradar"
SCHLUESSEL = ("adzuna_id", "adzuna_key", "gemini", "gmail")
# Darf aus der Datei jobradar.json eines Import-ZIPs kommen
IMPORT = ("suchbegriffe", "kenntnisse", "ort", "umkreis", "remote", "arbeitszeit", "zeitarbeit", "ausschluss", "wuensche",
          "mindestnote", "angebote", "homeoffice", "mindestgehalt", "oeffentlich", "wunschfirmen", "name", "strasse",
          "plz_ort", "telefon", "mail", "mail_adresse", "angaben")


def datenordner() -> Path:
    if os.environ.get("JOBRADAR_DATEN"):
        ordner = Path(os.environ["JOBRADAR_DATEN"])
    elif sys.platform == "win32":
        ordner = Path(os.environ["LOCALAPPDATA"]) / "Jobradar"
    else:
        ordner = Path.home() / ".jobradar"
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


@dataclass
class Einstellungen:
    suchbegriffe: list = field(default_factory=list)
    kenntnisse: list = field(default_factory=list)
    profiltext: str = ""
    ort: str = "Kronach"
    umkreis: int = 50
    remote: bool = True
    arbeitszeit: list = field(default_factory=list)  # vz, tz, mj; leer = alles
    zeitarbeit: bool = False
    ausschluss: list = field(default_factory=list)
    wuensche: str = ""
    mindestnote: int = 60
    intervall_stunden: int = 12
    ki_aktiv: bool = False
    ki_limit: int = 25
    mail_adresse: str = ""
    angebote: list = field(default_factory=lambda: ["arbeit", "ausbildung"])
    homeoffice: str = "egal"  # egal, lieber, unbedingt
    mindestgehalt: int = 0  # brutto im Monat, 0 = egal
    oeffentlich: bool = False
    wunschfirmen: list = field(default_factory=list)
    hoechstalter: int = 0  # Tage, 0 = egal
    firmen_verbergen: bool = False
    sortierung: str = "Relevanz"
    aussehen: str = "System"
    # Für Bewerbungsmappen
    name: str = ""
    strasse: str = ""
    plz_ort: str = ""
    telefon: str = ""
    mail: str = ""
    angaben: str = ""
    lebenslauf: str = ""
    ki_mappe: bool = True  # wirkt nur mit Gemini-Schlüssel
    lebenslauf_neu: bool = True  # je Stelle neu schreiben statt der eigenen PDF
    zeugnisse: list = field(default_factory=list)
    unterschrift: str = ""
    nachfassen_tage: int = 14
    mindestnote_anzeigen: bool = True

    @classmethod
    def laden(cls, ordner: Path) -> "Einstellungen":
        datei = ordner / "einstellungen.json"
        if not datei.exists():
            return cls()
        daten = json.loads(datei.read_text(encoding="utf-8"))
        bekannt = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in daten.items() if k in bekannt})

    def speichern(self, ordner: Path) -> None:
        neu = ordner / "einstellungen.json.neu"
        neu.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        neu.replace(ordner / "einstellungen.json")

    def importieren(self, daten: dict) -> list:
        """Übernimmt nur bekannte Felder mit passendem Typ."""
        neu = []
        for name in IMPORT:
            if name in daten and type(daten[name]) is type(getattr(self, name)):
                setattr(self, name, daten[name])
                neu.append(name)
        return neu

    def suchkennung(self) -> str:
        """Ändert sich diese Kennung, wird wieder der volle Zeitraum durchsucht."""
        return json.dumps([sorted(self.suchbegriffe), self.ort, self.umkreis, self.remote,
                           sorted(self.arbeitszeit), self.zeitarbeit, sorted(self.ausschluss),
                           sorted(self.angebote)])


def schluessel_lesen(name: str) -> str:
    import keyring
    try:
        return keyring.get_password(DIENST, name) or ""
    except keyring.errors.KeyringError:
        return ""


def schluessel_setzen(name: str, wert: str) -> None:
    import keyring
    if wert:
        keyring.set_password(DIENST, name, wert)
    elif schluessel_lesen(name):
        keyring.delete_password(DIENST, name)
