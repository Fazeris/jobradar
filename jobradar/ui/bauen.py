"""Dialog „Mappe bauen“: Inhalt, Aufbau und Aussehen für eine Stelle."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import CaptionLabel, CheckBox, MessageBoxBase, ScrollArea, StrongBodyLabel, SubtitleLabel

from .. import baukasten, blatt, mappe
from .stil import Marken, Teileliste, spalte, teile_eintraege, text, wahlfeld, zeile

ANREDE = (("auto", "Automatisch"), ("sie", "Sie"), ("du", "Du"))
DESIGN = tuple(blatt.DESIGNS.items())
FARBE = tuple((k, name) for k, (name, _) in blatt.FARBEN.items())
SCHRIFT = tuple(blatt.SCHRIFTEN.items())


def kuerzen(inhalt, laenge):
    return inhalt if len(inhalt) <= laenge else inhalt[:laenge - 1].rstrip() + "…"


def feld(titel, w):
    t = text(titel)
    t.setFixedWidth(118)
    return zeile(t, w, None)


class Bauen(MessageBoxBase):
    def __init__(self, fenster, s):
        super().__init__(fenster)
        self.kern, self.s = fenster.kern, dict(s)
        e = self.kern.e
        self.teile = Teileliste(teile_eintraege(e.teile))
        self.design, self.farbe, self.schrift = (wahlfeld(DESIGN, e.design), wahlfeld(FARBE, e.farbe), wahlfeld(SCHRIFT, e.schrift))
        erkannt = "Du" if baukasten.per_du(self.s, mappe.replace(e, anrede="auto")) else "Sie"
        self.anrede = wahlfeld((("auto", f"Wie die Anzeige: {erkannt}"), *ANREDE[1:]), e.anrede)
        self.wahl = baukasten.stationswahl(self.s, e)
        self.stationen = Teileliste([(z["kennung"], kuerzen(f"{z['zeitraum']}  {z['titel']}", 50), z["dabei"],
                                      " · ".join(t for t in (z["art"], kuerzen(z["firma"], 28), z["grund"]) if t)) for z in self.wahl], ordnen=False)
        self.schwerpunkt = wahlfeld((("", "Automatisch"), *((z["kennung"], f"{z['titel']}, {z['firma']}"[:46]) for z in self.wahl
                                                            if z["art"] not in ("Schule", "Prüfung"))), "", 300)
        self.zitat = CheckBox("Satz aus einem Zeugnis im Anschreiben")
        self.zitat.setChecked(e.zeugniszitat)
        self.nicht = Marken(e.nicht_erwaehnen, "Wort, Eingabetaste fügt hinzu")
        self.art = wahlfeld((("auto", "Passend zur Stelle"), ("fest", "Selbst auswählen")), "fest" if e.zeugnisse_fest else "auto")
        self.zeugnisse = Teileliste([(z, mappe.lesbar(Path(z).stem)[:60], Path(z).name not in e.zeugnisse_aus) for z in e.zeugnisse])
        self.zeugnisse.setVisible(e.zeugnisse_fest)
        self.art.currentIndexChanged.connect(lambda _: self.zeugnisse.setVisible(self.art.currentData() == "fest"))
        self.merken = CheckBox("Aufbau, Aussehen und Anrede als Standard merken")

        def block(titel, *teile):
            return spalte(text(titel, StrongBodyLabel), *teile, abstand=6)
        innen = QWidget()
        innen.setLayout(spalte(
            zeile((block("Was hinein soll, von oben nach unten", self.teile), 1),
                  (block("Aussehen", feld("Design", self.design), feld("Farbe", self.farbe), feld("Schrift", self.schrift),
                         feld("Anrede", self.anrede)), 1), abstand=24),
            block("Stationen im Lebenslauf", text("Vorausgewählt ist, was zur Stelle passt. Abgewählte kommen auch im Anschreiben "
                                                  "nicht vor.", CaptionLabel, still=True, umbruch=True), self.stationen),
            block("Anschreiben", feld("Zuerst nennen", self.schwerpunkt), self.zitat, text("Nicht erwähnen", CaptionLabel, still=True),
                  self.nicht),
            block("Zeugnisse", feld("Auswahl", self.art), self.zeugnisse), None, abstand=18, rand=(0, 0, 14, 0)))
        rolle = ScrollArea()
        rolle.setWidget(innen)
        rolle.setWidgetResizable(True)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolle.enableTransparentBackground()
        rolle.setMinimumHeight(min(560, max(360, fenster.height() - 280)))
        self.viewLayout.addWidget(text("Mappe bauen", SubtitleLabel))
        self.viewLayout.addWidget(text(f"{s['titel']}, {s['firma']}", still=True, umbruch=True))
        self.viewLayout.addWidget(rolle, 1)
        self.viewLayout.addWidget(self.merken)
        self.hinweis = text("", CaptionLabel, umbruch=True)
        self.viewLayout.addWidget(self.hinweis)
        self.hinweis.hide()
        self.widget.setMinimumWidth(min(820, fenster.width() - 60))
        self.yesButton.setText("Bauen")
        self.cancelButton.setText("Abbrechen")

    def validate(self) -> bool:
        fehler = "" if self.teile.an() else "Mindestens ein Teil muss in die Mappe."
        if not any(z[2] for z in self.stationen.eintraege):
            fehler = "Mindestens eine Station muss im Lebenslauf bleiben."
        self.hinweis.setText(fehler)
        self.hinweis.setVisible(bool(fehler))
        return not fehler

    def aenderung(self) -> dict:
        """Einstellungen nur für diese Mappe, bei „merken“ zusätzlich als Standard."""
        aussehen = {"teile": self.teile.an(), "design": self.design.currentData(), "farbe": self.farbe.currentData(),
                    "schrift": self.schrift.currentData(), "anrede": self.anrede.currentData(), "zeugniszitat": self.zitat.isChecked()}
        if self.merken.isChecked():
            for k, w in aussehen.items():
                setattr(self.kern.e, k, w)
            self.kern.sichern()
        an = set(self.stationen.an())
        stationen = dict(self.kern.e.stationen)
        for z in self.wahl:
            if (z["kennung"] in an) != z["dabei"]:
                stationen[z["kennung"]] = "immer" if z["kennung"] in an else "nie"
        neu = {**aussehen, "stationen": stationen, "schwerpunkt": self.schwerpunkt.currentData(), "nicht_erwaehnen": list(self.nicht.liste)}
        if self.art.currentData() == "fest":
            alle = [z[0] for z in self.zeugnisse.eintraege]
            neu |= {"zeugnisse_fest": True, "zeugnisse": alle,
                    "zeugnisse_aus": [Path(z).name for z in alle if z not in self.zeugnisse.an()]}
        else:
            neu["zeugnisse_fest"] = False
        return neu
