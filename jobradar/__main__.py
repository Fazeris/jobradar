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

        from .ki import Gemini
        from .ui.fenster import Fenster, programm
        from .ui.stil import logo
        if sys.platform == "win32":
            assert "Windows" in type(keyring.get_keyring()).__module__, keyring.get_keyring()
        Gemini("test")
        app = programm()
        assert not logo().isNull(), "Logo fehlt"
        fenster = Fenster(hintergrund=True)
        for name in fenster.seiten:
            fenster.gehe(name)
            fenster.seiten[name].auffrischen()
            app.processEvents()
        from . import blatt, mappe, rechtschreibung
        ab = blatt.Absender("Test", "Weg 1", "96317 Kronach", "", "")
        fassung = mappe.Fassung(betreff="Test", anrede="Hallo,", absaetze=["Größe"])
        brief, passt = blatt.anschreiben(fassung, ["Firma"], ab, None, datetime.now(), [])
        assert passt
        assert [f.wort for f in rechtschreibung.pruefen("Ein Feler im Text")] == ["Feler"], "Wörterbuch"
        datei = os.path.join(ordner, "test.pdf")
        with open(datei, "wb") as f:
            f.write(brief)
        ansicht = fenster.seiten["mappen"].pdf
        assert ansicht.laden(datei) and ansicht.dokument.pageCount() == 1, "PDF-Ansicht"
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

    from PySide6.QtCore import QObject, QTimer, Signal

    from .ui.fenster import Fenster, programm
    app = programm()
    fenster = Fenster(hintergrund=still)

    class Post(QObject):
        zeigen, update = Signal(), Signal()

    post = Post()
    post.zeigen.connect(fenster.zeigen)

    def warten():
        while True:
            try:
                waechter.accept()[0].close()
            except OSError:  # Neustart nach Update
                return
            post.zeigen.emit()

    # Läuft der PC tagelang durch, gibt es keinen Start. Dann nur aktualisieren, wenn gerade nichts offen ist.
    def uebernehmen():
        nonlocal still
        if fenster.ruht():
            still = True
            fenster.symbol.hide()
            neustart()
        QTimer.singleShot(60_000, uebernehmen)

    def update_pruefen():
        if fenster.ruht():
            threading.Thread(target=lambda: aktualisieren.beim_start(True) and post.update.emit(), daemon=True).start()

    post.update.connect(uebernehmen)
    uhr = QTimer(interval=6 * 3_600_000)
    uhr.timeout.connect(update_pruefen)
    if aktualisieren.moeglich():
        uhr.start()
    threading.Thread(target=warten, daemon=True).start()
    app.exec()
    os._exit(0)  # sonst wartet Python auf laufende Abrufe der Suche


if __name__ == "__main__":
    main()
