import time
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from jobradar import versand
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle
from jobradar.ui import dialoge, kern
from jobradar.ui.menue import stellenmenue
from test_mappe import CV


@pytest.fixture
def fenster(tmp_path, monkeypatch):
    from jobradar.ui.fenster import Fenster, programm
    monkeypatch.setenv("JOBRADAR_DATEN", str(tmp_path))
    monkeypatch.setattr(kern, "mappenordner", lambda: tmp_path / "mappen")
    monkeypatch.setattr(kern.scan, "faellig", lambda *a: False)
    geheim = {}
    for modul in (kern, dialoge):
        monkeypatch.setattr(modul, "schluessel_lesen", lambda n: geheim.get(n, ""))
    Einstellungen(profiltext=CV, name="Erika Größe", plz_ort="96317 Kronach", mail="e@b.de",
                  suchbegriffe=["Berater"]).speichern(tmp_path)
    programm()
    f = Fenster(hintergrund=True)
    f.geheim = geheim
    for n in range(6):
        f.kern.speicher.anlegen(Stelle("A", str(n), f"Berater {n} & Co", f"Firma {n}", "Kronach", "https://a.de",
                                       "Bewerbung an jobs@firma.de, CRM " * 5, date.today().isoformat()), 60 + n, "Grund")
    f.kern.geaendert.emit()
    f.show()
    yield f
    f.uhr.stop()
    f.beendet = True
    f.close()
    f.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def bis(bedingung, sekunden=15):
    ende = time.time() + sekunden
    while not bedingung():
        assert time.time() < ende, "dauert zu lange"
        QApplication.processEvents()
        time.sleep(0.01)


def test_liste_status_und_rueckgaengig(fenster):
    s = fenster.seiten["stellen"]
    fenster.gehe("stellen")
    assert s.modell.rowCount() == 6 and s.liste.ids() == [6]
    fenster.status([6, 5], "ausgeblendet")
    assert s.modell.rowCount() == 4 and s.liste.ids() == [4]
    fenster.stelle_zeigen(6)  # löst die Filter
    assert s.liste.ids() == [6] and s.detail.s["id"] == 6
    fenster.stellen_suchen("Firma 2")
    bis(lambda: [z["firma"] for z in s.modell.zeilen] == ["Firma 2"])


def test_menue_fuer_eine_und_mehrere(fenster):
    def titel(m):
        return [a.text() for a in m.actions()]
    assert "Per Mail bewerben" in titel(stellenmenue(fenster, [1]))
    fenster.kern.speicher.status_setzen(1, "beworben")
    assert "Nachfassen" in titel(stellenmenue(fenster, [1]))
    assert titel(stellenmenue(fenster, [1, 2])) == ["2 Mappen bauen", "Ausblenden"]


def test_notiz_bleibt_bei_ihrer_stelle(fenster):
    fenster.stelle_zeigen(1)
    fenster.seiten["stellen"].detail.f_notiz.setPlainText("Anruf")
    fenster.stelle_zeigen(2)
    assert fenster.kern.speicher.eine(1)["notiz"] == "Anruf" and fenster.kern.speicher.eine(2)["notiz"] == ""


def test_mappe_bauen_aendern_senden(fenster, monkeypatch):
    fenster.mappe_bauen([1])
    bis(lambda: not fenster.kern.baut)
    assert fenster.kern.speicher.eine(1)["mappe"], list(fenster.kern.protokoll)
    fenster.mappe_zeigen(1)
    m = fenster.seiten["mappen"]
    assert m.id == 1 and m.pdf.dokument.pageCount() >= 3 and m.wahl.count() == 1
    m.feld.setPlainText("Neuer Betreff\n\nHallo,\n\nmein eigener Satz.")
    m._uebernehmen()
    bis(m.uebernehmen.isEnabled)
    assert "mein eigener Satz." in m.pdf.dokument.getAllText(1).text() and m.erg["fassungen"][m.nr]["geaendert"]

    d = dialoge.Versand(fenster, fenster.kern.speicher.eine(1))
    assert not d.senden.isEnabled() and d.an.text() == "jobs@firma.de" and d.anhang().exists()
    d.deleteLater()

    fenster.geheim["gmail"], fenster.kern.e.mail_adresse, raus = "abcd", "e@gmail.com", []
    monkeypatch.setattr(versand, "senden", lambda a, p, n: raus.append(n))
    d = dialoge.Versand(fenster, fenster.kern.speicher.eine(1))
    assert not raus
    d._senden()
    bis(lambda: raus and fenster.kern.speicher.eine(1)["status"] == "beworben")
    s = fenster.kern.speicher.eine(1)
    assert s["beworben_am"] == date.today().isoformat() and s["kontakt"] == "jobs@firma.de"
    assert raus[0]["To"] == "jobs@firma.de" and list(raus[0].iter_attachments())


def test_versandfehler_aendert_nichts(fenster, monkeypatch):
    fenster.geheim["gmail"], fenster.kern.e.mail_adresse = "abcd", "e@gmail.com"

    def kaputt(*_):
        raise versand.VersandFehler("geht nicht")
    monkeypatch.setattr(versand, "senden", kaputt)
    d = dialoge.Versand(fenster, fenster.kern.speicher.eine(2))
    d._senden()
    bis(lambda: d.hinweis.text() == "geht nicht")
    assert fenster.kern.speicher.eine(2)["status"] == "neu" and d.senden.isEnabled()


def test_nachfassen_erscheint(fenster):
    fenster.kern.status([3], "beworben")
    assert fenster.kern.nachfassen() == []
    with fenster.kern.speicher._db() as db:
        db.execute("UPDATE stellen SET beworben_am=? WHERE id=3", ((date.today() - timedelta(days=14)).isoformat(),))
    assert [s["id"] for s in fenster.kern.nachfassen()] == [3]
    fenster.kern.speicher.feld_setzen(3, "nachgefasst", date.today().isoformat())
    assert fenster.kern.nachfassen() == []


def test_einstellungen_speichern_sofort(fenster, tmp_path):
    e = fenster.seiten["einstellungen"]
    fenster.kern.e.wunschfirmen = []
    fenster.firma_merken("Firma 3", True)
    bis(lambda: not fenster.kern.benotet)
    assert Einstellungen.laden(tmp_path).wunschfirmen == ["Firma 3"]
    assert "Wunschfirma" in fenster.kern.speicher.eine(4)["grund"]
    fenster.firma_merken("Firma 2", False)
    assert fenster.kern.speicher.eine(3)["status"] == "ausgeblendet"
    e.auffrischen()
    assert not fenster.kern._sichern.isActive()  # Laden der Felder gilt nicht als Änderung


def test_eigene_stelle(fenster):
    neu = fenster.kern.stelle_anlegen("Texter", "Müller & Söhne", "Coburg", "", "Text")
    assert fenster.kern.speicher.eine(neu)["status"] == "interessant"
    assert fenster.kern.stelle_anlegen("Texter", "Müller & Söhne", "Coburg", "", "Text") == 0


def test_tafel_zieht_status(fenster):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QDropEvent
    fenster.kern.status([1], "interessant")
    fenster.gehe("bewerbungen")
    spalten = fenster.seiten["bewerbungen"].spalten
    modell = spalten["interessant"][2]
    daten = modell.mimeData([modell.index(0)])
    spalten["beworben"][1].dropEvent(QDropEvent(QPointF(5, 5), Qt.MoveAction, daten, Qt.LeftButton, Qt.NoModifier))
    bis(lambda: fenster.kern.speicher.eine(1)["status"] == "beworben")
    assert modell.rowCount() == 0 and spalten["beworben"][2].rowCount() == 1


def test_schliessen_legt_in_die_leiste(fenster, monkeypatch):
    from PySide6.QtWidgets import QSystemTrayIcon
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    assert not fenster.ruht()
    fenster.close()
    assert not fenster.isVisible() and fenster.ruht()
