"""Holt beim Start die neueste Fassung von GitHub und ersetzt die eingerichtete .exe."""
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

from . import BAU, einrichten

NEUESTE = "https://api.github.com/repos/Fazeris/jobradar/releases/latest"
DOWNLOAD = "https://github.com/Fazeris/jobradar/releases/download/"


class UpdateFehler(Exception):
    pass


def moeglich() -> bool:
    return bool(BAU) and einrichten.autostart.moeglich() and not einrichten.noetig()


def suchen(geduld: float = 5):
    """(Baunummer, Adresse, Prüfsumme) der neueren Fassung, sonst None."""
    try:
        antwort = requests.get(NEUESTE, timeout=geduld, headers={"Accept": "application/vnd.github+json"})
        antwort.raise_for_status()
        daten = antwort.json()
        nummer = int(daten["tag_name"].removeprefix("build-"))
        if nummer <= BAU:
            return None
        datei = next(d for d in daten["assets"] if d["name"] == "Jobradar.exe")
        adresse, summe = datei["browser_download_url"], datei["digest"]
    except (requests.RequestException, ValueError, KeyError, TypeError, StopIteration) as f:
        raise UpdateFehler(f"Update-Prüfung nicht möglich: {type(f).__name__}") from f
    if not adresse.startswith(DOWNLOAD) or not str(summe).startswith("sha256:"):
        raise UpdateFehler("Update-Angaben unvollständig")
    return nummer, adresse, summe[7:]


def laden(adresse: str, summe: str, fortschritt=lambda anteil: None) -> Path:
    """Lädt neben die eingerichtete .exe und gibt die Datei nur bei passender Prüfsumme zurück."""
    neu = einrichten.ziel().with_name("Jobradar.neu.exe")
    pruefer, geladen = hashlib.sha256(), 0
    try:
        with requests.get(adresse, stream=True, timeout=20) as antwort, open(neu, "wb") as f:
            antwort.raise_for_status()
            gesamt = int(antwort.headers.get("Content-Length") or 0)
            for stueck in antwort.iter_content(1 << 18):
                f.write(stueck)
                pruefer.update(stueck)
                geladen += len(stueck)
                fortschritt(geladen / gesamt if gesamt else 0)
    except (requests.RequestException, OSError) as f:
        neu.unlink(missing_ok=True)
        raise UpdateFehler(f"Update nicht geladen: {type(f).__name__}") from f
    if pruefer.hexdigest() != summe:
        neu.unlink(missing_ok=True)
        raise UpdateFehler("Update beschädigt, alte Fassung bleibt")
    return neu


def einspielen(neu: Path) -> None:
    """Prüft die neue .exe und tauscht sie ein. Windows erlaubt das Umbenennen einer laufenden .exe."""
    exe, alt = einrichten.ziel(), einrichten.ziel().with_name("Jobradar.alt.exe")
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
            lauf = subprocess.run([str(neu), "--selbsttest"], cwd=ordner, timeout=120, env=einrichten.umgebung())
        if lauf.returncode:
            raise UpdateFehler("Neue Fassung startet nicht, alte bleibt")
        alt.unlink(missing_ok=True)
        os.replace(exe, alt)
        try:
            os.replace(neu, exe)
        except OSError:
            os.replace(alt, exe)
            raise
    except (OSError, subprocess.SubprocessError) as f:
        raise UpdateFehler(f"Update nicht eingespielt: {f}") from f
    finally:
        try:
            neu.unlink(missing_ok=True)
        except OSError:
            pass


def aufraeumen() -> None:
    try:
        einrichten.ziel().with_name("Jobradar.alt.exe").unlink(missing_ok=True)
    except OSError:
        pass  # die alte Fassung beendet sich gerade noch, dann beim nächsten Start


def beim_start(still: bool) -> bool:
    """True, wenn eine neue Fassung bereitliegt und dieser Start sie nur noch starten soll."""
    try:
        fund = suchen()
        if not fund:
            return False
        if still:
            einspielen(laden(*fund[1:]))
        else:
            _mit_fenster(*fund)
        return True
    except UpdateFehler as f:
        print(f, file=sys.stderr or open(os.devnull, "w"))
        return False


def _mit_fenster(nummer: int, adresse: str, summe: str) -> None:
    import threading
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Jobradar")
    root.resizable(False, False)
    root.protocol("WM_DELETE_WINDOW", lambda: None)
    zeile = tk.Label(root, text=f"Neue Version {nummer} wird geladen …", font=("Segoe UI", 11))
    zeile.pack(padx=36, pady=(24, 10))
    balken = ttk.Progressbar(root, length=320, maximum=1)
    balken.pack(padx=36, pady=(0, 26))
    stand = {"anteil": 0.0}

    def arbeit():
        try:
            neu = laden(adresse, summe, lambda a: stand.update(anteil=a))
            stand["geladen"] = True
            einspielen(neu)
        except Exception as f:
            stand["fehler"] = f
        stand["fertig"] = True

    def zeigen():
        balken["value"] = stand["anteil"]
        if stand.get("geladen"):
            zeile["text"] = "Wird eingerichtet …"
        if stand.get("fertig"):
            root.destroy()
        else:
            root.after(100, zeigen)

    threading.Thread(target=arbeit, daemon=True).start()
    zeigen()
    root.mainloop()
    if "fehler" in stand:
        raise UpdateFehler(str(stand["fehler"]))
