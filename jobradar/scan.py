"""Ein kompletter Durchlauf: suchen, Doppelte aussortieren, bewerten."""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .bewertung import KiFehler, ausgeschlossen, stichwortnote
from .einstellungen import schluessel_lesen
from .ki import Gemini
from .postfach import Gmail, PostfachFehler, abgleichen
from .quellen import (Adzuna, Arbeitnow, Arbeitsagentur, Jobicy, Oberfrankenjobs, QuellenFehler,
                      Remotely, Remotive, ortslage)

ERSTER_ZEITRAUM = 14  # Tage


@dataclass
class Ergebnis:
    neu: int = 0
    melden: list = field(default_factory=list)
    fehler: list = field(default_factory=list)
    erreicht: int = 0


QUELLEN = ("Arbeitsagentur", "oberfrankenJOBS", "Arbeitnow", "remotely.de", "Remotive", "Jobicy", "Adzuna")


def alle_quellen(e) -> list:
    quellen = [Arbeitsagentur(), Oberfrankenjobs(), Arbeitnow()]
    if e.remote:
        quellen += [Remotely(), Remotive(), Jobicy()]
    app_id, app_key = schluessel_lesen("adzuna_id"), schluessel_lesen("adzuna_key")
    if app_id and app_key:
        quellen.append(Adzuna(app_id, app_key))
    return [q for q in quellen if q.name not in e.quellen_aus]


def zeitraum(speicher, quelle: str, jetzt: datetime) -> int:
    """Tage seit dem letzten erfolgreichen Lauf dieser Quelle, damit nach Pausen nichts fehlt."""
    zuletzt = speicher.merker(f"erfolg:{quelle}")
    if not zuletzt:
        return ERSTER_ZEITRAUM
    return max(2, min(60, (jetzt - datetime.fromisoformat(zuletzt)).days + 2))


def faellig(speicher, e, jetzt: datetime) -> bool:
    naechster = speicher.merker("naechster_scan")
    return bool(e.suchbegriffe) and (not naechster or jetzt >= datetime.fromisoformat(naechster))


def _ergaenzt(quelle, s) -> bool:
    try:
        quelle.ergaenzen(s)
        return True
    except QuellenFehler:
        return False


@dataclass
class Lieferung:
    treffer: int = 0
    aussortiert: int = 0
    dauer: float = 0
    stellen: list = field(default_factory=list)
    gesehen: list = field(default_factory=list)
    fehler: str = ""
    vollstaendig: bool = True


def _lesen(quelle, e, speicher, tage: int, zentrum) -> Lieferung:
    """Läuft je Quelle in einem eigenen Thread, geschrieben wird erst danach."""
    beginn = time.monotonic()
    erg = _sammeln(quelle, e, speicher, tage, zentrum)
    erg.dauer = time.monotonic() - beginn
    return erg


def _sammeln(quelle, e, speicher, tage: int, zentrum) -> Lieferung:
    gefunden = quelle.suchen(e, tage)
    neu = [s for s in gefunden if not ausgeschlossen(s, e) and not speicher.bekannt(s)]
    erg = Lieferung(treffer=len(gefunden), aussortiert=sum(bool(ausgeschlossen(s, e)) for s in gefunden))
    if not getattr(quelle, "einzeln", False):
        if hasattr(quelle, "ergaenzen"):
            with ThreadPoolExecutor(4) as pool:
                fehlt = list(pool.map(lambda s: _ergaenzt(quelle, s), neu)).count(False)
            if fehlt:
                erg.fehler = f"{fehlt} Stellen ohne Beschreibung"
        erg.stellen = neu
        return erg

    if len(neu) > quelle.hoechstens:
        erg.vollstaendig = False
        erg.fehler = f"{len(neu) - quelle.hoechstens} weitere Anzeigen folgen beim nächsten Lauf"
    fehler_in_folge = 0
    for s in neu[:quelle.hoechstens]:
        try:
            quelle.ergaenzen(s)
        except QuellenFehler as f:
            if f.code in (404, 410):  # Anzeige inzwischen gelöscht
                erg.gesehen.append(s.quelle_id)
                continue
            erg.vollstaendig, fehler_in_folge = False, fehler_in_folge + 1
            erg.fehler = f"Anzeigen nicht ladbar: {f}"
            if fehler_in_folge == 3:
                break
            continue
        fehler_in_folge = 0
        erg.gesehen.append(s.quelle_id)
        if quelle.passt(s, e, zentrum) and not ausgeschlossen(s, e):
            erg.stellen.append(s)
    return erg


def _zentrum(e, speicher, quellen):
    if not e.ort or not any(getattr(q, "braucht_ort", False) for q in quellen):
        return None
    name = f"lage:{e.ort}"
    if not speicher.merker(name):
        lage = ortslage(e.ort)
        if lage is None:
            raise QuellenFehler(f"Ort „{e.ort}“ nicht gefunden")
        speicher.merken(name, f"{lage[0]},{lage[1]}")
    return tuple(float(x) for x in speicher.merker(name).split(","))


def scannen(e, speicher, melde=lambda text: None, quellen=None, ki=None,
            gmail=None) -> Ergebnis:
    jetzt, erg = datetime.now(), Ergebnis()
    if speicher.merker("suchkennung") != e.suchkennung():
        speicher.neue_suche(e.suchkennung())
    quellen = alle_quellen(e) if quellen is None else quellen
    try:
        zentrum = _zentrum(e, speicher, quellen)
    except QuellenFehler as f:
        # Ohne Lage kein Umkreis: diese Quellen auslassen statt Stellen von überall zu melden.
        erg.fehler.append(f"Umkreis nicht bestimmbar: {f}")
        quellen = [q for q in quellen if not getattr(q, "braucht_ort", False)]
        zentrum = None
    melde(f"Suche mit {len(e.suchbegriffe)} Begriffen, {e.ort or 'ganz Deutschland'}"
          + (f" und {e.umkreis} km" if e.ort else "") + (", dazu Homeoffice bundesweit" if e.remote else ""))
    melde("Durchsucht werden: " + ", ".join(f"{q.name} (letzte {zeitraum(speicher, q.name, jetzt)} Tage)" for q in quellen))
    with ThreadPoolExecutor(max(1, len(quellen))) as pool:
        laeufe = {pool.submit(_lesen, q, e, speicher, zeitraum(speicher, q.name, jetzt), zentrum): q
                  for q in quellen}
        for lauf in as_completed(laeufe):
            name = laeufe[lauf].name
            try:
                lieferung = lauf.result()
            except QuellenFehler as f:
                erg.fehler.append(f"{name}: {f}")
                speicher.merken(f"stand:{name}", f"{jetzt:%d.%m. %H:%M}: Fehler, {f}")
                continue
            except (KeyError, TypeError, AttributeError, ValueError) as f:
                erg.fehler.append(f"{name}: Format geändert ({type(f).__name__})")
                continue
            if lieferung.fehler:
                erg.fehler.append(f"{name}: {lieferung.fehler}")
            neu = sum(speicher.anlegen(s, *stichwortnote(s, e)) for s in lieferung.stellen)
            speicher.gesehen(name, lieferung.gesehen)
            erg.neu += neu
            erg.erreicht += 1
            if lieferung.vollstaendig:
                speicher.merken(f"erfolg:{name}", jetzt.isoformat())
            stand = (f"{lieferung.treffer} Treffer, {neu} neu, {lieferung.aussortiert} durch deine Ausschlüsse weg, "
                     f"{lieferung.dauer:.0f} s")
            speicher.merken(f"stand:{name}", f"{jetzt:%d.%m. %H:%M}: {stand}")
            melde(f"{name}: {stand}")
            for s in sorted((s for s in lieferung.stellen), key=lambda s: -stichwortnote(s, e)[0])[:3]:
                melde(f"    {stichwortnote(s, e)[0]}  {s.titel[:70]}, {s.firma[:40]}")

    # Vor der KI und der Meldung: Für erledigte Stellen braucht es beides nicht mehr.
    if gmail is None and e.mail_adresse and schluessel_lesen("gmail"):
        gmail = Gmail(e.mail_adresse, schluessel_lesen("gmail"))
    if gmail:
        try:
            abgleichen(speicher, gmail, melde)
        except PostfachFehler as f:
            erg.fehler.append(f"Postfach: {f}")

    if e.ki_aktiv and ki is None:
        schluessel = schluessel_lesen("gemini")
        if schluessel:
            ki = Gemini(schluessel)
        else:
            erg.fehler.append("KI-Bewertung: kein Gemini-Schlüssel eingetragen")
    if e.ki_aktiv and ki:
        offen = speicher.ohne_ki(e.ki_limit)
        for nr, zeile in enumerate(offen, 1):
            melde(f"Gemini bewertet {nr} von {len(offen)}")
            try:
                urteil = ki.bewerten(zeile, e)
            except KiFehler as f:
                erg.fehler.append(f"KI-Bewertung abgebrochen: {f}")
                break
            speicher.ki_setzen(zeile["id"], urteil.note, urteil.grund)

    # Quelle nicht erreichbar (zum Beispiel WLAN noch nicht da): früher noch einmal versuchen.
    pause = timedelta(hours=e.intervall_stunden) if erg.erreicht else timedelta(minutes=30)
    speicher.merken("naechster_scan", (jetzt + pause).isoformat())
    if erg.erreicht:
        speicher.merken("letzter_scan", jetzt.isoformat())
    erg.melden = [dict(z) for z in speicher.zu_melden(e.mindestnote)]
    speicher.gemeldet([z["id"] for z in erg.melden])
    return erg
