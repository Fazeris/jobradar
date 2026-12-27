import os
import socket
import sys
import tempfile
import threading
import traceback
from datetime import datetime
from pathlib import Path

PORT = 47653  # nur auf dem eigenen Rechner, verhindert einen zweiten Start


def selbsttest() -> int:
    """Prüft in der fertigen .exe, ob alle Bausteine enthalten sind. Ohne Netzzugriff."""
    ordner = tempfile.mkdtemp()
    os.environ["JOBRADAR_DATEN"] = ordner
    try:
        import keyring
        import pypdf  # noqa: F401

        from .app import App
        from .bewertung import Ki
        if sys.platform == "win32":
            assert "Windows" in type(keyring.get_keyring()).__module__, keyring.get_keyring()
        Ki("test", "test")
        app = App(hintergrund=True, mit_symbol=sys.platform == "win32")
        if sys.platform == "win32":
            assert app.symbol, "kein Taskleistensymbol"
        for name in app.seiten:
            app.seite(name)
            app.root.update()
        from . import blatt, mappe
        ab = blatt.Absender("Test", "Weg 1", "96317 Kronach", "", "")
        fassung = mappe.Fassung(betreff="Test", anrede="Hallo,", absaetze=["Größe"])
        assert blatt.anschreiben(fassung, ["Firma"], ab, "Test", None, datetime.now(), [])[1]
        app.beenden()
        return 0
    except Exception:
        with open("selbsttest-fehler.txt", "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        return 1


def main():
    if "--selbsttest" in sys.argv:
        sys.stdout = sys.stdout or open(os.devnull, "w")
        code = selbsttest()
        os._exit(code)
    from . import aktualisieren, einrichten
    if "--einrichten" in sys.argv:  # ohne Rückfrage, für den automatischen Test
        try:
            einrichten.einrichten()
        except Exception:
            with open("einrichten-fehler.txt", "w", encoding="utf-8") as f:
                traceback.print_exc(file=f)
            os._exit(1)
        return
    if einrichten.noetig() and einrichten.anbieten():
        return
    waechter = socket.socket()
    try:
        waechter.bind(("127.0.0.1", PORT))
    except OSError:
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=2).close()
        except OSError:
            pass
        return
    waechter.listen()

    still = "--hintergrund" in sys.argv

    def neustart():
        waechter.close()
        einrichten.starten(einrichten.ziel(), "--aktualisiert", *(["--hintergrund"] if still else []))
        os._exit(0)

    if "--einspielen" in sys.argv:  # für den automatischen Test, mit einer Datei statt des Downloads
        aktualisieren.einspielen(Path(sys.argv[-1]))
        neustart()
    if aktualisieren.moeglich():
        aktualisieren.aufraeumen()
        if "--aktualisiert" not in sys.argv and aktualisieren.beim_start(still):
            neustart()

    from .app import App
    app = App(hintergrund=still)

    def warten():
        while True:
            try:
                waechter.accept()[0].close()
            except OSError:  # Neustart nach Update
                return
            app.post.put(app.zeigen)

    def update_im_hintergrund():
        # Läuft der PC tagelang durch, gibt es keinen Start. Dann nur aktualisieren, wenn gerade nichts offen ist.
        def pruefen():
            if aktualisieren.beim_start(True):
                app.post.put(uebernehmen)

        def uebernehmen():
            nonlocal still
            if app.ruht():
                still = True
                if app.symbol:
                    app.symbol.stop()
                neustart()
            app.root.after(60_000, uebernehmen)

        if app.ruht():
            threading.Thread(target=pruefen, daemon=True).start()
        app.root.after(6 * 3_600_000, update_im_hintergrund)

    threading.Thread(target=warten, daemon=True).start()
    if aktualisieren.moeglich():
        app.root.after(6 * 3_600_000, update_im_hintergrund)
    app.root.mainloop()
    os._exit(0)  # sonst wartet Python auf laufende Abrufe der Suche


if __name__ == "__main__":
    main()
