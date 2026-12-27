import json
from datetime import date, datetime

import pytest
from pypdf import PdfReader

from jobradar import ansicht, mappe
from jobradar.bewertung import ausgeschlossen, monatsgehalt, stichwortnote
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle
from jobradar.profil import kontakt
from jobradar.speicher import Speicher

HEUTE = datetime(2026, 12, 27)
STELLE = {"titel": "Kundenberater (m/w/d)", "firma": "Müller & Söhne GmbH", "ort": "Kronach", "quelle": "A",
          "quelle_id": "1", "beschreibung": "Bewerbung an Frau Beispiel, Hauptstraße 5, 96317 Kronach. " * 12}


class FalscheKi:
    def __init__(self, noten=(70, 90, 80), unbelegt=((), (), ()), anrede="Sehr geehrte Frau Beispiel,", text="Satz."):
        self.noten, self.unbelegt, self.anrede, self.text = noten, unbelegt, anrede, text
        self.fragen = []

    def frage(self, system, text, form, gruendlich=False):
        self.fragen.append((system, text))
        if form is mappe.Entwurf:
            return mappe.Entwurf(
                stellentyp="Privatwirtschaft", zeugnisse=[2, 2, 9], fehlende_unterlagen=[], bewerbungsweg="Mail",
                empfaenger=["Müller & Söhne GmbH", "Erfundene Straße 1", "Hauptstraße 5", "96317 Kronach"],
                fassungen=[mappe.Fassung(betreff="Bewerbung", anrede=self.anrede, absaetze=[self.text] * 3)] * 3)
        return mappe.Vergleich(begruendung="Weil.", pruefungen=[
            mappe.Pruefung(passung=n, konkret=n, sprache=n, unbelegt=list(u), staerke="a", schwaeche="b")
            for n, u in zip(self.noten, self.unbelegt)])


@pytest.fixture
def e():
    return Einstellungen(profiltext="Berufserfahrung", name="Erika Größe", strasse="Weg 1", plz_ort="96317 Kronach")


@pytest.fixture
def unterlagen(tmp_path):
    ab = mappe.Absender("Erika Größe", "Weg 1", "96317 Kronach", "", "")
    pfade = []
    for name in ("lebenslauf", "1_Schulzeugnis", "2_Arbeitszeugnis"):
        pfade.append(tmp_path / f"{name}.pdf")
        pfade[-1].write_bytes(mappe.deckblatt_pdf(ab, name, "", []))
    return mappe.Unterlagen(pfade[0], pfade[1:])


def test_mappe_drei_fassungen_beste_vorn(e, unterlagen, tmp_path):
    ki = FalscheKi()
    erg = mappe.bauen(STELLE, e, ki, unterlagen, tmp_path / "aus", heute=HEUTE)
    assert erg["beste"] == 1 and [f["note"] for f in erg["fassungen"]] == [70, 90, 80]
    assert erg["weggelassen"] == ["Schulzeugnis"]
    dateien = sorted(tmp_path.glob("aus/*/*.pdf"))
    assert len(dateien) == 3
    seiten = [s.extract_text() for s in PdfReader(dateien[0]).pages]
    assert len(seiten) == 4  # Deckblatt, Anschreiben, Lebenslauf, ein Zeugnis
    assert "Hauptstraße 5" in seiten[1] and "Erfundene" not in seiten[1] and "Frau Beispiel" in seiten[1]
    assert mappe.laden(erg["ordner"])["beste"] == 1
    # Zweiter Bau überschreibt den ersten nicht
    assert mappe.bauen(STELLE, e, ki, unterlagen, tmp_path / "aus", heute=HEUTE)["ordner"] != erg["ordner"]


def test_unbelegtes_kommt_nicht_nach_vorn(e, unterlagen, tmp_path):
    erg = mappe.bauen(STELLE, e, FalscheKi(unbelegt=((), ("Zehn Jahre",), ())), unterlagen, tmp_path / "a")
    assert erg["beste"] == 2 and "Zehn Jahre" in erg["fassungen"][1]["maengel"][0]


def test_erfundener_name_und_maengel(e, unterlagen, tmp_path):
    ki = FalscheKi(anrede="Sehr geehrter Herr Niemand,", text="Ich kann [Fähigkeit]. " + "Wort " * 400)
    erg = mappe.bauen(STELLE, e, ki, unterlagen, tmp_path / "a")
    assert "Sehr geehrte Damen und Herren," in erg["fassungen"][0]["text"]
    assert len(erg["fassungen"][0]["maengel"]) == 2


def test_fehlende_angaben_kosten_keine_anfrage(e, tmp_path):
    ki = FalscheKi()
    with pytest.raises(mappe.MappeFehler):
        mappe.bauen(STELLE, e, ki, mappe.Unterlagen(tmp_path / "fehlt.pdf"), tmp_path)
    assert ki.fragen == []


def test_dateiname_harmlos():
    assert mappe.dateiname("../../Müller & Söhne: GmbH") == "Mueller_Soehne_GmbH"


@pytest.mark.parametrize("text,wert", [("36000 € (je Jahr)", 3000), ("15,00 bis 20 € (je Stunde)", 3460),
                                       ("ab 48000 €", 4000), ("2.500 € (je Monat)", 2500), ("", 0), ("$50k", 0)])
def test_monatsgehalt(text, wert):
    assert monatsgehalt(text) == wert


def test_vorlieben_verschieben_note():
    s = Stelle("A", "1", "Kundenberater", "Stadt Kronach", gehalt="24000 € (je Jahr)")
    basis = Einstellungen(suchbegriffe=["Kundenberater"])
    note = stichwortnote(s, basis)[0]
    for aenderung, plus in (({"oeffentlich": True}, 8), ({"wunschfirmen": ["Stadt Kronach"]}, 20),
                            ({"mindestgehalt": 3000}, -20), ({"homeoffice": "unbedingt"}, -30)):
        assert stichwortnote(s, Einstellungen(suchbegriffe=["Kundenberater"], **aenderung))[0] == note + plus


def test_ausbildung_abwaehlbar():
    s = Stelle("A", "1", "Ausbildung Fachinformatiker (m/w/d) 2027")
    assert not ausgeschlossen(s, Einstellungen()) and ausgeschlossen(s, Einstellungen(angebote=["arbeit"]))


def test_relevanz_und_filter(tmp_path):
    sp, e = Speicher(tmp_path / "t.db"), Einstellungen()
    for i, (datum, note) in enumerate((("2026-12-26", 70), ("2026-10-01", 80), ("2026-12-26", 90))):
        sp.anlegen(Stelle("A", str(i), f"Stelle {i}", f"Firma {i}", datum=datum), note, "")
    sp.status_setzen(3, "beworben")
    heute = date(2026, 12, 27)

    def ids(suche=""):
        return [z["id"] for z in ansicht.auswahl(sp.liste(), e, suche, heute)]
    assert ids() == [1, 2, 3]
    e.sortierung = "Note"
    assert ids() == [3, 2, 1] and ids("firma 1") == [2]
    e.hoechstalter = 30
    assert ids() == [3, 1]


def test_neu_benoten_laesst_ki_note(tmp_path):
    sp = Speicher(tmp_path / "t.db")
    sp.anlegen(Stelle("A", "1", "x", "y", fern=True), 10, "alt")
    sp.ki_setzen(1, 77, "von Claude")
    sp.neu_benoten(lambda z: (50 if z["fern"] else 0, "neu"))
    z = sp.eine(1)
    assert (z["note"], z["wort_note"], z["grund"]) == (77, 50, "von Claude")


def test_kontakt():
    assert kontakt("Erika MusterKundenservice\nLange Straße 5a\n96317 Kronach\n+49 176 1234567\ne@x.de") == {
        "name": "Erika Muster", "strasse": "Lange Straße 5a", "plz_ort": "96317 Kronach",
        "telefon": "+49 176 1234567", "mail": "e@x.de"}


def test_alte_einstellungen_bleiben_ladbar(tmp_path):
    (tmp_path / "einstellungen.json").write_text(json.dumps({"suchbegriffe": ["a"], "weg": 1}))
    assert Einstellungen.laden(tmp_path).angebote == ["arbeit", "ausbildung"]
