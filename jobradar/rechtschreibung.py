"""Rechtschreibung mit dem freien deutschen Wörterbuch, dazu ein paar feste Regeln. Alles auf diesem PC."""
import re
import threading
from dataclasses import dataclass
from pathlib import Path

WORT = re.compile(r"[A-Za-zÄÖÜäöüßéèàç]+")
KLEIN = "abcdefghijklmnopqrstuvwxyzäöüß"
_sperre, _woerter = threading.Lock(), None


@dataclass
class Fund:
    ab: int
    laenge: int
    wort: str
    meldung: str


def _buch():
    global _woerter
    with _sperre:
        if _woerter is None:
            from spylls.hunspell import Dictionary
            _woerter = Dictionary.from_files(str(Path(__file__).parent / "woerter" / "de"))
    return _woerter


def richtig(wort: str) -> bool:
    buch = _buch()
    if buch.lookup(wort):
        return True
    for i in range(4, len(wort) - 3):  # Zusammensetzungen, die nicht im Wörterbuch stehen
        vorn, hinten = wort[:i], wort[i:]
        if hinten.islower() and buch.lookup(hinten.capitalize()) and (
                buch.lookup(vorn) or vorn.endswith("s") and buch.lookup(vorn[:-1])) and wort[0].isupper():
            return True
    return False


def pruefen(text: str, bekannt: str = "") -> list:
    """bekannt: Lebenslauf und Anzeige, deren Eigennamen und Fachwörter gelten als richtig."""
    kennt = {w.lower() for w in WORT.findall(bekannt)}
    funde = []
    for t in WORT.finditer(text):
        w = t.group(0)
        umfeld = text[max(0, t.start() - 1):t.end() + 1]
        if len(w) < 3 or w.isupper() or w.lower() in kennt or re.search(r"[\d@_/&]", umfeld) or re.search(
                r"\.\w|@", text[t.end():t.end() + 2]) or re.search(r"[A-ZÄÖÜ]", w[1:]):
            continue
        if not richtig(w):
            funde.append(Fund(t.start(), len(w), w, "unbekanntes Wort"))
    for muster, meldung in ((r"\b(\w+)[ \n]+\1\b", "doppeltes Wort"), (r"(?<=\S)  +(?=\S)", "zwei Leerzeichen"),
                            (r"\w+ [,;.!?](?=\s|$)", "Leerzeichen vor dem Satzzeichen"),
                            (r"[a-zäöüß],[A-Za-zÄÖÜäöüß]\w*", "Leerzeichen nach dem Komma fehlt"),
                            (r"(?<=[a-zäöüß]{3}[.!?] )[a-zäöü]\w+", "Satzanfang klein")):
        for t in re.finditer(muster, text):
            if meldung != "doppeltes Wort" or t.group(1).lower() not in ("die", "der", "das", "sie"):
                funde.append(Fund(t.start(), len(t.group(0)), t.group(0), meldung))
    sie, du = re.search(r"(?<![.!?:]\s)(?<!^)\b(Ihnen|Ihre[mnrs]?)\b", text), re.search(r"\b(du|dir|dich|deine?\w?|euch|eure?\w?)\b", text)
    if sie and du:
        spaeter = max(sie, du, key=lambda t: t.start())
        funde.append(Fund(spaeter.start(), len(spaeter.group(0)), spaeter.group(0), "Du und Sie gemischt"))
    return sorted(funde, key=lambda f: f.ab)


def vorschlaege(wort: str) -> list:
    """Wörter, die sich in einem Buchstaben unterscheiden."""
    gross, w = wort[0].isupper(), wort.lower()
    kandidaten = [w[:i] + w[i + 1] + w[i] + w[i + 2:] for i in range(len(w) - 1)]
    kandidaten += [w[:i] + w[i + 1:] for i in range(len(w))]
    kandidaten += [w[:i] + b + w[i:] for i in range(len(w) + 1) for b in KLEIN]
    kandidaten += [w[:i] + b + w[i + 1:] for i in range(len(w)) for b in KLEIN]
    ergebnis = []
    for k in dict.fromkeys(kandidaten):
        form = k.capitalize() if gross else k
        if len(k) > 1 and form != wort and not k.startswith("arsch") and _buch().lookup(form):
            ergebnis.append(form)
        if len(ergebnis) >= 6:
            break
    return ergebnis
