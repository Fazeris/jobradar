import imaplib
import socketserver
import threading
from datetime import datetime

import pytest

from jobradar import postfach
from jobradar.modell import Stelle
from jobradar.speicher import Speicher

HEUTE = datetime(2026, 12, 27)


def mail(betreff, text, von="", an="", html=False):
    art = "html" if html else "plain"
    return (f"From: {von or 'ich@gmail.com'}\r\nTo: {an or 'ich@gmail.com'}\r\nSubject: {betreff}\r\n"
            f"Content-Type: text/{art}; charset=utf-8\r\n\r\n{text}").encode()


def beleg(betreff, text="", von="", an=""):
    m = postfach.lesen(1, "2026-12-20", bool(an), mail(betreff, text, von, an))
    return m, postfach.Beleg(vars(m))


def pruefe(b, titel, firma, quelle="Arbeitnow", id_="1"):
    return postfach.pruefen({"titel": titel, "firma": firma, "quelle": quelle, "quelle_id": id_},
                            [b], HEUTE)


def test_referenznummer_ist_eindeutig():
    m, b = beleg("Bewerbung als Hilfskraft – Ref. 10001-1004063663-S", an="x@ganz-anders.de")
    assert m.bewerbung
    assert pruefe(b, "Bürokraft", "Muster AG", "Arbeitsagentur", "10001-1004063663-S")[1]
    assert pruefe(b, "Bürokraft", "Muster AG", "Arbeitsagentur", "10001-1004063664-S") == ("", False)


def test_eingangsbestaetigung_stelle_und_firma():
    _, b = beleg("Ihre Bewerbung bei DELIGHT GmbH: Eingangsbestätigung",
                 "vielen Dank für die Zusendung Ihrer Bewerbungsunterlagen als Webdesigner",
                 von="noreply@portal.example")
    assert pruefe(b, "Webdesigner:in (m/w/d)", "Delight GmbH") == ("Beworben am 20.12.2026", True)
    assert pruefe(b, "Lagerhelfer", "Delight GmbH & Co. KG") == ("Firma: 20.12.2026", False)
    assert pruefe(b, "Webdesigner", "Andere GmbH") == ("", False)


def test_eigene_mail_zaehlt_ueber_empfaenger_nicht_ueber_lebenslauf():
    _, b = beleg("Bewerbung als Kundenberater", "Zuvor war ich bei IONOS SE.",
                 an="bewerbung@maschinenbau-ullrich.de")
    assert pruefe(b, "Kundenberater (m/w/d)", "Ullrich Maschinenbau GmbH")[1]
    assert pruefe(b, "Kundenberater", "IONOS SE") == ("", False)


def test_zitierte_bewerbung_zaehlt_nicht():
    _, b = beleg("AW: Bewerbung als Kundenberater", "Danke, wir melden uns.\n\nVon: Ich\nBei IONOS SE war ich",
                 von="Personal <personal@piko.example>")
    assert pruefe(b, "Kundenberater", "IONOS SE") == ("", False)
    assert pruefe(b, "Kundenberater", "PIKO Spielwaren GmbH")[1]


@pytest.mark.parametrize("firma", ["Team GmbH", "Karriere AG", "", "AG"])
def test_allerweltsnamen_treffen_nicht(firma):
    _, b = beleg("Vielen Dank für Ihre Bewerbung", "Unser Team bei uns, Karriere", von="Team <jobs@x.example>")
    assert pruefe(b, "Kundenberater", firma) == ("", False)


@pytest.mark.parametrize("betreff,text,zaehlt", [
    ("Unvollständige Bewerbung - Lager", "deine Bewerbung angefangen", False),
    ("Application key has been created", "Your API key", False),
    ("Bewerbung abschließen", "schließen Sie die Bewerbung ab", False),
    ("5 Tipps für die Bewerbung", "So überzeugst du", False),
    ("Bewerbung über Indeed: Sekretär", "weitergeleitet", True),
    ("We have received your application!", "Thank you for applying", True),
    ("Vielen Dank für deine Bewerbung", "", True),
    ("Einladung zum digitalen Vorstellungsgespräch", "Guten Tag", True),
    ("Eingangsbestätigung", "Ich habe den Bogen Ihren Bewerbungsunterlagen hinzugefügt", True),
    ("Jobsuche nach 50", "Tipps für das Vorstellungsgespräch", False)])
def test_was_als_bewerbung_zaehlt(betreff, text, zaehlt):
    assert beleg(betreff, text, von="a@b.example")[0].bewerbung is zaehlt


class FalschesGmail(socketserver.StreamRequestHandler):
    """Spricht genug IMAP, damit das echte imaplib die Antworten zerlegt."""
    mails = {5: (b"\\\\Sent", mail("Bewerbung als Kundenberater", "Hallo", an="jobs@muster.example")),
             9: (b"\\\\Inbox", mail("Newsletter zur Bewerbung", "Tipps", von="n@news.example"))}

    def handle(self):
        self.server.befehle = []
        self.wfile.write(b"* OK bereit\r\n")
        while zeile := self.rfile.readline():
            self.server.befehle.append(zeile)
            tag, befehl = zeile.split(b" ", 1)
            wort, fertig = befehl.upper(), b"OK fertig"
            if wort.startswith(b"CAPABILITY"):
                self.wfile.write(b"* CAPABILITY IMAP4rev1 X-GM-EXT-1\r\n")
            elif wort.startswith(b"LOGIN") and b"abcdefgh" not in befehl:
                fertig = b"NO [AUTHENTICATIONFAILED] Invalid credentials"
            elif wort.startswith(b"LIST"):
                self.wfile.write(b'* LIST (\\HasNoChildren) "/" "INBOX"\r\n'
                                 b'* LIST (\\All \\HasNoChildren) "/" "[Gmail]/Alle Nachrichten"\r\n')
            elif wort.startswith(b"EXAMINE"):
                self.wfile.write(b"* 2 EXISTS\r\n* OK [UIDVALIDITY 7] gueltig\r\n")
                fertig = b"OK [READ-ONLY] fertig"
            elif wort.startswith(b"UID SEARCH"):
                laenge = int(befehl.rsplit(b"{", 1)[1].split(b"}")[0])
                self.wfile.write(b"+ weiter\r\n")
                self.server.befehle.append(self.rfile.read(laenge))
                self.rfile.readline()
                self.wfile.write(b"* SEARCH 5 9\r\n")
            elif wort.startswith(b"UID FETCH"):
                for uid in befehl.split()[2].split(b","):
                    labels, inhalt = self.mails[int(uid)]
                    self.wfile.write(b'* 1 FETCH (X-GM-LABELS ("%s") UID %s INTERNALDATE '
                                     b'"20-Dec-2026 10:00:00 +0000" BODY[]<0> {%d}\r\n%s)\r\n'
                                     % (labels, uid, len(inhalt), inhalt))
            elif wort.startswith(b"LOGOUT"):
                self.wfile.write(b"* BYE\r\n")
            self.wfile.write(tag + b" " + fertig + b"\r\n")


@pytest.fixture
def gmail(monkeypatch):
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), FalschesGmail) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(postfach.Gmail, "_verbinden", lambda self: imaplib.IMAP4(
            "127.0.0.1", server.server_address[1], timeout=5))
        yield server
        server.shutdown()


def test_abgleich_ueber_imap(gmail, tmp_path):
    sp = Speicher(tmp_path / "t.db")
    sp.anlegen(Stelle("Arbeitnow", "1", "Kundenberater (m/w/d)", "Muster GmbH"), 70, "")
    sp.anlegen(Stelle("Arbeitnow", "2", "Fahrer", "Muster GmbH"), 70, "")
    konto = postfach.Gmail("ich@gmail.com", "abcd efgh")
    assert postfach.abgleichen(sp, konto, heute=HEUTE) == (1, 1)
    eins, zwei = sp.alle()
    assert (eins["status"], eins["bewerbung"]) == ("beworben", "Beworben am 20.12.2026")
    assert (zwei["status"], zwei["bewerbung"]) == ("neu", "Firma: 20.12.2026")
    befehle = b"".join(gmail.befehle)
    assert b"EXAMINE" in befehle and b"SELECT" not in befehle and b"BODY.PEEK" in befehle
    assert "subject:vorstellungsgespräch".encode() in befehle
    # Korrektur von Hand bleibt, Mails werden nicht erneut geladen
    sp.status_setzen(eins["id"], "neu")
    assert postfach.abgleichen(sp, konto, heute=HEUTE) == (1, 0)
    assert sp.eine(eins["id"])["status"] == "neu" and b"FETCH" not in b"".join(gmail.befehle)
    sp.postfach_vergessen()
    assert sp.mail_uids() == set()


def test_falsches_passwort(gmail, tmp_path):
    with pytest.raises(postfach.PostfachFehler, match="App-Passwort"):
        postfach.Gmail("ich@gmail.com", "falsch").neue("", set())


def test_alte_datenbank_bekommt_spalte(tmp_path):
    import sqlite3
    sp = Speicher(tmp_path / "t.db")
    db = sqlite3.connect(tmp_path / "t.db")
    db.execute("ALTER TABLE stellen DROP COLUMN bewerbung")
    db.close()
    Speicher(tmp_path / "t.db")
    sp.anlegen(Stelle("a", "1", "t", "f"), 1, "")
    assert sp.alle()[0]["bewerbung"] == ""


def nachricht(uid, tag, betreff, text, von):
    return postfach.lesen(uid, tag, False, mail(betreff, text, von))


INDEED, NEUES, STEP = "Indeed <indeedapply@indeed.com>", "Gamma AG <noreply@indeed.com>", "StepStone <info@email.stepstone.de>"


def test_boersen_tragen_bewerbung_und_absage_ein(tmp_path):
    sp = Speicher(tmp_path / "t.db")
    sp.anlegen(Stelle("Arbeitnow", "7", "Texter (m/w/d)", "Delta GmbH"), 60, "")
    with sp._db() as db:
        db.execute("UPDATE stellen SET gefunden='2026-12-01 10:00'")
    mails = [
        nachricht(3, "2026-12-12", "Neuigkeiten zu Ihrer Bewerbung von Gamma AG",
                  "Vielen Dank für Ihre Bewerbung auf die Stelle als Kundenberater (m/w/d) bei Gamma AG. "
                  "Leider konnte Ihre Bewerbung nicht berücksichtigt werden.", NEUES),
        nachricht(1, "2026-12-10", "Bewerbung über Indeed: Kundenberater (m/w/d)", "Ihre Bewerbung wurde weitergeleitet. Viel Erfolg!", INDEED),
        nachricht(2, "2026-12-11", "Erika, deine Bewerbung als Texter (m/w/d) ist raus",
                  "Sie wurde erfolgreich zugestellt. Erhöhe deine Chancen: Fremdfirma GmbH", STEP),
        nachricht(4, "2026-12-13", "Erika, vergiss nicht deine Bewerbung!", "Bewerbung als Koch abschließen", STEP),
        nachricht(5, "2026-12-13", "Bewerbung über Indeed: Betrug", "Ihre Bewerbung", "Indeed <x@indeed.com.boese.example>")]
    assert "Fremdfirma" not in mails[2].text and not mails[3].bewerbung
    assert postfach.boersen_uebernehmen(sp, mails) == (2, 1)
    assert postfach.boersen_uebernehmen(sp, mails)[0] == 0  # zweimal lesen trägt nichts doppelt ein
    stand = {(s["titel"], s["firma"]): (s["status"], s["beworben_am"]) for s in sp.alle()}
    assert stand == {("Texter (m/w/d)", "Delta GmbH"): ("beworben", "2026-12-11"),
                     ("Kundenberater (m/w/d)", "Gamma AG"): ("absage", "2026-12-10")}
