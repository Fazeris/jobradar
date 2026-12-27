import time
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from jobradar import versand
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle
from jobradar.ui import bauen, dialoge, kern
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
    assert titel(stellenmenue(fenster, [1, 2])) == ["2 Mappen bauen", "Verwerfen"]


def test_notiz_bleibt_bei_ihrer_stelle(fenster):
    fenster.stelle_zeigen(1)
    fenster.seiten["stellen"].detail.f_notiz.setPlainText("Anruf")
    fenster.stelle_zeigen(2)
    assert fenster.kern.speicher.eine(1)["notiz"] == "Anruf" and fenster.kern.speicher.eine(2)["notiz"] == ""


def test_mappe_bauen_aendern_senden(fenster, monkeypatch):
    monkeypatch.setattr(bauen.Bauen, "exec", lambda d: d.design.setCurrentIndex(1) or True)
    fenster.mappe_bauen([1])
    bis(lambda: not fenster.kern.baut)
    assert fenster.kern.speicher.eine(1)["mappe"], list(fenster.kern.protokoll)
    fenster.mappe_zeigen(1)
    m = fenster.seiten["mappen"]
    assert m.id == 1 and m.pdf.dokument.pageCount() >= 3 and m.wahl.count() == 1
    assert m.erg["aussehen"]["design"] == "klassisch" and fenster.kern.e.design == "sachlich"
    m.feld.feld.setPlainText("Neuer Betreff\n\nHallo,\n\nmein eigener Satz.")
    m._brief()
    bis(m.uebernehmen.isEnabled)
    assert "mein eigener Satz." in m.pdf.dokument.getAllText(1).text() and m.erg["fassungen"][m.nr]["geaendert"]
    m.cv.feld.setPlainText(m.cv.inhalt().replace("Alpha GmbH", "Alpha Omega GmbH"))
    m._lebenslauf()
    bis(m.cv_uebernehmen.isEnabled)
    assert "Alpha Omega" in m.pdf.dokument.getAllText(m.erg["seiten"]["lebenslauf"]).text()
    m.teile._haken(0, False)
    m._aussehen()
    bis(m.a_uebernehmen.isEnabled)
    assert "deckblatt" not in m.erg["seiten"]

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


def test_baudialog_aendert_nur_diese_mappe(fenster):
    d = bauen.Bauen(fenster, fenster.kern.speicher.eine(1))
    n = next(n for n, z in enumerate(d.wahl) if z["dabei"])
    d.stationen._haken(n, False)
    d.teile._schieben(0, 1)
    a = d.aenderung()
    assert a["stationen"] == {d.wahl[n]["kennung"]: "nie"} and a["teile"][:2] == ["anschreiben", "deckblatt"]
    assert fenster.kern.e.stationen == {} and fenster.kern.e.teile[0] == "deckblatt"
    d.merken.setChecked(True)
    d.aenderung()
    assert fenster.kern.e.teile[0] == "anschreiben" and fenster.kern.e.stationen == {}
    d.deleteLater()


def test_verwerfen_mit_einem_knopf(fenster):
    d = fenster.seiten["stellen"].detail
    fenster.stelle_zeigen(4)
    d.k_weg.click()
    assert fenster.kern.speicher.eine(4)["status"] == "ausgeblendet"
    fenster.stelle_zeigen(4)
    assert d.k_weg.text() == "Zurückholen"


def test_unterlagen_hinzufuegen_abschalten_entfernen(fenster, tmp_path):
    from jobradar import blatt, unterlagen
    quelle = tmp_path / "Zeugnis_A.pdf"
    quelle.write_bytes(blatt.deckblatt(blatt.Absender("E", "", "", "", ""), "x", "", []))
    e, seite = fenster.kern.e, fenster.seiten["einstellungen"]
    unterlagen.zeugnisse_ergaenzen(fenster.kern.ordner, e, [quelle])
    unterlagen.zeugnisse_ergaenzen(fenster.kern.ordner, e, [quelle])
    fenster.einstellung("unterlagen")
    assert len(e.zeugnisse) == 1 and seite.blaetter["zeugnisse"].count() == 1
    kopie = e.zeugnisse[0]
    seite._zeugnis(0, "schalten")
    assert e.zeugnisse_aus == ["Zeugnis_A.pdf"]
    seite._zeugnis(0, "weg")
    assert e.zeugnisse == [] and quelle.exists() and not __import__("os").path.exists(kopie)
