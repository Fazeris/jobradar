import json
from datetime import date

import pytest

from jobradar import pruefen
from jobradar.modell import Stelle
from jobradar.speicher import Speicher
from jobradar.versand import adresse_finden


def stelle(**k):
    return {"id": 1, "quelle": "remotely.de", "quelle_id": "1", "titel": "Berater (m/w/d)", "firma": "Muster Bau GmbH", "ort": "Hof, Saale",
            "url": "https://portal.test/job/1", "beschreibung": "Text", **k}


def posting(**k):
    return f'<script type="application/ld+json">{json.dumps({"@type": "JobPosting", "title": "Berater", **k})}</script>'


@pytest.fixture
def netz(monkeypatch):
    seiten = {}
    monkeypatch.setattr(pruefen, "_seite", lambda url, sekunden=10: (*seiten.get(url.rstrip("/"), (404, "")), url))
    return seiten


@pytest.mark.parametrize("antwort, da", [
    ((404, ""), False), ((410, ""), False), ((403, ""), None), ((500, ""), None), ((0, ""), None),
    ((200, posting(validThrough="2020-01-01")), False), ((200, posting(validThrough="2999-01-01")), True), ((200, posting()), True),
    ((200, "<h1>Berater</h1><p>Diese Stelle ist leider bereits besetzt.</p>"), False), ((200, "<p>Bitte JavaScript einschalten</p>"), None),
    ((200, "<h1>Berater</h1><p>Ältere Stellen sind nicht mehr verfügbar</p>"), True)])
def test_online(netz, antwort, da):
    netz["https://portal.test/job/1"] = antwort
    assert pruefen.online(stelle()) is da


def test_portale_mit_verbot_und_interne_adressen_werden_nicht_abgerufen(monkeypatch):
    monkeypatch.setattr(pruefen.requests, "get", lambda *a, **k: pytest.fail("abgerufen"))
    for url in ("https://de.linkedin.com/jobs/1", "https://www.indeed.com/x", "http://192.168.0.1/", "http://localhost/", "file:///etc/x", ""):
        assert pruefen._seite(url)[0] == 0


def test_agentur(monkeypatch, netz):
    class A:
        status_code, text = 404, '{"code":"STELLENANGEBOT_NICHT_GEFUNDEN"}'
    monkeypatch.setattr(pruefen.requests, "get", lambda *a, **k: A)
    s = stelle(quelle="Arbeitsagentur", url="https://www.arbeitsagentur.de/x")
    assert pruefen.online(s) is False
    A.text = "Wartung"
    assert pruefen.online(s) is None
    A.status_code = 200
    assert pruefen.online(s) is True and pruefen.online({**s, "url": "https://firma.test/weg"}) is False


@pytest.mark.parametrize("wirt, firma, ja", [
    ("jobs.muster-bau.de", "Muster Bau GmbH", True), ("musterbau.com", "Muster Bau GmbH & Co. KG", True), ("muster.de", "Muster Bau GmbH", True),
    ("bau.de", "Muster Bau GmbH", False), ("andere.de", "Muster Bau GmbH", False), ("service.de", "Alpha Service GmbH", False),
    ("salus-bkk.de", "Salus BKK", True), ("x.de", "", False),
    ("leer.de", "Landkreis Leer", False), ("landkreis-leer.de", "Landkreis Leer", True), ("boxing.de", "Boxing Club", True)])
def test_domain_passt_zur_firma(wirt, firma, ja):
    assert pruefen.gehoert(wirt, firma) is ja


def test_ort_im_namen_reicht_nicht():
    assert not pruefen.gehoert("kronach.de", "Caritas Kronach", "Kronach") and pruefen.gehoert("caritas-kronach.de", "Caritas Kronach", "Kronach")


def test_mail_aus_text_auch_verschleiert():
    assert adresse_finden("An bewerbung (at) muster-bau (punkt) de senden") == "bewerbung@muster-bau.de"
    assert pruefen.mail_suchen(stelle(beschreibung="an jobs@muster-bau.de")) == ("jobs@muster-bau.de", "Anzeige")


def test_portalseite_nur_passende_domain(netz):
    netz["https://portal.test/job/1"] = 200, "bewerbung@andere.de support@portal.test a.meier@muster-bau.de"
    assert pruefen.mail_suchen(stelle()) == ("a.meier@muster-bau.de", "portal.test")


def test_mail_von_der_firmenseite(netz):
    netz["https://muster-bau.de"] = 200, ('<a href="/impressum">Impressum</a><a href="/karriere/">Jobs</a>'
                                         '<a href="https://agentur.test/kontakt">Kontakt</a>')
    netz["https://muster-bau.de/impressum"] = 200, "Muster Bau GmbH, Hof. info@muster-bau.de, Gestaltung: web@agentur.test"
    netz["https://muster-bau.de/karriere"] = 200, "datenschutz@muster-bau.de personal@muster-bau.de"
    assert pruefen.mail_suchen(stelle()) == ("personal@muster-bau.de", "muster-bau.de/karriere")
    del netz["https://muster-bau.de/karriere"]
    assert pruefen.mail_suchen(stelle()) == ("info@muster-bau.de", "muster-bau.de/impressum")


def test_gleicher_name_andere_firma_zaehlt_nicht(netz):
    netz["https://muster-bau.de"] = 200, "Muster Bau Schmidt e.K., Kiel. info@muster-bau.de"
    assert pruefen.mail_suchen(stelle()) == ("", "")


def test_durchgang_und_wieder_ausgeschrieben(tmp_path, monkeypatch):
    sp = Speicher(tmp_path / "a.db")
    for n, firma in enumerate(("Alpha", "Beta", "Gamma")):
        sp.anlegen(Stelle("X", str(n), "Berater", firma, "Hof", "https://x.test", "Text", date.today().isoformat()), 80, "")
    sp.status_setzen(2, "interessant")
    monkeypatch.setattr(pruefen, "online", lambda s: {1: False, 2: False, 3: None}[s["id"]])
    monkeypatch.setattr(pruefen, "mail_suchen", lambda s: ("a@b.de", "b.de"))
    monkeypatch.setattr(pruefen.time, "sleep", lambda s: None)
    assert [s["id"] for s in pruefen.durchgang(sp, 50)] == [2]
    assert [s["id"] for s in sp.liste()] == [2, 3] or [s["id"] for s in sp.liste()] == [3, 2]
    assert {s["id"] for s in sp.liste("weg")} == {1, 2} and sp.zahlen()["neu"] == 1
    assert sp.eine(3)["mail"] == "a@b.de" and not sp.eine(1)["mail_quelle"]
    neu = Stelle("X", "99", "Berater", "Alpha", "Hof", "https://x.test/neu", "Neu", date.today().isoformat())
    assert not sp.bekannt(neu) and sp.anlegen(neu, 80, "") and sp.bekannt(neu)
    assert sp.eine(1)["url"].endswith("neu") and not sp.eine(1)["weg"] and not sp.anlegen(neu, 80, "")
