"""Legt die .exe beim ersten Start an einen festen Ort, mit Verknüpfung und Autostart."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import autostart

VERKNUEPFUNG = ("$w = New-Object -ComObject WScript.Shell; "
                "$l = $w.CreateShortcut((Join-Path $w.SpecialFolders('Desktop') 'Jobradar.lnk')); "
                "$l.TargetPath = $env:JOBRADAR_ZIEL; $l.Save()")


def ziel() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Jobradar" / "Jobradar.exe"


def noetig() -> bool:
    return autostart.moeglich() and Path(sys.executable).resolve() != ziel().resolve()


def einrichten() -> Path:
    exe = ziel()
    exe.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(sys.executable, exe)
    autostart.setzen(True, str(exe))
    # PSModulePath einer neueren PowerShell bringt die in Windows enthaltene durcheinander.
    umgebung = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    lauf = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", VERKNUEPFUNG],
                          env={**umgebung, "JOBRADAR_ZIEL": str(exe)}, timeout=60,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if lauf.returncode:
        raise OSError("Desktop-Symbol: " + lauf.stderr.decode("utf-8", "replace")[:300])
    return exe


def starten(exe: Path) -> None:
    # Ohne diese Variable hielte sich die neue .exe für einen Unterprozess der alten.
    subprocess.Popen([str(exe)], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def anbieten() -> bool:
    """True, wenn die eingerichtete Fassung übernommen hat und dieser Start enden soll."""
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    try:
        if not messagebox.askyesno("Jobradar", "Jobradar auf diesem PC einrichten?\n\nEs kommt ein "
                                   "Symbol auf den Desktop, und Jobradar startet mit Windows."):
            return False
        starten(einrichten())
        return True
    except PermissionError:
        messagebox.showerror("Jobradar", "Jobradar läuft schon. Bitte zuerst neben der Uhr mit "
                             "Rechtsklick beenden, dann diese Datei noch einmal starten.")
        return True
    except (OSError, subprocess.SubprocessError) as f:
        messagebox.showerror("Jobradar", f"Einrichten hat nicht geklappt: {f}\n\n"
                             "Jobradar startet trotzdem.")
        return False
    finally:
        root.destroy()
