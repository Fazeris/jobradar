"""Auswahl und Reihenfolge der Liste, ohne Oberfläche."""
from datetime import date

from .bewertung import monatsgehalt
from .modell import Stelle, normal

SORTIERUNG = ("Relevanz", "Neueste", "Note", "Gehalt", "Firma", "Ort", "Titel", "Status", "Quelle", "Älteste")
FOLGE = ("antwort", "beworben", "interessant", "neu", "absage", "ausgeblendet")
ERLEDIGT = {"beworben": -60, "antwort": -60, "absage": -80, "interessant": 10}


def alter(z, heute: date) -> int:
    try:
        return max(0, (heute - date.fromisoformat((z["datum"] or z["gefunden"])[:10])).days)
    except ValueError:
        return 0


def relevanz(z, heute: date) -> float:
    """Note, abzüglich Alter. Schon Erledigtes rutscht nach unten, Vorgemerktes nach oben."""
    punkte = z["note"] - min(20, max(0, alter(z, heute) - 7) / 2) + ERLEDIGT.get(z["status"], 0)
    return punkte - (10 if z["bewerbung"].startswith("Firma") else 0)


def sortiert(zeilen: list, nach: str, heute: date) -> list:
    schluessel = {
        "Neueste": lambda z: (z["datum"] or z["gefunden"][:10], z["note"]),
        "Note": lambda z: (z["note"], z["gefunden"]),
        "Gehalt": lambda z: (monatsgehalt(z["gehalt"]), z["note"]),
        "Firma": lambda z: (not z["firma"], normal(z["firma"]), -z["note"]),
        "Ort": lambda z: (not z["ort"], normal(z["ort"]), -z["note"]),
        "Titel": lambda z: (normal(z["titel"]), -z["note"]),
        "Quelle": lambda z: (normal(z["quelle"]), -z["note"]),
        "Status": lambda z: (FOLGE.index(z["status"]), -z["note"]),
        "Älteste": lambda z: (z["datum"] or z["gefunden"][:10], -z["note"]),
    }.get(nach, lambda z: (relevanz(z, heute), z["gefunden"]))
    return sorted(zeilen, key=schluessel, reverse=nach not in ("Firma", "Ort", "Titel", "Quelle", "Status", "Älteste"))


def auswahl(zeilen: list, e, suche: str, heute: date) -> list:
    worte = normal(suche).split()
    treffer = []
    for z in zeilen:
        if e.hoechstalter and z["status"] == "neu" and alter(z, heute) > e.hoechstalter:
            continue
        if e.firmen_verbergen and z["status"] == "neu" and z["bewerbung"]:
            continue
        text = normal(f"{z['titel']} {z['firma']} {z['ort']}")
        if all(w in text for w in worte):
            treffer.append(z)
    return sortiert(treffer, e.sortierung, heute)[:1000]


def als_stelle(z) -> Stelle:
    return Stelle(z["quelle"], z["quelle_id"], z["titel"], z["firma"], z["ort"], z["url"], z["beschreibung"],
                  z["datum"], z["gehalt"], bool(z["remote"]), bool(z["fern"]))
