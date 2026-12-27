"""Bewerbung per Mail: über Gmail senden, als Entwurf ablegen oder ans Mailprogramm geben."""
import imaplib
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from .mappe import dateiname
from .modell import normal

MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
UNGEEIGNET = re.compile(r"datenschutz|privacy|noreply|no-reply|impressum|abuse|presse|webmaster|support@", re.I)
GEEIGNET = re.compile(r"bewerb|karriere|career|job|personal|hr@|recruit|talent", re.I)


class VersandFehler(Exception):
    pass


def adressen(text: str) -> list:
    """Alle Mailadressen, auch in der Schreibweise „name (at) firma (punkt) de“."""
    text = re.sub(r"\s*[(\[{]\s*(?:at|ät)\s*[)\]}]\s*", "@", text or "", flags=re.I)
    text = re.sub(r"\\u003[ce]", " ", text, flags=re.I)  # Zeichen aus eingebettetem JSON
    text = re.sub(r"(?<=\w)\s*[(\[{]\s*(?:dot|punkt)\s*[)\]}]\s*(?=\w)", ".", text, flags=re.I)
    return [m for m in dict.fromkeys(MAIL.findall(text)) if not re.search(r"\.(?:png|jpe?g|gif|svg|webp|js|css)$", m, re.I)]


def adresse_finden(text: str) -> str:
    """Bewerbungsadresse aus der Anzeige, die passendste zuerst."""
    funde = [m for m in adressen(text) if not UNGEEIGNET.search(m)]
    return next((m for m in funde if GEEIGNET.search(m)), funde[0] if funde else "")


def betreff(titel: str, name: str) -> str:
    return f"Bewerbung als {titel} – {name}"


def _gruss(anrede: str, e) -> str:
    gruss = "Viele Grüße" if normal(anrede).startswith(("hallo", "hi ", "liebe")) else "Mit freundlichen Grüßen"
    kontakt = "\n".join(z for z in (e.name, e.telefon, e.mail) if z)
    return f"{gruss}\n{kontakt}"


def bewerbungstext(titel: str, anrede: str, e) -> str:
    anrede = anrede or "Sehr geehrte Damen und Herren,"
    du = normal(anrede).startswith(("hallo", "hi ", "liebe"))
    return (f"{anrede}\n\nanbei {'schicke ich euch' if du else 'sende ich Ihnen'} meine Bewerbung für die Stelle „{titel}“. "
            "Anschreiben, Lebenslauf und Zeugnisse sind in einer PDF zusammengefasst.\n\n"
            f"Bei Fragen {'erreicht ihr' if du else 'erreichen Sie'} mich per Mail oder Telefon.\n\n{_gruss(anrede, e)}")


def nachfasstext(titel: str, beworben_am: str, anrede: str, e) -> str:
    anrede = anrede or "Sehr geehrte Damen und Herren,"
    du = normal(anrede).startswith(("hallo", "hi ", "liebe"))
    am = f" am {beworben_am[8:10]}.{beworben_am[5:7]}.{beworben_am[:4]}" if len(beworben_am) >= 10 else ""
    return (f"{anrede}\n\nich habe mich{am} auf die Stelle „{titel}“ beworben und möchte nach dem Stand fragen. "
            f"Die Stelle interessiert mich weiterhin. {'Könnt ihr' if du else 'Können Sie'} mir sagen, "
            f"wann ich mit einer Rückmeldung rechnen kann?\n\n{_gruss(anrede, e)}")


def nachricht(e, an: str, titel: str, text: str, anhang=None) -> EmailMessage:
    an = an.strip()
    if not MAIL.fullmatch(an):
        raise VersandFehler("Die Empfängeradresse ist unvollständig")
    if not titel.strip() or not text.strip():
        raise VersandFehler("Betreff und Nachricht dürfen nicht leer sein")
    von = e.mail_adresse or e.mail
    if not MAIL.fullmatch(von.strip()):
        raise VersandFehler("Deine eigene Mailadresse fehlt in den Einstellungen")
    n = EmailMessage()
    n["From"], n["To"], n["Subject"] = formataddr((e.name, von.strip())), an, " ".join(titel.split())
    n["Message-ID"] = make_msgid(domain=von.strip().split("@")[1])
    if e.mail and e.mail.strip().lower() != von.strip().lower():
        n["Reply-To"] = e.mail.strip()
    n.set_content(text.strip() + "\n")
    if anhang:
        try:
            inhalt = Path(anhang).read_bytes()
        except OSError:
            raise VersandFehler("Die PDF der Mappe ist nicht mehr da") from None
        if len(inhalt) > 18_000_000:
            raise VersandFehler("Die PDF ist zu groß für eine Mail")
        n.add_attachment(inhalt, maintype="application", subtype="pdf", filename=f"Bewerbung_{dateiname(e.name)}.pdf")
    return n


def _angemeldet(verbindung, adresse, passwort):
    if not adresse or not passwort:
        raise VersandFehler("Zuerst in den Einstellungen Gmail verbinden")
    verbindung.login(adresse.strip(), "".join(passwort.split()))


ABGELEHNT = "Gmail lehnt die Anmeldung ab. Es muss ein App-Passwort sein, nicht das normale Google-Passwort"


def senden(adresse: str, passwort: str, n: EmailMessage) -> None:
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60, context=ssl.create_default_context()) as s:
            _angemeldet(s, adresse, passwort)
            try:
                s.send_message(n)
            except smtplib.SMTPRecipientsRefused:
                raise VersandFehler("Die Empfängeradresse wurde abgelehnt, nichts verschickt") from None
            except (smtplib.SMTPServerDisconnected, OSError):
                raise VersandFehler("Verbindung beim Senden abgebrochen. Bitte in Gmail unter „Gesendet“ nachsehen, "
                                    "bevor du es noch einmal versuchst") from None
    except smtplib.SMTPAuthenticationError:
        raise VersandFehler(ABGELEHNT) from None
    except smtplib.SMTPException as f:
        raise VersandFehler(f"Gmail hat die Mail nicht angenommen ({type(f).__name__})") from None
    except OSError:
        raise VersandFehler("Gmail nicht erreichbar, nichts verschickt") from None


def als_entwurf(adresse: str, passwort: str, n: EmailMessage) -> None:
    try:
        with imaplib.IMAP4_SSL("imap.gmail.com", timeout=60) as im:
            try:
                _angemeldet(im, adresse, passwort)
            except imaplib.IMAP4.error:
                raise VersandFehler(ABGELEHNT) from None
            ordner = next((t.group(1).decode("ascii") for t in (
                re.match(rb'\([^)]*\\Drafts[^)]*\) (?:"[^"]*"|NIL) (.+)$', z or b"") for z in im.list()[1]) if t), None)
            if not ordner:
                raise VersandFehler("Der Ordner „Entwürfe“ ist in Gmail für IMAP ausgeblendet")
            if im.append(ordner, r"(\Draft)", imaplib.Time2Internaldate(time.time()), n.as_bytes())[0] != "OK":
                raise VersandFehler("Gmail hat den Entwurf nicht angenommen")
    except (OSError, imaplib.IMAP4.error):
        raise VersandFehler("Verbindung zu Gmail abgebrochen") from None


def als_datei(n: EmailMessage, ziel: Path) -> Path:
    """Öffnet sich in Outlook als bearbeitbare neue Mail."""
    n["X-Unsent"] = "1"
    ziel.write_bytes(n.as_bytes())
    return ziel
