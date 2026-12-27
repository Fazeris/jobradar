import json
from datetime import datetime, timedelta

import pytest

from jobradar import quellen, scan
from jobradar.bewertung import KiFehler, Urteil, ausgeschlossen, stichwortnote
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle, ohne_html
from jobradar.profil import vorschlag
from jobradar.speicher import Speicher


@pytest.fixture
def e():
    return Einstellungen(suchbegriffe=["Webdesigner"], kenntnisse=["WordPress", "Figma"])


@pytest.fixture
def sp(tmp_path):
    return Speicher(tmp_path / "t.db")


def stelle(id_="1", titel="Webdesigner (m/w/d)", firma="Muster GmbH", quelle="A", **k):
    return Stelle(quelle, id_, titel, firma, k.pop("ort", "Kronach"), **k)


class Quelle:
    def __init__(self, stellen=(), name="A", fehler=None):
        self.stellen, self.name, self.fehler, self.tage = stellen, name, fehler, []

    def suchen(self, e, tage):
        self.tage.append(tage)
        if self.fehler:
            raise self.fehler
        return list(self.stellen)


def test_doppelte_ueber_quellen(e, sp):
    a = Quelle([stelle()])
    b = Quelle([stelle("x", "Webdesigner", "Muster", quelle="B", ort="Kronach, Bayern")], "B")
    erg = scan.scannen(e, sp, quellen=[a, b])
    assert erg.neu == 1 and len(erg.melden) == 1


def test_ohne_firma_nicht_zusammengefasst():
    assert stelle("1", firma="").schluessel != stelle("2", firma="").schluessel


def test_nur_einmal_melden(e, sp):
    assert len(scan.scannen(e, sp, quellen=[Quelle([stelle()])]).melden) == 1
    erg = scan.scannen(e, sp, quellen=[Quelle([stelle()])])
    assert erg.neu == 0 and erg.melden == []


def test_fehler_einer_quelle_stoppt_andere_nicht(e, sp):
    erg = scan.scannen(e, sp, quellen=[
        Quelle(name="Kaputt", fehler=quellen.QuellenFehler("Antwort 500")), Quelle([stelle()])])
    assert erg.neu == 1 and erg.fehler == ["Kaputt: Antwort 500"]
    assert sp.merker("erfolg:Kaputt") == ""


def test_alles_aus_wird_bald_wiederholt(e, sp):
    scan.scannen(e, sp, quellen=[Quelle(fehler=quellen.QuellenFehler("weg"))])
    assert not scan.faellig(sp, e, datetime.now())
    assert scan.faellig(sp, e, datetime.now() + timedelta(minutes=31))
    assert sp.merker("letzter_scan") == ""


def test_zwoelf_stunden(e, sp):
    assert scan.faellig(sp, e, datetime.now())
    scan.scannen(e, sp, quellen=[Quelle()])
    assert not scan.faellig(sp, e, datetime.now() + timedelta(hours=11))
    assert scan.faellig(sp, e, datetime.now() + timedelta(hours=12, minutes=1))


def test_zeitraum_deckt_pause_und_neue_suche_ab(e, sp):
    q = Quelle(name="Adzuna")
    scan.scannen(e, sp, quellen=[q])
    scan.scannen(e, sp, quellen=[q])
    sp.merken("erfolg:Adzuna", (datetime.now() - timedelta(days=9)).isoformat())
    scan.scannen(e, sp, quellen=[q])
    e.suchbegriffe.append("Mediengestalter")
    scan.scannen(e, sp, quellen=[q])
    assert q.tage == [14, 2, 11, 14]


def test_ausschluss_nur_ganze_woerter(e):
    e.ausschluss = ["Praktikum", "AG"]
    assert ausgeschlossen(stelle(titel="Praktikum Webdesign"), e)
    assert not ausgeschlossen(stelle(firma="Agentur Nord"), e)


def test_stichwortnote(e):
    hoch, grund = stichwortnote(stelle(beschreibung="Figma und WordPress"), e)
    tief, _ = stichwortnote(stelle(titel="Koch"), e)
    assert hoch == 74 and tief == 30 and "Figma" in grund


class KiAttrappe:
    def __init__(self, note=20, fehler=False):
        self.note, self.fehler, self.anzahl = note, fehler, 0

    def bewerten(self, zeile, e):
        self.anzahl += 1
        if self.fehler:
            raise KiFehler("Limit")
        return Urteil(note=self.note, grund="passt nicht")


def test_ki_note_geht_vor(e, sp):
    e.ki_aktiv = True
    erg = scan.scannen(e, sp, quellen=[Quelle([stelle()])], ki=KiAttrappe())
    assert erg.melden == [] and sp.liste()[0]["note"] == 20


def test_ki_ausfall_wird_nachgeholt(e, sp):
    e.ki_aktiv = True
    erg = scan.scannen(e, sp, quellen=[Quelle([stelle()])], ki=KiAttrappe(fehler=True))
    assert len(erg.melden) == 1 and "abgebrochen" in erg.fehler[0]
    scan.scannen(e, sp, quellen=[Quelle()], ki=KiAttrappe(90))
    assert sp.liste()[0]["note"] == 90


def test_arbeitsagentur(e, monkeypatch):
    aufrufe = []

    def treffer(nr, **k):
        return {"referenznummer": nr, "stellenangebotsTitel": "Webdesigner", "firma": "X",
                "stellenlokationen": [{"adresse": {"ort": "Kronach"}}], **k}

    def antwort(url, params=None, kopf=None):
        aufrufe.append(params)
        liste = [treffer("nah")] if "wo" in params else [
            treffer("buero"), treffer("hybrid", homeofficemoeglich=True),
            treffer("remote", homeofficemoeglich=True, homeofficeprozent=100)]
        return {"ergebnisliste": liste, "maxErgebnisse": len(liste)}
    monkeypatch.setattr(quellen, "_json", antwort)
    funde = {s.quelle_id: s for s in quellen.Arbeitsagentur().suchen(e, 5)}
    assert set(funde) == {"nah", "hybrid", "remote"}
    assert funde["nah"].ort == "Kronach" and not funde["nah"].fern
    assert funde["hybrid"].fern and not funde["remote"].fern and funde["remote"].remote
    assert aufrufe[0]["zeitarbeit"] == "false" and aufrufe[0]["veroeffentlichtseit"] == 7
    e.zeitarbeit = True
    quellen.Arbeitsagentur().suchen(e, 40)
    assert "zeitarbeit" not in aufrufe[-1] and "veroeffentlichtseit" not in aufrufe[-1]


def test_gehalt():
    s = quellen.Arbeitsagentur()._stelle({"referenznummer": "1", "verguetungsangabe": "STUNDENLOHN",
                                          "gehaltsspanneVon": 16.0, "gehaltsspanneBis": 20.54}, False)
    assert s.gehalt == "16 bis 20,54 € (je Stunde)"


def test_arbeitsagentur_neues_format_faellt_auf(e, sp, monkeypatch):
    monkeypatch.setattr(quellen, "_json", lambda *a, **k: {"maxErgebnisse": 5, "anders": []})
    erg = scan.scannen(e, sp, quellen=[quellen.Arbeitsagentur()])
    assert "Format geändert" in erg.fehler[0]


def test_arbeitnow_filter(e):
    passt = quellen.Arbeitnow._passt
    assert passt(stelle(ort="Berlin", remote=True), e)
    assert not passt(stelle(ort="Berlin"), e)
    assert not passt(stelle(titel="Koch"), e)


def test_schluessel_nicht_in_fehlertext(monkeypatch):
    import requests

    def kaputt(*a, **k):
        raise requests.ConnectionError("https://api.adzuna.com/?app_key=GEHEIM")
    monkeypatch.setattr(requests, "get", kaputt)
    with pytest.raises(quellen.QuellenFehler) as f:
        quellen._json("https://x")
    assert "GEHEIM" not in str(f.value)


def test_einstellungen_rundlauf(tmp_path, e):
    e.speichern(tmp_path)
    assert Einstellungen.laden(tmp_path) == e


def test_vorschlag_und_html():
    begriffe, kenntnisse = vorschlag("Webdesigner bei X\nKenntnisse: WordPress, HTML")
    assert "Webdesigner" in begriffe and {"WordPress", "HTML"} <= set(kenntnisse)
    assert ohne_html("<p>A &amp; B</p><script>x</script><li>C</li>") == "A & B\nC"


SITEMAP = """<url><loc>https://oberfrankenjobs.de/job/webdesigner-mwd-1</loc><lastmod>2026-12-01</lastmod></url>
<url><loc>https://oberfrankenjobs.de/job/webdesigner-hof-2</loc></url>
<url><loc>https://oberfrankenjobs.de/job/koch-3</loc></url>
<url><loc>https://fremd.example/job/webdesigner-4</loc></url>"""


def anzeige(ort, breite, laenge):
    return ("<script type='application/ld+json'>" + json.dumps({
        "@type": "JobPosting", "title": "Webdesigner (m/w/d)", "description": "A&amp;nbsp;B",
        "hiringOrganization": {"name": ort + " GmbH"}, "employmentType": "FULL_TIME",
        "jobLocation": {"address": {"addressLocality": ort},
                        "geo": {"latitude": breite, "longitude": laenge}}}) + "</script>")


@pytest.fixture
def portal(monkeypatch, sp):
    abrufe = []
    seiten = {"sitemap.xml?page=1": SITEMAP, "sitemap.xml?page=2": "",
              "mwd-1": anzeige("Kronach", "50.24", "11.33"), "hof-2": anzeige("Köln", "50.94", "6.96")}

    def holen(url, params=None, kopf=None):
        abrufe.append(url)
        inhalt = next(v for k, v in seiten.items() if url.endswith(k))
        if isinstance(inhalt, Exception):
            raise inhalt
        return type("Antwort", (), {"text": inhalt})
    monkeypatch.setattr(quellen, "_holen", holen)
    monkeypatch.setattr(quellen.time, "sleep", lambda s: None)
    sp.merken("lage:Kronach", "50.2421,11.3322")
    return abrufe, seiten


def test_oberfrankenjobs_umkreis_und_kein_zweiter_abruf(e, sp, portal):
    abrufe, _ = portal
    erg = scan.scannen(e, sp, quellen=[quellen.Oberfrankenjobs()])
    assert erg.fehler == [] and [z["firma"] for z in sp.liste()] == ["Kronach GmbH"]
    assert not any("koch" in u or "fremd" in u for u in abrufe)
    vorher = len(abrufe)
    scan.scannen(e, sp, quellen=[quellen.Oberfrankenjobs()])
    assert len(abrufe) == vorher + 2  # nur die beiden Sitemaps


def test_ladefehler_wird_spaeter_wiederholt(e, sp, portal):
    _, seiten = portal
    gut, seiten["mwd-1"] = seiten["mwd-1"], quellen.QuellenFehler("Antwort 503", 503)
    erg = scan.scannen(e, sp, quellen=[quellen.Oberfrankenjobs()])
    assert erg.neu == 0 and "503" in erg.fehler[0]
    seiten["mwd-1"] = gut
    assert scan.scannen(e, sp, quellen=[quellen.Oberfrankenjobs()]).neu == 1


def test_obergrenze_setzt_beim_naechsten_lauf_fort(e, sp, portal):
    e.ort = ""
    q = quellen.Oberfrankenjobs()
    q.hoechstens = 1
    assert scan.scannen(e, sp, quellen=[q]).neu == 1
    assert sp.merker("erfolg:oberfrankenJOBS") == ""
    assert scan.scannen(e, sp, quellen=[q]).neu == 1


def test_arbeitszeit_filter(e, sp, portal):
    e.arbeitszeit = ["tz"]
    assert scan.scannen(e, sp, quellen=[quellen.Oberfrankenjobs()]).neu == 0


def test_umlaute_in_adressen(e):
    e.suchbegriffe = ["Kaufmännischer Angestellter"]
    q = quellen.Oberfrankenjobs()
    for name in ("kaufmaennischer-angestellter-mwd", "kaufmannischer-angestellter"):
        assert q._begriff_in_adresse(q.start + name, e)


def test_entfernung():
    assert 45 < quellen.entfernung((50.2421, 11.3322), (49.8917, 10.8917)) < 55  # Kronach, Bamberg


def test_remote_quellen_nur_mit_remote(e, monkeypatch):
    monkeypatch.setattr(scan, "schluessel_lesen", lambda n: "")
    assert len(scan.alle_quellen(e)) == 6
    e.remote = False
    assert [q.name for q in scan.alle_quellen(e)] == ["Arbeitsagentur", "oberfrankenJOBS", "Arbeitnow"]


def test_remotely_hybrid_wird_abgewertet(e):
    hybrid, voll = stelle(ort="Calw"), stelle(ort="", remote=True)
    for s in (hybrid, voll):
        assert quellen.Remotely().passt(s, e, None)
    assert stichwortnote(hybrid, e)[0] == 25 and stichwortnote(voll, e)[0] == 60


def test_gestaltungscode_faellt_aus_der_anzeige():
    roh = ('@import url("https://x.test/a.css");\n#job .a {\nalign-content: center;\n}\n@media (max-width: 9px) {\n.b { color: red; }\n}\n'
           "Sachbearbeitung\nIhr Profil: {m/w/d}, Erfahrung")
    assert ohne_html(roh) == "Sachbearbeitung\nIhr Profil: {m/w/d}, Erfahrung"
