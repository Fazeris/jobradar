import hashlib
import subprocess

import pytest
import requests

from jobradar import aktualisieren as akt

INHALT = b"neue exe"
SUMME = hashlib.sha256(INHALT).hexdigest()


class Antwort:
    def __init__(self, daten=None, status=200):
        self.daten, self.status, self.headers = daten, status, {"Content-Length": str(len(INHALT))}

    def raise_for_status(self):
        if self.status != 200:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return self.daten

    def iter_content(self, _):
        yield INHALT

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def release(nummer, adresse=akt.DOWNLOAD + "build-12/Jobradar.exe", summe="sha256:" + SUMME):
    return {"tag_name": f"build-{nummer}",
            "assets": [{"name": "Jobradar.exe", "browser_download_url": adresse, "digest": summe}]}


@pytest.fixture
def ziel(tmp_path, monkeypatch):
    exe = tmp_path / "Jobradar.exe"
    exe.write_bytes(b"alt")
    monkeypatch.setattr(akt.einrichten, "ziel", lambda: exe)
    monkeypatch.setattr(akt, "BAU", 11)
    return exe


def antworten(monkeypatch, daten, status=200):
    monkeypatch.setattr(akt.requests, "get", lambda *a, **k: Antwort(daten, status))


def test_nur_neuere(monkeypatch, ziel):
    antworten(monkeypatch, release(11))
    assert akt.suchen() is None
    antworten(monkeypatch, release(12))
    assert akt.suchen()[0] == 12


@pytest.mark.parametrize("daten,status", [({}, 404), ({}, 200), (release(12, "https://boese.example/x.exe"), 200),
                                          (release(12, summe=None), 200)])
def test_ohne_brauchbare_antwort_startet_die_alte(monkeypatch, ziel, daten, status):
    antworten(monkeypatch, daten, status)
    assert akt.beim_start(True) is False and ziel.read_bytes() == b"alt"


@pytest.mark.parametrize("code,erfolg", [(0, True), (1, False)])
def test_tausch_nur_nach_bestandenem_selbsttest(monkeypatch, ziel, code, erfolg):
    antworten(monkeypatch, release(12))
    monkeypatch.setattr(akt.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code))
    assert akt.beim_start(True) is erfolg
    assert ziel.read_bytes() == (INHALT if erfolg else b"alt")
    assert not ziel.with_name("Jobradar.neu.exe").exists()
    akt.aufraeumen()
    assert [p.name for p in ziel.parent.iterdir()] == ["Jobradar.exe"]


def test_falsche_pruefsumme(monkeypatch, ziel):
    antworten(monkeypatch, release(12, summe="sha256:" + "0" * 64))
    assert akt.beim_start(True) is False and ziel.read_bytes() == b"alt"
