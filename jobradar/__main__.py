import os
import socket
import sys
import tempfile
import threading
import traceback
from datetime import datetime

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
        app = App(mit_symbol=sys.platform == "win32")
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
    from . import einrichten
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

    from .app import App
    app = App(hintergrund="--hintergrund" in sys.argv)

    def warten():
        while True:
            waechter.accept()[0].close()
            app.post.put(app.zeigen)

    threading.Thread(target=warten, daemon=True).start()
    app.root.mainloop()
    os._exit(0)  # sonst wartet Python auf laufende Abrufe der Suche


if __name__ == "__main__":
    main()
