"""Liest Bewerbungsmails aus Gmail (nur lesend) und gleicht sie mit den Funden ab."""
import email
import email.errors
import email.header
import email.policy
import imaplib
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import getaddresses

from .modell import Stelle, kurztitel, normal, ohne_html

SERVER = "imap.gmail.com"
# Gmail sucht selbst, übertragen werden nur die Treffer. Newsletter der Jobbörsen bleiben draußen.
WERBUNG = ("app.instaffo.com", "my.jobs.ch", "hiring.amazon", "jobagent.jobvector.de", "myworkday.com",
           "email.hays.com", "messages-noreply@linkedin.com", "jobalerts-noreply@linkedin.com", "news.bundeswehrkarriere.de", "jobalert.indeed.com", "alert.indeed.com")
ANFRAGE = ("newer_than:1y -in:drafts -in:chats " + " ".join(f"-from:{w}" for w in WERBUNG) +
           " {subject:bewerbung subject:initiativbewerbung subject:bewerbungsstatus subject:beworben "
           "subject:eingangsbestätigung subject:vorstellungsgespräch subject:auswahlverfahren subject:applying "
           'subject:application from:bewerbung "ihre bewerbung" "ihrer bewerbung" "deine bewerbung" '
           '"deiner bewerbung" "ihre bewerbungsunterlagen" "ihren bewerbungsunterlagen" '
           '"thank you for applying" "your application"}')
HOECHSTENS = 1000
REGELN = 3  # erhöhen, wenn Suche oder Erkennung sich ändern, dann wird einmal neu gelesen
ANFANG = 40_000  # Bytes je Mail, der Text steht vorn, Anhänge werden nicht geladen
FRISCH = timedelta(days=120)  # ältere Bewerbungen gelten nur noch als Hinweis auf die Firma

UNFERTIG = re.compile(r"unvollst|abschlie(ß|ss)en|application key|incomplete|nicht abgeschlossen"
                      r"|vergiss nicht|noch interessiert|jobs? f(ü|ue)r dich|neue stellen|offene stellen", re.I)
BESTAETIGT = re.compile(
    r"dank\w* f(ü|ue)r (ihre|deine|die (zusendung|(ü|ue)bersendung|einsendung))[\w\s-]{0,40}bewerb"
    r"|(eingang|erhalt)\w* (ihrer|deiner|der) bewerb|bewerbung\w*[^.\n]{0,60}(erhalten|eingegangen|angekommen)"
    r"|bewerbung wurde|(ihre|deine) bewerbung (bei|als|um|auf|f(ü|ue)r|zum|zur)\b"
    r"|(zu|r) (ihrer|deiner) bewerbung|bei uns beworben|bewerbung (ü|ue)ber indeed|eingangsbest(ä|ae)tigung"
    r"|einladung zu[mr]? [^.\n]{0,40}(vorstellungsgespr|auswahlverfahren|eignungstest|bewerbungsgespr)"
    r"|ihren bewerbungsunterlagen|bewerbungsstatus"
    r"|dank\w* f(ü|ue)r (ihr|dein) interesse an (einer|der|unserer) (stelle|position|ausbildung|t(ä|ae)tigkeit|mitarbeit)"
    r"|absage|thank you for (applying|your application)|(received|submitted) your application"
    r"|your application (for|to|as|was|has)", re.I)
ANTWORT = re.compile(r"^\s*(aw|re|antwort|auto\w*|automat\w+ \w+)\s*:.*bewerbung", re.I)
ZITAT = re.compile(r"(?im)^\s*(>|(von|from|gesendet|sent):|-{3,}.*(nachricht|message)|.*\bschrieb\b.*:\s*$)")

RECHTSFORM = r"gmbh|mbh|ag|kg|kgaa|ohg|ug|se|e v|ev|gbr|inc|ltd|llc|b v|co"
FUELLWORT = {"und", "the", "der", "die", "das", "deutschland", "germany", "group", "gruppe",
             "holding", "haftungsbeschraenkt", "i", "g"}
ALLERWELT = {"team", "karriere", "career", "jobs", "job", "personal", "recruiting", "bewerbung",
             "service", "kundenservice", "stadt", "bayern", "bund", "deutsche", "firma", "autohaus",
             "praxis", "info", "mail", "digital", "medien", "marketing", "vertrieb", "agentur",
             "office", "support", "work", "home", "people", "talent", "media", "online"}
TITELFUELLER = {"fuer", "oder", "eine", "einen", "beim", "alle", "gender", "genders", "divers",
                "vollzeit", "teilzeit", "remote", "homeoffice", "sowie", "with", "from"}


class PostfachFehler(Exception):
    pass


@dataclass
class Mail:
    uid: int
    datum: str
    gesendet: bool
    betreff: str
    gegenueber: str  # Namen und Adressen der anderen Seite
    text: str
    bewerbung: bool


def _text(nachricht) -> str:
    teile = []
    for teil in nachricht.walk():
        if teil.get_content_type() not in ("text/plain", "text/html") or teil.get_filename():
            continue
        roh = teil.get_payload(decode=True) or b""
        try:
            text = roh.decode(teil.get_content_charset() or "utf-8", "replace")
        except LookupError:
            text = roh.decode("utf-8", "replace")
        teile.append(ohne_html(text) if teil.get_content_type() == "text/html" else text)
    return "\n".join(teile)


def lesen(uid: int, datum: str, gesendet: bool, roh: bytes) -> Mail:
    n = email.message_from_bytes(roh, policy=email.policy.compat32)

    roh_kopf = {k.lower(): v for k, v in reversed(list(n.raw_items()))}

    def kopf(name):
        # Manche Absender schreiben Umlaute unkodiert in den Kopf.
        wert = str(roh_kopf.get(name.lower(), "")).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        try:
            return str(email.header.make_header(email.header.decode_header(wert)))
        except (LookupError, ValueError, email.errors.HeaderParseError):
            return wert

    betreff = " ".join(kopf("Subject").split())
    gegenueber = " ".join(f"{name} <{adresse}>" for name, adresse in
                          getaddresses([kopf("To" if gesendet else "From")]))
    text = _text(n)
    if not gesendet:
        # Zitierte eigene Bewerbungen nennen frühere Arbeitgeber, die zählen nicht.
        zitat = ZITAT.search(text)
        text = text[:zitat.start()] if zitat else text
    # StepStone hängt an die Bestätigung Werbung für andere Stellen, deren Firmen zählen nicht.
    text = re.split(r"Erhöhe deine Chancen|Du passt auch gut zu|Ähnliche (?:Jobs|Stellen)", text)[0][:6000]
    if UNFERTIG.search(betreff):
        zaehlt = False
    elif gesendet:
        zaehlt = bool(re.search(r"bewerbung|application", betreff, re.I))
    else:
        zaehlt = bool(ANTWORT.search(betreff) or BESTAETIGT.search(f"{betreff}\n{text[:2500]}"))
    return Mail(uid, datum, gesendet, betreff, gegenueber, text, zaehlt)


class Gmail:
    def __init__(self, adresse: str, passwort: str):
        self.adresse, self.passwort = adresse.strip(), "".join(passwort.split())

    def _verbinden(self):
        return imaplib.IMAP4_SSL(SERVER, timeout=40)

    def neue(self, kennung: str, bekannt: set, melde=lambda t: None):
        """Liefert (Kennung des Postfachs, neue Mails). Andere Kennung heißt: alles neu gelesen."""
        try:
            im = self._verbinden()
        except OSError:
            raise PostfachFehler("Gmail nicht erreichbar") from None
        try:
            try:
                im.login(self.adresse, self.passwort)
            except imaplib.IMAP4.error:
                raise PostfachFehler("Anmeldung abgelehnt. Es muss ein App-Passwort sein, "
                                     "nicht das normale Google-Passwort") from None
            return self._lesen(im, kennung, bekannt, melde)
        except (OSError, imaplib.IMAP4.error, UnicodeError):
            raise PostfachFehler("Verbindung zu Gmail abgebrochen") from None
        finally:
            try:
                im.logout()
            except (OSError, imaplib.IMAP4.error):
                pass

    def _lesen(self, im, kennung, bekannt, melde):
        ordner = None
        for zeile in im.list()[1]:
            treffer = re.match(rb'\((.*?)\) (?:"[^"]*"|NIL) (.+)$', zeile or b"")
            if treffer and rb"\All" in treffer.group(1).split():
                ordner = treffer.group(2).decode("ascii")
        if not ordner:
            raise PostfachFehler("Ordner „Alle Nachrichten“ ist in Gmail für IMAP ausgeblendet")
        if im.select(ordner, readonly=True)[0] != "OK":
            raise PostfachFehler("Postfach nicht lesbar")
        stand = im.response("UIDVALIDITY")[1][0]
        neu_kennung = f"{self.adresse.lower()}|{stand.decode() if stand else ''}|{REGELN}"
        if neu_kennung != kennung:
            bekannt = set()
        im.literal = ANFRAGE.encode()  # als eigener Block, weil Umlaute darin stehen
        antwort, daten = im.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
        if antwort != "OK":
            raise PostfachFehler("Suche im Postfach nicht möglich")
        uids = [u for u in (int(x) for x in (daten[0] or b"").split()) if u not in bekannt]
        uids = uids[-HOECHSTENS:]
        mails = []
        for i in range(0, len(uids), 20):
            melde(f"Postfach: {i} von {len(uids)} Mails gelesen")
            _, teile = im.uid("FETCH", ",".join(map(str, uids[i:i + 20])),
                              f"(UID INTERNALDATE X-GM-LABELS BODY.PEEK[]<0.{ANFANG}>)")
            for teil in teile:
                if not isinstance(teil, tuple):
                    continue
                kopf = teil[0]
                uid = re.search(rb"UID (\d+)", kopf)
                zeit = imaplib.Internaldate2tuple(kopf)
                if uid and zeit:
                    mails.append(lesen(int(uid.group(1)), time.strftime("%Y-%m-%d", zeit),
                                       rb"\\Sent" in kopf or rb"\Sent" in kopf, teil[1]))
        return neu_kennung, mails


# Abgleich ------------------------------------------------------------------
def firmenkern(firma: str) -> str:
    text = re.sub(rf"\b({RECHTSFORM})\b", " ", normal(firma))
    return " ".join(w for w in text.split() if w not in FUELLWORT)


class Beleg:
    """Eine Bewerbungsmail, vorbereitet für viele Vergleiche."""

    def __init__(self, zeile):
        self.datum, self.gesendet = zeile["datum"], bool(zeile["gesendet"])
        self.roh = f"{zeile['betreff']} {zeile['text']}".lower()
        self.kurz = f" {normal(zeile['betreff'])} "
        self.text = self.kurz + ("" if self.gesendet else normal(zeile["text"]) + " ")
        namen = re.sub(r"<[^>]*>", " ", zeile["gegenueber"])
        # Eigene Mails: Der Empfänger ist die Firma. Der Mailtext nennt auch frühere Arbeitgeber.
        self.kurz += normal(namen) + " "
        self.domains = [re.split(r"[-_]", teil) for adresse in
                        re.findall(r"@([\w.-]+)", zeile["gegenueber"].lower())
                        for teil in adresse.split(".")[:-1]]

    def firma(self, kern: str) -> bool:
        worte = kern.split()
        if not worte or (len(worte) == 1 and worte[0] in ALLERWELT):
            return False
        for d in self.domains:
            if sorted(d) == sorted(worte) or "".join(d) == "".join(worte):
                return True
            if "".join(d) == worte[0] and len(worte[0]) >= 4 and worte[0] not in ALLERWELT:
                return True
        if len(kern) < 4:
            return False
        if f" {kern} " in self.kurz:
            return True
        if len(worte) > 1:
            return f" {kern} " in self.text
        return bei_firma(kern, self.text)

    def titel(self, titel: str) -> bool:
        worte = {w for w in normal(re.sub(r"\([^)]*\)", " ", titel)).split()
                 if len(w) >= 4 and w not in TITELFUELLER}
        treffer = sum(f" {w} " in self.text or f" {w}in " in self.text for w in worte)
        return bool(worte) and treffer >= 0.7 * len(worte)


def bei_firma(kern: str, text: str) -> bool:
    """Ein einzelnes Wort zählt im Mailtext nur, wenn es erkennbar als Firma dasteht."""
    if f" {kern} " not in text:
        return False
    return bool(re.search(rf" bei (der |dem )?{re.escape(kern)} | {re.escape(kern)} ({RECHTSFORM}) ", text))


def pruefen(stelle, belege: list, heute: datetime) -> tuple:
    """(Hinweistext, sicher dieselbe Stelle?)"""
    kern, firma = firmenkern(stelle["firma"]), None
    ab = (heute - FRISCH).strftime("%Y-%m-%d")
    for b in belege:  # neueste zuerst
        tag = f"{b.datum[8:]}.{b.datum[5:7]}.{b.datum[:4]}"
        if (stelle["quelle"] == "Arbeitsagentur" and len(stelle["quelle_id"]) >= 10
                and stelle["quelle_id"].lower() in b.roh):
            return f"Beworben am {tag}", True
        if b.firma(kern):
            if b.datum >= ab and b.titel(stelle["titel"]):
                return f"Beworben am {tag}", True
            firma = firma or f"Firma: {tag}"
    return firma or "", False


ABSAGE = re.compile(r"\babsage|(leider|bedauer)[^.]{0,160}(nicht|absag|ander)|nicht (in die engere|ber(ü|ue)cksichtig)"
                    r"|anderweitig (besetzt|vergeben)|f(ü|ue)r (eine|einen) andere\w* (bewerb|kandidat)|unfortunately"
                    r"|not (be )?(moving|proceed)", re.I)
EINLADUNG = re.compile(r"einladung (zum|zu einem|zur)|laden (wir )?(sie|dich)[^.]{0,60}ein\b|vorstellungsgespr(ä|ae)ch"
                       r"|kennenlernen|termin(vorschlag|vereinbarung)|invite you|interview", re.I)


def mailart(z) -> str:
    """Gesendet, Absage, Einladung oder Antwort. Nur ein Hinweis nach Stichworten."""
    if z["gesendet"]:
        return "Gesendet"
    text = f"{z['betreff']}\n{z['text'][:2500]}"
    if ABSAGE.search(text):
        return "Absage"
    if EINLADUNG.search(z["betreff"]) or (EINLADUNG.search(text) and not BESTAETIGT.search(text)):
        return "Einladung"
    return "Bestätigung" if BESTAETIGT.search(text) else "Antwort"


def zugehoerig(mail, stellen: list) -> list:
    """Stellen, zu denen eine Mail passt, die mit passendem Titel zuerst."""
    b = Beleg(mail)
    passend = [s for s in stellen if b.firma(firmenkern(s["firma"]))]
    return sorted(passend, key=lambda s: not b.titel(s["titel"]))


def antworten_uebernehmen(speicher, neue: list) -> int:
    """Neue Einladung oder Absage: Status setzen, aber nur bei passender Firma und passendem Titel."""
    offen, anzahl = [s for s in speicher.alle() if s["status"] in ("beworben", "antwort")], 0
    for m in sorted(neue, key=lambda m: m.datum):
        if not m.bewerbung or m.gesendet:
            continue
        zeile = vars(m)
        status = {"Einladung": "antwort", "Absage": "absage"}.get(mailart(zeile))
        b = Beleg(zeile)
        passend = [s for s in offen if b.firma(firmenkern(s["firma"])) and b.titel(s["titel"])
                   and (s["beworben_am"] or "0") <= m.datum] if status else []
        if len(passend) == 1:
            speicher.status_setzen(passend[0]["id"], status, f"{mailart(zeile)} per Mail: {m.betreff[:80]}")
            anzahl += 1
    return anzahl


# Jobbörsen ----------------------------------------------------------------
# Indeed und StepStone haben keine Schnittstelle für Bewerber, bestätigen aber jede Bewerbung per Mail.
BESTAETIGUNG = ((r"^Bewerbung über Indeed: (?P<titel>.+)$", "Indeed"),
                (r"\bdeine Bewerbung als (?P<titel>.+) ist raus\b", "StepStone"),
                (r"\b(?:Bewerbung|application) (?:wurde |was sent )?(?:an|to) (?P<firma>.+?)(?: gesendet)?$", "LinkedIn"))
NEUES = re.compile(r"^(?:Neuigkeiten zu (?:Ihrer|deiner) Bewerbung von|An update on your application from) (?P<firma>.+)$")
STELLE = re.compile(r"Bewerbung (?:auf die Stelle )?als (?P<titel>.{4,140}?) bei ", re.S)
BOERSEN = {"indeed.com": "Indeed", "stepstone.de": "StepStone", "linkedin.com": "LinkedIn"}


def boersenmail(m) -> dict | None:
    """Was eine Mail von Indeed, StepStone oder LinkedIn über eine Bewerbung sagt."""
    adressen = re.findall(r"@([\w.-]+)>", m.gegenueber.lower())
    boerse = next((n for d, n in BOERSEN.items() if any(a == d or a.endswith("." + d) for a in adressen)), "")
    if not boerse or m.gesendet or not m.bewerbung:
        return None
    for muster, quelle in BESTAETIGUNG:
        t = re.search(muster, m.betreff, re.I)
        if t and quelle == boerse:
            werte = t.groupdict()
            return {"quelle": boerse, "neu": True, "titel": (werte.get("titel") or "Bewerbung über LinkedIn").strip(),
                    "firma": (werte.get("firma") or "").strip()}
    t = NEUES.search(m.betreff)
    if t:
        titel = STELLE.search(" ".join(m.text.split()))
        return {"quelle": boerse, "neu": False, "titel": titel.group("titel").strip() if titel else "", "firma": t.group("firma").strip()}
    return None


def _gleicher_titel(a: str, b: str) -> bool:
    return normal(kurztitel(a)) == normal(kurztitel(b))


def boersen_uebernehmen(speicher, mails: list) -> tuple:
    """Bewerbungen aus den Mails der Jobbörsen eintragen und ihren Stand nachführen. (eingetragen, geändert)"""
    neu = geaendert = 0
    for m in sorted(mails, key=lambda m: (m.datum, m.uid)):
        b = boersenmail(m)
        # Jede Mail zählt einmal, auch wenn das Postfach später neu gelesen wird
        erledigt = f"boerse:{m.datum}:{m.uid}"
        if not b or speicher.merker(erledigt):
            continue
        speicher.merken(erledigt, "ja")
        alle = speicher.alle()
        if b["neu"]:
            schluessel = f"{m.datum}-{m.uid}"
            passend = [s for s in alle if s["status"] in ("neu", "interessant") and _gleicher_titel(s["titel"], b["titel"])
                       and s["gefunden"][:10] <= m.datum]
            if len(passend) == 1:
                speicher.status_setzen(passend[0]["id"], "beworben", f"Beworben über {b['quelle']}", m.datum)
            else:
                speicher.anlegen(Stelle(b["quelle"], schluessel, b["titel"], b["firma"], datum=m.datum), 50, "Aus deiner Mail übernommen")
                id_ = next(s["id"] for s in speicher.alle() if s["quelle"] == b["quelle"] and s["quelle_id"] == schluessel)
                speicher.status_setzen(id_, "beworben", f"Beworben über {b['quelle']}", m.datum)
                speicher.gemeldet([id_])
            neu += 1
            continue
        offen = [s for s in alle if s["status"] in ("beworben", "antwort") and (s["beworben_am"] or "0") <= m.datum
                 and b["titel"] and _gleicher_titel(s["titel"], b["titel"])
                 and (not s["firma"] or firmenkern(s["firma"]) == firmenkern(b["firma"]))]
        if not offen:
            continue
        s = max(offen, key=lambda s: (bool(s["firma"]), s["beworben_am"]))
        if not s["firma"]:
            speicher.firma_setzen(s["id"], b["firma"])
        status = {"Einladung": "antwort", "Absage": "absage"}.get(mailart(vars(m)))
        if status and status != s["status"]:
            speicher.status_setzen(s["id"], status, f"{mailart(vars(m))} über {b['quelle']}: {m.betreff[:80]}")
            geaendert += 1
    return neu, geaendert


def abgleichen(speicher, gmail, melde=lambda t: None, heute=None) -> tuple:
    """Neue Mails holen, alle Stellen prüfen. Ergebnis: (Bewerbungsmails, neu erkannte Stellen)."""
    alt = speicher.merker("postfach")
    kennung, mails = gmail.neue(alt, speicher.mail_uids(), melde)
    speicher.mails_anlegen(mails, leeren=kennung != alt)
    speicher.merken("postfach", kennung)
    arten = Counter(mailart(vars(m)) for m in mails if m.bewerbung)
    melde(f"Postfach: {len(mails)} neue Mails geprüft, {sum(arten.values())} davon zu Bewerbungen"
          + (f" ({', '.join(f'{n} {a}' for a, n in arten.most_common())})" if arten else ""))
    eingetragen, geaendert = boersen_uebernehmen(speicher, mails)
    if eingetragen or geaendert:
        melde(f"Jobbörsen: {eingetragen} Bewerbungen aus Indeed, StepStone und LinkedIn eingetragen, {geaendert} mit neuem Stand")
    belege = [Beleg(z) for z in speicher.bewerbungsmails()]
    neu = 0
    for s in speicher.alle():
        if s["quelle"] in BOERSEN.values():
            continue
        hinweis, sicher = pruefen(s, belege, heute or datetime.now())
        if hinweis != s["bewerbung"]:
            neu += speicher.bewerbung_setzen(s, hinweis, sicher)
    if kennung == alt:  # nicht beim ersten Lesen, dann stünden dort alte Vorgänge
        anzahl = antworten_uebernehmen(speicher, mails)
        if anzahl:
            melde(f"Postfach: {anzahl} Stellen auf Einladung oder Absage gesetzt")
    melde(f"Postfach: {len(belege)} Bewerbungsmails, {neu} Stellen neu als beworben erkannt")
    return len(belege), neu
