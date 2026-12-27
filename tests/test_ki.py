import json
import threading
import time

import pytest

from jobradar import ki
from jobradar.bewertung import KiFehler, Urteil, stichwortnote
from jobradar.einstellungen import Einstellungen
from jobradar.modell import Stelle

NAMEN = ["gemini-3.1-pro-preview", "gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-2.5-flash", "gemini-flash-latest",
         "gemini-2.5-flash-preview-tts", "gemini-2.5-flash-image", "text-embedding-004", "gemma-3-27b-it"]


class Antwort:
    def __init__(self, code, inhalt):
        self.status_code, self.inhalt, self.text = code, inhalt, json.dumps(inhalt)

    def json(self):
        return self.inhalt


def gut(text):
    return Antwort(200, {"candidates": [{"content": {"parts": [{"text": "denkt", "thought": True}, {"text": text}]},
                                         "finishReason": "STOP"}]})


@pytest.fixture
def netz(monkeypatch):
    rufe, antworten = [], []

    def request(art, adresse, headers, timeout, **k):
        rufe.append((art, adresse, headers, k))
        if art == "GET":
            return Antwort(200, {"models": [{"name": f"models/{n}", "supportedGenerationMethods": ["generateContent"]} for n in NAMEN]})
        return antworten.pop(0)
    monkeypatch.setattr(ki.requests, "request", request)
    return rufe, antworten


def test_modellwahl():
    assert ki.reihenfolge(NAMEN, True) == ["gemini-flash-latest", "gemini-3.8-flash", "gemini-2.5-flash", "gemini-3.8-flash-lite"]
    assert ki.reihenfolge(NAMEN, False)[0] == "gemini-3.8-flash-lite"


def test_antwort_und_schluessel_nur_im_kopf(netz):
    rufe, antworten = netz
    antworten.append(gut('```json\n{"note": 70, "grund": "passt"}\n```'))
    urteil = ki.Gemini(" ab c ").frage("s", "t", Urteil)
    assert urteil.note == 70
    assert rufe[1][2] == {"x-goog-api-key": "abc"} and "abc" not in rufe[1][1]


def test_limit_nimmt_naechstes_modell(netz):
    rufe, antworten = netz
    antworten += [Antwort(429, {"error": {"message": "PerDay"}}), gut('{"note": 1, "grund": ""}'), gut('{"note": 2, "grund": ""}')]
    g = ki.Gemini("x")
    assert g.frage("s", "t", Urteil, True).note == 1
    assert g.frage("s", "t", Urteil, True).note == 2
    assert [r[1].split("/")[-1] for r in rufe[1:]] == ["gemini-flash-latest:generateContent", *["gemini-3.8-flash:generateContent"] * 2]


def test_kurze_sperre_wird_abgewartet(netz):
    _, antworten = netz
    pausen = []
    antworten += [Antwort(429, {"error": {"details": [{"retryDelay": "7s"}]}}), gut('{"note": 1, "grund": ""}')]
    assert ki.Gemini("x", pausen.append).frage("s", "t", Urteil).note == 1 and pausen == [8]


def test_schema_abgelehnt_dann_im_text(netz):
    rufe, antworten = netz
    antworten += [Antwort(400, {"error": {"message": "schema"}}), gut('{"note": 5, "grund": ""}')]
    assert ki.Gemini("x").frage("s", "t", Urteil).note == 5
    assert "responseJsonSchema" not in rufe[2][3]["json"]["generationConfig"]


def test_alles_gesperrt(netz):
    _, antworten = netz
    antworten += [Antwort(429, {"error": {"message": "PerDay"}})] * 4
    with pytest.raises(KiFehler, match="Tageslimit"):
        ki.Gemini("x").frage("s", "t", Urteil)


def test_kontaktdaten_gehen_nicht_raus():
    e = Einstellungen(strasse="Weg 1", telefon="0170 1234567", mail="a@b.de")
    t = ki.ohne_kontakt("Erika\nWeg 1\n0170 1234567\n+49 170 7654321\na@b.de\nc.d@e.org\n01/2024 – 02/2025", e)
    assert t.split() == ["Erika", "01/2024", "–", "02/2025"]


def test_fremde_sprache_sinkt():
    e = Einstellungen(suchbegriffe=["Account Manager"])
    fr = Stelle("A", "1", "Account Manager", beschreibung="Nous cherchons pour les clients et vous est dans avec nous " * 4)
    de = Stelle("A", "2", "Account Manager", beschreibung="Wir suchen für die Kunden und das Team mit dir " * 4)
    assert stichwortnote(fr, e)[0] == 15 and stichwortnote(de, e)[0] == 60


def test_aussendienst_woanders_sinkt():
    e = Einstellungen(suchbegriffe=["Sales Manager"], ort="Kronach", homeoffice="lieber")
    fern = Stelle("A", "1", "Sales Manager Gebiet München", ort="München", remote=True)
    echt = Stelle("A", "2", "Sales Manager", ort="München", remote=True)
    assert stichwortnote(fern, e)[0] == 38 and stichwortnote(echt, e)[0] == 68


def haengt(monkeypatch, gerufen, schnell=()):
    """Gemini nimmt die Anfrage an und schweigt, nur die Modelle in schnell antworten."""
    def request(art, adresse, headers, timeout, **k):
        if art == "GET":
            return Antwort(200, {"models": [{"name": f"models/{n}", "supportedGenerationMethods": ["generateContent"]} for n in NAMEN]})
        gerufen.append(adresse.split("/")[-1].split(":")[0])
        if gerufen[-1] in schnell:
            return gut('{"note": 3, "grund": ""}')
        threading.Event().wait(20)
    monkeypatch.setattr(ki.requests, "request", request)


def test_schweigendes_modell_wird_schnell_ersetzt(monkeypatch):
    gerufen = []
    haengt(monkeypatch, gerufen, ["gemini-3.8-flash-lite"])
    monkeypatch.setattr(ki, "JE_ANFRAGE", 0.5)
    assert ki.Gemini("x").frage("s", "t", Urteil, True).note == 3
    assert gerufen == ["gemini-flash-latest", "gemini-3.8-flash-lite"]


def test_frist_gilt_ueber_alle_modelle(monkeypatch):
    haengt(monkeypatch, [])
    g, beginn = ki.Gemini("x"), time.monotonic()
    g.frist_setzen(1)
    with pytest.raises(KiFehler, match="zu lange"):
        g.frage("s", "t", Urteil, True)
    assert time.monotonic() - beginn < 3


def test_ueberspringen_wirkt_sofort(monkeypatch):
    haengt(monkeypatch, [])
    g, beginn = ki.Gemini("x"), time.monotonic()
    threading.Timer(0.5, g.stopp.set).start()
    with pytest.raises(KiFehler, match="übersprungen"):
        g.frage("s", "t", Urteil, True)
    assert time.monotonic() - beginn < 3


def test_denkstufe_unbekannt_dann_ohne(netz):
    rufe, antworten = netz
    antworten += [Antwort(400, {"error": {"message": "Thinking level is not supported"}}), gut('{"note": 5, "grund": ""}')]
    assert ki.Gemini("x").frage("s", "t", Urteil).note == 5
    regeln = rufe[2][3]["json"]["generationConfig"]
    assert "thinkingConfig" not in regeln and "responseJsonSchema" in regeln
