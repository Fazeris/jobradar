"""Eintrag im Autostart des angemeldeten Windows-Benutzers."""
import sys

PFAD = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Jobradar"


def moeglich() -> bool:
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def aktiv() -> bool:
    if not moeglich():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PFAD) as k:
            return winreg.QueryValueEx(k, NAME)[0] == _befehl()
    except FileNotFoundError:
        return False


def setzen(an: bool) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PFAD, 0, winreg.KEY_SET_VALUE) as k:
        if an:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, _befehl())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass


def _befehl() -> str:
    return f'"{sys.executable}" --hintergrund'
