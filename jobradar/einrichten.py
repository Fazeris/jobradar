"""Legt die .exe beim ersten Start an einen festen Ort, mit Verknüpfung und Autostart."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import autostart

VERKNUEPFUNG = ("$w = New-Object -ComObject WScript.Shell; "
                "$l = $w.CreateShortcut((Join-Path $w.SpecialFolders('Desktop') 'Jobradar.lnk')); "
                "$l.TargetPath = $env:JOBRADAR_ZIEL; $l.Save()")


def ziel() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Jobradar" / "Jobradar.exe"


def noetig() -> bool:
    return autostart.moeglich() and Path(sys.executable).resolve() != ziel().resolve()


BEENDEN = "Get-Process Jobradar -ErrorAction SilentlyContinue | Where-Object Path -eq $env:JOBRADAR_ZIEL | Stop-Process -Force"


def umgebung() -> dict:
    # Ohne diese Variable hielte sich die neue .exe für einen Unterprozess der alten.
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _powershell(befehl: str):
    # PSModulePath einer neueren PowerShell bringt die in Windows enthaltene durcheinander.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", befehl],
                          env={**env, "JOBRADAR_ZIEL": str(ziel())}, timeout=60,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def _kopieren(exe: Path) -> None:
    """Beendet eine laufende eingerichtete Fassung und ersetzt sie."""
    if exe.exists():
        _powershell(BEENDEN)
    for versuch in range(10):
        try:
            shutil.copyfile(sys.executable, exe)
            return
        except PermissionError:  # Windows gibt die Datei erst kurz nach dem Beenden frei
            if versuch == 9:
                raise
            time.sleep(0.5)


def einrichten() -> Path:
    exe = ziel()
    neu = not exe.exists()
    exe.parent.mkdir(parents=True, exist_ok=True)
    _kopieren(exe)
    if neu:  # sonst gilt, was unter „Suche“ eingestellt ist
        autostart.setzen(True, str(exe))
    lauf = _powershell(VERKNUEPFUNG)
    if lauf.returncode:
        raise OSError("Desktop-Symbol: " + lauf.stderr.decode("utf-8", "replace")[:300])
    return exe


def starten(exe: Path, *argumente) -> None:
    subprocess.Popen([str(exe), *argumente], env=umgebung())


def anbieten() -> bool:
    """True, wenn die eingerichtete Fassung übernommen hat und dieser Start enden soll."""
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    try:
        if not ziel().exists() and not messagebox.askyesno("Jobradar", "Jobradar auf diesem PC einrichten?\n\nEs kommt ein "
                                   "Symbol auf den Desktop, und Jobradar startet mit Windows."):
            return False
        starten(einrichten())
        return True
    except PermissionError:
        messagebox.showerror("Jobradar", "Die alte Version ließ sich nicht ersetzen. Bitte den PC neu "
                             "starten und diese Datei noch einmal öffnen.")
        return True
    except (OSError, subprocess.SubprocessError) as f:
        messagebox.showerror("Jobradar", f"Einrichten hat nicht geklappt: {f}\n\n"
                             "Jobradar startet trotzdem.")
        return False
    finally:
        root.destroy()
