"""Ein kompletter Durchlauf: suchen, Doppelte aussortieren, bewerten."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .bewertung import Ki, KiFehler, ausgeschlossen, stichwortnote
from .einstellungen import schluessel_lesen
from .quellen import Adzuna, Arbeitnow, Arbeitsagentur, QuellenFehler

ERSTER_ZEITRAUM = 14  # Tage


@dataclass
class Ergebnis:
    neu: int = 0
    melden: list = field(default_factory=list)
    fehler: list = field(default_factory=list)
    erreicht: int = 0


def alle_quellen() -> list:
    quellen = [Arbeitsagentur(), Arbeitnow()]
    app_id, app_key = schluessel_lesen("adzuna_id"), schluessel_lesen("adzuna_key")
    if app_id and app_key:
        quellen.append(Adzuna(app_id, app_key))
    return quellen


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


def scannen(e, speicher, melde=lambda text: None, quellen=None, ki=None) -> Ergebnis:
    jetzt, erg = datetime.now(), Ergebnis()
    if speicher.merker("suchkennung") != e.suchkennung():
        for q in ("Arbeitsagentur", "Arbeitnow", "Adzuna"):
            speicher.merken(f"erfolg:{q}", "")
        speicher.merken("suchkennung", e.suchkennung())
    for quelle in quellen if quellen is not None else alle_quellen():
        melde(f"{quelle.name} wird durchsucht")
        try:
            stellen = quelle.suchen(e, zeitraum(speicher, quelle.name, jetzt))
        except QuellenFehler as f:
            erg.fehler.append(f"{quelle.name}: {f}")
            continue
        except (KeyError, TypeError, AttributeError, ValueError) as f:
            erg.fehler.append(f"{quelle.name}: Format geändert ({type(f).__name__})")
            continue
        neu = [s for s in stellen if not ausgeschlossen(s, e) and not speicher.bekannt(s)]
        ohne_text = 0
        if hasattr(quelle, "ergaenzen"):
            with ThreadPoolExecutor(4) as pool:
                ohne_text = list(pool.map(lambda s: _ergaenzt(quelle, s), neu)).count(False)
        for s in neu:
            erg.neu += speicher.anlegen(s, *stichwortnote(s, e))
        if ohne_text:
            erg.fehler.append(f"{quelle.name}: {ohne_text} Stellen ohne Beschreibung")
        erg.erreicht += 1
        speicher.merken(f"erfolg:{quelle.name}", jetzt.isoformat())
        melde(f"{quelle.name}: {len(stellen)} Treffer, {len(neu)} noch nicht bekannt")

    if e.ki_aktiv and ki is None:
        schluessel = schluessel_lesen("anthropic")
        if schluessel:
            ki = Ki(schluessel, e.ki_modell)
        else:
            erg.fehler.append("KI-Bewertung: kein Claude-Schlüssel eingetragen")
    if e.ki_aktiv and ki:
        offen = speicher.ohne_ki(e.ki_limit)
        for nr, zeile in enumerate(offen, 1):
            melde(f"Claude bewertet {nr} von {len(offen)}")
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
