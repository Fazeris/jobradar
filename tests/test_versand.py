import email
import json
import smtplib
import zipfile
from email import policy

import pytest

from jobradar import unterlagen, versand
from jobradar.einstellungen import Einstellungen
from jobradar.modell import kurztitel


@pytest.fixture
def e():
    return Einstellungen(name="Erika Größe", mail="erika@beispiel.de", mail_adresse="erika@gmail.com", telefon="0170 1")


def test_adresse_aus_anzeige():
    text = "datenschutz@firma.de, info@firma.de oder bewerbung(at)firma.de. Schluss."
    assert versand.adresse_finden(text) == "bewerbung@firma.de"
    assert versand.adresse_finden("Mail an info@firma.de.") == "info@firma.de"
    assert versand.adresse_finden("datenschutz@firma.de") == "" == versand.adresse_finden("")


def test_nachricht_mit_anhang(e, tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1")
    n = versand.nachricht(e, " jobs@firma.de ", versand.betreff(kurztitel("Berater (m/w/d)"), e.name), "Text", pdf)
    n = email.message_from_bytes(n.as_bytes(), policy=policy.default)
    assert n["To"] == "jobs@firma.de" and n["Subject"] == "Bewerbung als Berater – Erika Größe"
    assert n["Reply-To"] == "erika@beispiel.de" and "erika@gmail.com" in n["From"]
    anhang = next(n.iter_attachments())
    assert anhang.get_filename() == "Bewerbung_Erika_Groesse.pdf" and anhang.get_content() == b"%PDF-1"


def test_keine_kopfzeilen_einschleusen(e):
    n = versand.nachricht(e, "a@b.de", "Hallo\nBcc: x@y.de", "Text")
    assert n["Bcc"] is None
    for an in ("a@b.de, c@d.de", "a@b.de\nBcc: x@y.de", "", "a@b"):
        with pytest.raises(versand.VersandFehler):
            versand.nachricht(e, an, "B", "T")


def test_kurztitel():
    for lang, kurz in {"Teamleitung Service m/w/d - Innendienst -": "Teamleitung Service - Innendienst", "Webdesigner:in/ Grafiker:in (m/w/d)":
                       "Webdesigner:in/ Grafiker:in", "Müller GmbH: Account Manager (m/w/d)* für den Markt": "Account Manager für den Markt",
                       "(Senior) SEO Manager (w/m/d)": "(Senior) SEO Manager", "Einkauf (m,w,d)": "Einkauf", "IT-Support F/M/X": "IT-Support",
                       "Sales Manager Medien/Digital": "Sales Manager Medien/Digital", "(m/w/d)": "(m/w/d)"}.items():
        assert kurztitel(lang, "Müller GmbH") == kurz


def test_texte(e):
    du, sie = versand.bewerbungstext("X", "Hallo Kim,", e), versand.bewerbungstext("X", "", e)
    assert "schicke ich euch" in du and "Viele Grüße" in du
    assert sie.startswith("Sehr geehrte Damen und Herren,") and "Mit freundlichen Grüßen\nErika Größe" in sie
    assert "am 01.12.2026" in versand.nachfasstext("X", "2026-12-01", "", e)


class Smtp:
    fehler = None

    def __init__(self, *a, **k):
        self.gesendet = Smtp.gesendet = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def login(self, a, p):
        if p != "abcd":
            raise smtplib.SMTPAuthenticationError(535, b"")

    def send_message(self, n):
        if Smtp.fehler:
            raise Smtp.fehler
        self.gesendet.append(n)


def test_senden(e, monkeypatch):
    monkeypatch.setattr(versand.smtplib, "SMTP_SSL", Smtp)
    n = versand.nachricht(e, "a@b.de", "B", "T")
    versand.senden("erika@gmail.com", "ab cd", n)
    assert Smtp.gesendet == [n]
    with pytest.raises(versand.VersandFehler, match="App-Passwort"):
        versand.senden("erika@gmail.com", "falsch", n)
    monkeypatch.setattr(Smtp, "fehler", smtplib.SMTPServerDisconnected())
    with pytest.raises(versand.VersandFehler, match="Gesendet"):  # unklar, ob sie raus ist
        versand.senden("erika@gmail.com", "abcd", n)


def test_entwurf(e, monkeypatch):
    class Imap:
        error = versand.imaplib.IMAP4.error

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def login(self, *a):
            pass

        def list(self):
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\Drafts \\HasNoChildren) "/" "[Gmail]/Entw&APw-rfe"']

        def append(self, ordner, *a):
            Imap.ziel = ordner
            return "OK", []
    monkeypatch.setattr(versand.imaplib, "IMAP4_SSL", Imap)
    versand.als_entwurf("a", "b", versand.nachricht(e, "a@b.de", "B", "T"))
    assert Imap.ziel == '"[Gmail]/Entw&APw-rfe"'


def test_datei_fuer_mailprogramm(e, tmp_path):
    datei = versand.als_datei(versand.nachricht(e, "a@b.de", "B", "T"), tmp_path / "x.eml")
    assert b"X-Unsent: 1" in datei.read_bytes()


def test_zip_mit_einstellungen(e, tmp_path):
    datei = tmp_path / "x.zip"
    with zipfile.ZipFile(datei, "w") as z:
        z.writestr("Zeugnisse/1_Zeugnis.pdf", b"%PDF")
        z.writestr("../Unterschrift.png", b"png")
        z.writestr("jobradar.json", json.dumps({"ort": "Coburg", "umkreis": "falsch", "suchbegriffe": ["Berater"], "lebenslauf": "/x"}))
    assert unterlagen.paket_einlesen(tmp_path / "d", e, datei) == "1 Zeugnisse, Unterschrift, Sucheinstellungen"
    assert (e.ort, e.umkreis, e.suchbegriffe, e.lebenslauf) == ("Coburg", 50, ["Berater"], "")
    assert e.unterschrift == str(tmp_path / "d/unterlagen/unterschrift/Unterschrift.png")
    with zipfile.ZipFile(datei, "w") as z:
        z.writestr("bild.txt", "x")
    with pytest.raises(unterlagen.UnterlagenFehler):
        unterlagen.paket_einlesen(tmp_path / "d", e, datei)
