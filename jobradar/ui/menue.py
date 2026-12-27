"""Rechtsklick-Menü für Stellen, überall gleich."""
from urllib.parse import quote_plus

from PySide6.QtGui import QKeySequence
from qfluentwidgets import Action, FluentIcon, RoundMenu

from .stil import STATUS, STATUSBILD, adresse_oeffnen, kopieren


def stellenmenue(fenster, ids: list) -> RoundMenu:
    kern = fenster.kern
    stellen = [s for s in (kern.speicher.eine(i) for i in ids) if s]
    m = RoundMenu(parent=fenster)
    if not stellen:
        return m
    s, mehrere = stellen[0], len(stellen) > 1

    def dazu(menue, bild, titel, tun, kurz="", an=True):
        a = Action(bild, titel, triggered=lambda *_: tun())
        a.setEnabled(an)
        if kurz:
            a.setShortcut(QKeySequence(kurz))
        menue.addAction(a)

    if not mehrere:
        dazu(m, FluentIcon.LINK, "Im Browser öffnen", lambda: fenster.anzeige(s["id"]), "Ctrl+B", bool(s["url"]))
        dazu(m, FluentIcon.UPDATE, "Noch online? Mailadresse suchen", lambda: fenster.neu_pruefen(s["id"]))
        m.addSeparator()
    if s["mappe"] and not mehrere:
        dazu(m, FluentIcon.DOCUMENT, "Mappe ansehen", lambda: fenster.mappe_zeigen(s["id"]))
        dazu(m, FluentIcon.SYNC, "Mappe neu bauen", lambda: fenster.mappe_bauen([s["id"]]), "Ctrl+M")
    else:
        dazu(m, FluentIcon.ADD_TO, f"{len(stellen)} Mappen bauen" if mehrere else "Mappe bauen",
             lambda: fenster.mappe_bauen([z["id"] for z in stellen]), "Ctrl+M")
    if not mehrere:
        dazu(m, FluentIcon.SEND, "Per Mail bewerben", lambda: fenster.versenden(s["id"]), "Ctrl+Return")
        if s["status"] == "beworben":
            dazu(m, FluentIcon.HISTORY, "Nachfassen", lambda: fenster.versenden(s["id"], nachfassen=True))
    m.addSeparator()
    unter = RoundMenu("Status setzen", fenster)
    unter.setIcon(FluentIcon.TAG)
    for k, name in STATUS.items():
        dazu(unter, STATUSBILD[k], name, lambda k=k: fenster.status([z["id"] for z in stellen], k),
             an=mehrere or s["status"] != k)
    m.addMenu(unter)
    if not mehrere:
        kopie = RoundMenu("Kopieren", fenster)
        kopie.setIcon(FluentIcon.COPY)
        dazu(kopie, FluentIcon.LINK, "Link", lambda: kopieren(s["url"]), an=bool(s["url"]))
        dazu(kopie, FluentIcon.FONT, "Titel und Firma", lambda: kopieren(f"{s['titel']}, {s['firma']}, {s['ort']}"))
        dazu(kopie, FluentIcon.DOCUMENT, "Ganze Anzeige",
             lambda: kopieren(f"{s['titel']}\n{s['firma']}, {s['ort']}\n{s['url']}\n\n{s['beschreibung']}"))
        m.addMenu(kopie)
        firma = RoundMenu(f"Firma: {s['firma'][:34]}" if s["firma"] else "Firma unbekannt", fenster)
        firma.setIcon(FluentIcon.PEOPLE)
        such = "https://www.google.com/"
        dazu(firma, FluentIcon.SEARCH, "Bei Google suchen",
             lambda: adresse_oeffnen(f"{such}search?q={quote_plus(s['firma'] + ' ' + s['ort'])}"))
        dazu(firma, FluentIcon.GLOBE, "Auf der Karte zeigen",
             lambda: adresse_oeffnen(f"{such}maps/search/{quote_plus(s['firma'] + ' ' + s['ort'])}"))
        dazu(firma, FluentIcon.FILTER, "Alle Stellen dieser Firma", lambda: fenster.stellen_suchen(s["firma"]))
        dazu(firma, FluentIcon.HEART, "Als Wunschfirma merken", lambda: fenster.firma_merken(s["firma"], True))
        dazu(firma, FluentIcon.REMOVE_FROM, "Firma nie mehr zeigen", lambda: fenster.firma_merken(s["firma"], False))
        if s["firma"]:
            m.addMenu(firma)
    m.addSeparator()
    if all(z["status"] == "ausgeblendet" for z in stellen):
        dazu(m, FluentIcon.VIEW, "Zurückholen", lambda: fenster.status([z["id"] for z in stellen], "neu"))
    else:
        dazu(m, FluentIcon.DELETE, "Verwerfen", lambda: fenster.status([z["id"] for z in stellen], "ausgeblendet"), "Del")
    return m
