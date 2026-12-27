"""Lebenslauf, Zeugnisse und Unterschrift in den Datenordner übernehmen, einzeln oder als ZIP."""
import json
import shutil
import zipfile
from pathlib import Path

from .mappe import paket_sortieren
from .profil import kontakt, pdf_text, vorschlag

EINSTELLUNGEN = "jobradar.json"


class UnterlagenFehler(Exception):
    pass


def ablegen(ordner: Path, e, name: str, inhalte: list) -> None:
    """inhalte: (Dateiname, Bytes). Ersetzt, was bisher da war."""
    ziel = ordner / "unterlagen" / name
    try:
        shutil.rmtree(ziel, ignore_errors=True)
        ziel.mkdir(parents=True, exist_ok=True)
        for dateiname, inhalt in inhalte:
            (ziel / dateiname).write_bytes(inhalt)
    except OSError as f:
        raise UnterlagenFehler(f"Datei nicht übernommen: {f}") from None
    pfade = [str(ziel / n) for n, _ in inhalte]
    setattr(e, name, pfade if name == "zeugnisse" else (pfade or [""])[0])


def dateien_ablegen(ordner: Path, e, name: str, dateien: list) -> None:
    try:
        inhalte = [(Path(d).name, Path(d).read_bytes()) for d in dateien]
    except OSError as f:
        raise UnterlagenFehler(f"Datei nicht lesbar: {f}") from None
    ablegen(ordner, e, name, inhalte)


def zeugnisse_ergaenzen(ordner: Path, e, dateien: list) -> None:
    """Neue Zeugnisse zu den vorhandenen. Gleicher Name ersetzt."""
    ziel = ordner / "unterlagen" / "zeugnisse"
    try:
        ziel.mkdir(parents=True, exist_ok=True)
        for d in map(Path, dateien):
            neu = ziel / d.name
            if d.resolve() != neu.resolve():
                neu.write_bytes(d.read_bytes())
            if str(neu) not in e.zeugnisse:
                e.zeugnisse.append(str(neu))
    except OSError as f:
        raise UnterlagenFehler(f"Datei nicht übernommen: {f}") from None


def profil_lesen(e, datei: str) -> None:
    """Text, Suchbegriffe, Kenntnisse und Kontaktdaten aus dem Lebenslauf. Vorhandenes bleibt."""
    try:
        text = pdf_text(datei)
    except Exception as f:  # pypdf wirft je nach defekter Datei sehr verschiedene Fehler
        raise UnterlagenFehler(f"PDF nicht lesbar: {f}") from None
    e.profiltext = text
    begriffe, kenntnisse = vorschlag(text)
    if not e.suchbegriffe:
        e.suchbegriffe = begriffe
    e.kenntnisse = list(dict.fromkeys([*e.kenntnisse, *kenntnisse]))
    for name, wert in kontakt(text).items():
        if not getattr(e, name).strip():
            setattr(e, name, wert)


def paket_einlesen(ordner: Path, e, datei: str) -> str:
    """ZIP mit Unterlagen, auf Wunsch mit fertigen Einstellungen. Gibt eine Zusammenfassung zurück."""
    try:
        with zipfile.ZipFile(datei) as z:
            if sum(i.file_size for i in z.infolist()) > 200_000_000:
                raise ValueError("Das ZIP ist zu groß")
            wahl = paket_sortieren(z.namelist())
            inhalte = {k: [(Path(n).name, z.read(n)) for n in namen] for k, namen in wahl.items()}
            vorgaben = json.loads(z.read(EINSTELLUNGEN)) if EINSTELLUNGEN in z.namelist() else {}
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as f:
        raise UnterlagenFehler(f"ZIP nicht lesbar: {f}") from None
    if not vorgaben and not any(inhalte.values()):
        raise UnterlagenFehler("In diesem ZIP sind keine passenden Unterlagen")
    uebernommen = e.importieren(vorgaben) if isinstance(vorgaben, dict) else []
    for name, teile in inhalte.items():
        if teile:
            ablegen(ordner, e, name, teile)
    if inhalte["lebenslauf"]:
        profil_lesen(e, e.lebenslauf)
    teile = []
    if inhalte["lebenslauf"]:
        teile.append("Lebenslauf")
    if inhalte["zeugnisse"]:
        teile.append(f"{len(inhalte['zeugnisse'])} Zeugnisse")
    if inhalte["unterschrift"]:
        teile.append("Unterschrift")
    if uebernommen:
        teile.append("Sucheinstellungen")
    return ", ".join(teile)
