import json
from datetime import date, datetime

import pytest
from pypdf import PdfReader

from jobradar import ansicht, baukasten, blatt, mappe, rechtschreibung
from jobradar.bewertung import KiFehler, ausgeschlossen, monatsgehalt, stichwortnote
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle
from jobradar.profil import kontakt
from jobradar.speicher import Speicher

HEUTE = datetime(2026, 12, 27)
STELLE = {"titel": "Kundenberater (m/w/d)", "firma": "Müller & Söhne GmbH", "ort": "Kronach", "quelle": "A",
          "quelle_id": "1", "beschreibung": "Bewerbung an Frau Beispiel, Hauptstraße 5, 96317 Kronach. " * 12}


CV = """Erika Größe
geboren am 01.02.1990
PROFIL
Kundenberaterin mit Erfahrung am Telefon. Ich spreche Deutsch.
BERUFSERFAHRUNG
01/2024 – 02/2025 Kundenberater
Alpha GmbH, Kronach
– Telefonische Bearbeitung von Kundenanliegen und
Reklamationen
– Top-5-Verkäufer im Team
03/2023 – 04/2023 Ausbildung (nicht fortgeführt)
Beta KG
KENNTNISSE
Sprachen Deutsch (Muttersprache), Englisch (fließend)
IT und Online MS Office (Word, Excel), CRM-Systeme,
HTML
REFERENZEN
Service „Sie arbeitete stets äußerst sorgfältig und zu unserer vollsten Zufriedenheit.“
Alpha GmbH, Arbeitszeugnis 2025
"""


class FalscheKi:
    def __init__(self, noten=(70, 90, 80), unbelegt=((), (), ()), anrede="Sehr geehrte Frau Beispiel,", text="Satz.", zeit="01/2024 – 02/2025"):
        self.noten, self.unbelegt, self.anrede, self.text = noten, unbelegt, anrede, text
        self.fragen, self.zeit = [], zeit

    def frage(self, system, text, form, gruendlich=False):
        self.fragen.append((system, text))
        if form is mappe.Entwurf:
            return mappe.Entwurf(
                anforderungen=[mappe.Anforderung(begriff="Bewerbung", beleg="Praxis"),
                               mappe.Anforderung(begriff="Hauptstraße", beleg=""),
                               mappe.Anforderung(begriff="Erfunden", beleg="x")],
                kurzprofil="Kurz.", zitate=[mappe.Zitat(text="Nie gesagt", quelle="X")],
                lebenslauf=mappe.Lebenslauf(kenntnisse=[], abschnitte=[mappe.Abschnitt(titel="Beruf", stationen=[
                    mappe.Station(zeitraum=self.zeit, titel="Kundenberater", firma="Alpha GmbH", punkte=[]),
                    mappe.Station(zeitraum="03/2023 – 04/2023", titel="Ausbildung (nicht fortgeführt)", firma="Beta KG",
                                  punkte=[])])]),
                stellentyp="Privatwirtschaft", zeugnisse=[2, 2, 9], fehlende_unterlagen=[], bewerbungsweg="Mail",
                empfaenger=["Müller & Söhne GmbH", "Erfundene Straße 1", "Hauptstraße 5", "96317 Kronach"],
                fassungen=[mappe.Fassung(betreff="Bewerbung", anrede=self.anrede, absaetze=[self.text] * 3)] * 3)
        return mappe.Vergleich(begruendung="Weil.", unterlagen_unbelegt=[], pruefungen=[
            mappe.Pruefung(passung=n, konkret=n, sprache=n, unbelegt=list(u), staerke="a", schwaeche="b")
            for n, u in zip(self.noten, self.unbelegt)])


@pytest.fixture
def e():
    return Einstellungen(profiltext=CV, name="Erika Größe", strasse="Weg 1", plz_ort="96317 Kronach")


@pytest.fixture
def unterlagen(tmp_path):
    ab = blatt.Absender("Erika Größe", "Weg 1", "96317 Kronach", "", "")
    pfade = []
    for name in ("lebenslauf", "1_Schulzeugnis", "2_Arbeitszeugnis"):
        pfade.append(tmp_path / f"{name}.pdf")
        pfade[-1].write_bytes(blatt.deckblatt(ab, name, "", []))
    return mappe.Unterlagen(pfade[0], pfade[1:])


def test_mappe_drei_fassungen_beste_vorn(e, unterlagen, tmp_path):
    e.teile = ["deckblatt", "anschreiben", "profil", "lebenslauf", "zeugnisse"]
    e.stationen = {z["kennung"]: "immer" for z in baukasten.stationswahl(None, e)}
    ki = FalscheKi()
    erg = mappe.bauen(STELLE, e, ki, unterlagen, tmp_path / "aus", heute=HEUTE)
    assert erg["seiten"] == {"deckblatt": 0, "anschreiben": 1, "profil": 2, "lebenslauf": 3, "zeugnisse": 4}
    assert erg["beste"] == 1 and [f["note"] for f in erg["fassungen"]] == [70, 90, 80]
    assert erg["weggelassen"] == ["Schulzeugnis"]
    dateien = sorted(tmp_path.glob("aus/*/*.pdf"))
    assert len(dateien) == 3
    seiten = [s.extract_text() for s in PdfReader(dateien[0]).pages]
    assert len(seiten) == 5  # Deckblatt, Anschreiben, Profil, Lebenslauf, ein Zeugnis
    assert "Alpha GmbH" in seiten[3] and "Nie gesagt" not in seiten[2]
    assert erg["keywords"] == 2 and erg["ohne_beleg"] == ["Hauptstraße"]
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
    e.lebenslauf_neu = False
    with pytest.raises(mappe.MappeFehler, match="Lebenslauf fehlt"):
        mappe.bauen(STELLE, e, ki, mappe.Unterlagen(tmp_path / "fehlt.pdf"), tmp_path)
    e.name = ""
    with pytest.raises(mappe.MappeFehler, match="Name"):
        mappe.bauen(STELLE, e, None, mappe.Unterlagen(None), tmp_path)
    assert ki.fragen == []


def test_falsche_jahreszahl_faellt_auf_eigenen_text_zurueck(e, unterlagen, tmp_path):
    ki = FalscheKi(zeit="01/2020 – 02/2025")
    erg = mappe.bauen(STELLE, e, ki, unterlagen, tmp_path / "a")
    assert len(ki.fragen) == 4 and "aus deinem eigenen Text" in erg["hinweise"][0]
    assert "01/2024 – 02/2025 Kundenberater" in mappe.lebenslauf_text(erg)


ANZEIGE = {"titel": "Mitarbeiter Kundenservice (m/w/d)", "firma": "Gamma AG", "ort": "Coburg", "quelle": "A",
           "quelle_id": "1", "beschreibung": "Sie bearbeiten Reklamationen und Kundenanfragen. Ihre Kenntnisse: "
           "MS Office, SAP, sehr gute Englischkenntnisse und eine sorgfältige Arbeitsweise. Voraussetzung ist eine "
           "abgeschlossene Berufsausbildung. Ansprechpartnerin: Frau Dr. Eva Muster Telefon 0123, jobs@gamma.example"}


def test_mappe_ohne_schluessel(e, unterlagen, tmp_path):
    e.angaben = "Verfügbar ab sofort in Vollzeit. Krankheit nicht erwähnen."
    erg = mappe.bauen(ANZEIGE, e, None, unterlagen, tmp_path / "a", heute=HEUTE)
    brief = erg["fassungen"][0]["text"]
    assert "Sehr geehrte Frau Dr. Muster," in brief and "Alpha GmbH (01/2024 bis 02/2025)" in brief
    assert "Verfügbar ab sofort in Vollzeit." in brief and "Krankheit" not in brief and "SAP" not in brief
    assert erg["ohne_beleg"] == ["SAP", "abgeschlossene Berufsausbildung"]
    assert all(f["nicht_genannt"] == [] and f["maengel"] == [] for f in erg["fassungen"])
    seiten = [s.extract_text() for s in PdfReader(sorted(tmp_path.glob("a/*/*.pdf"))[0]).pages]
    lebenslauf = " ".join(seiten[2].split())
    assert "nicht fortgeführt" not in lebenslauf and any("weggelassen" in h for h in erg["hinweise"])
    assert "Schwerpunkte" in lebenslauf and "Kundenanliegen und Reklamationen" in lebenslauf
    assert erg["weggelassen"] == []


def test_ohne_schluessel_du_anzeige(e):
    s = {**ANZEIGE, "beschreibung": "Du liebst Kundenservice? Dein Team wartet auf dich."}
    f = baukasten.entwerfen(s, e, []).fassungen
    assert f[0].anrede == "Hallo zusammen," and "eure Stelle" in f[0].absaetze[0]


def test_unlesbarer_profiltext_nimmt_eigene_pdf(e, unterlagen, tmp_path):
    e.profiltext = "Nur ein Satz ohne Aufbau."
    erg = mappe.bauen(ANZEIGE, e, None, unterlagen, tmp_path / "a")
    assert "eigene PDF" in erg["hinweise"][0]


@pytest.mark.parametrize("typ,folge", [("Privatwirtschaft", [2, 1]), ("Ausbildung", [1, 2]),
                                       ("öffentlicher Dienst", [3, 1, 4, 2])])
def test_zeugnisse_nach_stellentyp(typ, folge):
    namen = ["1_Realschulzeugnis.pdf", "2_Arbeitszeugnis_Alpha.pdf", "3_Zeugnis_Landespersonalausschuss.pdf",
             "4_Dienstzeugnis_OLG.pdf"]
    assert baukasten.zeugnisfolge([mappe.Path(n) for n in namen], typ, []) == folge


def test_paket_sortieren():
    w = mappe.paket_sortieren(["x/Lebenslauf_A.pdf", "x/Zeugnisse/1_Zeugnis.pdf", "x/Unterschrift.png", "x/", "x/lies.txt"])
    assert w == {"lebenslauf": ["x/Lebenslauf_A.pdf"], "zeugnisse": ["x/Zeugnisse/1_Zeugnis.pdf"],
                 "unterschrift": ["x/Unterschrift.png"]}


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


def test_station_nie_ist_ueberall_weg(e, unterlagen, tmp_path):
    alpha = next(z for z in baukasten.stationswahl(None, e) if "Alpha" in z["firma"])
    assert alpha["art"] == "Arbeit" and alpha["dabei"]
    beta = next(z for z in baukasten.stationswahl(ANZEIGE, e) if "Beta" in z["firma"])
    assert beta["art"] == "Ausbildung" and not beta["dabei"]
    e.stationen = {alpha["kennung"]: "nie", beta["kennung"]: "immer"}
    e.profiltext = e.profiltext.replace("Ich spreche Deutsch.", "Ich spreche Deutsch. Bei Alpha war ich gern.")
    unterlagen.zeugnisse.append(tmp_path / "3_Zeugnis_Alpha.pdf")
    erg = mappe.bauen(ANZEIGE, e, None, unterlagen, tmp_path / "a", heute=HEUTE)
    alles = "".join(f["text"] for f in erg["fassungen"]) + mappe.lebenslauf_text(erg)
    assert "Alpha" not in alles and "vollsten Zufriedenheit" not in alles and "Beta KG" in alles
    assert not any("Alpha" in z for z in erg["aussehen"]["zeugnisse"]) and "Alpha" in e.profiltext


def test_luecke_wird_genannt(e):
    wahl = baukasten.stationswahl(None, e)
    for z in wahl:
        z["dabei"] = "Alpha" not in z["firma"]
    assert baukasten.luecken(wahl, HEUTE) == ["01/2024 bis 02/2025"]


@pytest.mark.parametrize("anrede,wort", [("sie", "Sehr geehrte"), ("du", "Hallo"), ("auto", "Hallo")])
def test_anrede_waehlbar(e, anrede, wort):
    s = {**ANZEIGE, "beschreibung": "Du liebst Kundenservice? Dein Team wartet auf dich."}
    e.anrede = anrede
    assert baukasten.entwerfen(s, e, []).fassungen[0].anrede.startswith(wort)


def test_eintritt_und_gehalt(e):
    e.eintritt, e.umfang, e.gehaltswunsch = "ab sofort", "Vollzeit", "2.800 Euro"
    assert baukasten.angaben_saetze(ANZEIGE, e) == "Ich kann ab sofort anfangen, in Vollzeit."
    frage = {"beschreibung": "Nennen Sie Ihre Gehaltsvorstellung."}
    assert "2.800 Euro brutto im Monat." in baukasten.angaben_saetze(frage, e)
    e.gehalt_nennen = "nie"
    assert "2.800" not in baukasten.angaben_saetze(frage, e)


def test_lebenslauf_und_aussehen_aendern(e, unterlagen, tmp_path):
    erg = mappe.bauen(ANZEIGE, e, None, unterlagen, tmp_path / "a", heute=HEUTE)
    ordner = erg["ordner"]
    text = mappe.lebenslauf_text(erg)
    erg, abweichung = mappe.lebenslauf_aendern(ordner, text.replace("Top-5-Verkäufer", "Beste Verkäuferin"), e)
    assert abweichung == [] and "Beste Verkäuferin" in mappe.lebenslauf_text(erg)
    _, abweichung = mappe.lebenslauf_aendern(ordner, text.replace("01/2024", "01/2020"), e)
    assert abweichung
    with pytest.raises(mappe.MappeFehler, match="Keine Station"):
        mappe.lebenslauf_aendern(ordner, "nur so", e)
    for design in blatt.DESIGNS:
        erg = mappe.aussehen_aendern(ordner, {"design": design, "teile": ["lebenslauf", "anschreiben"]}, e)
        seiten = [s.extract_text() for s in PdfReader(f"{ordner}/{erg['fassungen'][0]['datei']}").pages]
        assert len(seiten) == 2 and "Kenntnisse" in seiten[0] and "Mit freundlichen" in seiten[1]
    with pytest.raises(mappe.MappeFehler, match="Mindestens ein Teil"):
        mappe.aussehen_aendern(ordner, {"teile": []}, e)


def test_lebenslauf_text_hin_und_zurueck(e):
    cv, profil = baukasten.lebenslauf_lesen(e.profiltext, e.name)
    assert baukasten.lebenslauf_lesen(baukasten.als_text(cv, profil), "") == (cv, profil)


def test_rechtschreibung():
    funde = rechtschreibung.pruefen("Ich freuhe mich auf die die Stelle bei Zuglimonk. Ihre Kundenbetreuung passt.", "Zuglimonk AG")
    assert [(f.wort, f.meldung) for f in funde] == [("freuhe", "unbekanntes Wort")]
    funde = rechtschreibung.pruefen("Das Team Team hilft Ihnen und dir gern.")
    assert [f.meldung for f in funde] == ["doppeltes Wort", "Du und Sie gemischt"]
    assert "Gestaltung" in rechtschreibung.vorschlaege("Gestaltng")


def test_umbrochene_kenntnisse_bleiben_vollstaendig():
    cv, _ = baukasten.lebenslauf_lesen("KENNTNISSE\nService Customer Support, Customer\nSuccess, Telefonie\nSprachen: Deutsch", "")
    assert [(k.bereich, k.begriffe) for k in cv.kenntnisse] == [
        ("Service", ["Customer Support", "Customer Success", "Telefonie"]), ("Sprachen", ["Deutsch"])]


def test_nachbessern_scheitert_erster_entwurf_bleibt(e, unterlagen, tmp_path):
    ki = FalscheKi(unbelegt=(("Erfunden",), (), ()))
    echt = ki.frage

    def frage(*a, **k):
        if len(ki.fragen) == 2:
            raise KiFehler("Gemini hat zu lange gebraucht")
        return echt(*a, **k)
    ki.frage = frage
    erg = mappe.bauen(STELLE, e, ki, unterlagen, tmp_path)
    assert not erg["ohne_ki"] and erg["fassungen"][0]["unbelegt"] == ["Erfunden"]
