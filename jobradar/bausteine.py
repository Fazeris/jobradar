"""Farben und eigene Bedienelemente der Oberfläche."""
import sys
import tkinter as tk

import customtkinter as ctk

# Jeweils (hell, dunkel)
GRUND = ("#f4f6f8", "#14181f")
FLAECHE = ("#ffffff", "#1d232c")
RAND = ("#dfe4ea", "#2c3440")
TEXT = ("#16213a", "#e8ecf1")
LEISE = ("#667085", "#98a2b3")
AKZENT = ("#0f766e", "#14978c")
AKZENT_DUNKEL = ("#0b5d57", "#0f766e")
GEWAEHLT = ("#e3f3f1", "#173a38")
LEISTE = ("#16213a", "#0e1219")
ROT = ("#b42318", "#f97066")
SCHRIFTART = "Segoe UI" if sys.platform == "win32" else None


def schrift(groesse=13, fett=False):
    return ctk.CTkFont(family=SCHRIFTART, size=groesse, weight="bold" if fett else "normal")


def farbe(paar) -> str:
    return paar[1] if ctk.get_appearance_mode() == "Dark" else paar[0]


def notenfarbe(note: int) -> tuple:
    if note >= 75:
        return ("#0f766e", "#14978c")
    return ("#b7791f", "#c98a2b") if note >= 50 else ("#98a2b3", "#667085")


def karte(eltern, **k):
    return ctk.CTkFrame(eltern, fg_color=FLAECHE, border_color=RAND, border_width=1, corner_radius=10, **k)


def knopf(eltern, text, befehl, haupt=False, **k):
    if haupt:
        stil = {"fg_color": AKZENT, "hover_color": AKZENT_DUNKEL, "text_color": "#ffffff"}
    else:
        stil = {"fg_color": FLAECHE, "hover_color": GEWAEHLT, "text_color": TEXT, "border_width": 1,
                "border_color": RAND}
    return ctk.CTkButton(eltern, text=text, command=befehl, height=34, corner_radius=8,
                         font=schrift(13, haupt), **{**stil, **k})


def text(eltern, inhalt="", groesse=13, fett=False, leise=False, **k):
    return ctk.CTkLabel(eltern, text=inhalt, font=schrift(groesse, fett), justify="left", anchor="w",
                        text_color=k.pop("text_color", LEISE if leise else TEXT), **k)


def eingabe(eltern, var, breite=300, **k):
    return ctk.CTkEntry(eltern, textvariable=var, width=breite, height=34, corner_radius=8, border_width=1,
                        border_color=RAND, fg_color=GRUND, text_color=TEXT, font=schrift(), **k)


def haken(eltern, inhalt, var):
    return ctk.CTkCheckBox(eltern, text=inhalt, variable=var, font=schrift(), text_color=TEXT, fg_color=AKZENT,
                           hover_color=AKZENT_DUNKEL, border_color=LEISE, border_width=2, checkbox_width=20,
                           checkbox_height=20, corner_radius=5)


def wahl(eltern, var, werte, befehl=None, breite=150):
    return ctk.CTkOptionMenu(eltern, variable=var, values=list(werte), command=befehl, width=breite, height=34,
                             corner_radius=8, font=schrift(), dropdown_font=schrift(), fg_color=FLAECHE,
                             button_color=FLAECHE, button_hover_color=GEWAEHLT, text_color=TEXT,
                             dropdown_fg_color=FLAECHE, dropdown_text_color=TEXT, dropdown_hover_color=GEWAEHLT)


def reihe(eltern, var, werte, befehl=None):
    return ctk.CTkSegmentedButton(eltern, variable=var, values=list(werte), command=befehl, font=schrift(),
                                  height=34, corner_radius=8, fg_color=RAND, unselected_color=RAND,
                                  unselected_hover_color=GEWAEHLT, text_color=TEXT,
                                  selected_color=("#8fd3cb", "#0f766e"), selected_hover_color=("#8fd3cb", "#0f766e"))


def textfeld(eltern, hoehe=120, **k):
    return ctk.CTkTextbox(eltern, height=hoehe, corner_radius=8, border_width=1, border_color=RAND,
                          fg_color=GRUND, text_color=TEXT, font=schrift(), wrap="word", **k)


class Liste(tk.Canvas):
    """Stellen als Karten. Gezeichnet wird nur, was sichtbar ist, deshalb auch bei 1000 schnell."""

    def __init__(self, eltern, gewaehlt, geoeffnet):
        super().__init__(eltern, highlightthickness=0, bd=0, takefocus=1)
        self.zeilen, self.auswahl, self.unter, self.stand = [], None, None, None
        self.gewaehlt = gewaehlt
        self.faktor = ctk.ScalingTracker.get_window_scaling(eltern)
        self.hoehe = int(82 * self.faktor)
        self.leiste = ctk.CTkScrollbar(eltern, command=self.yview, fg_color="transparent")
        self.configure(yscrollcommand=self._gescrollt)
        for ereignis in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self.bind(ereignis, lambda _: self.zeichnen())
        self.bind("<Button-1>", self._klick)
        self.bind("<Double-1>", lambda _: geoeffnet())
        self.bind("<Return>", lambda _: geoeffnet())
        self.bind("<Up>", lambda _: self._weiter(-1))
        self.bind("<Down>", lambda _: self._weiter(1))
        self.bind("<Motion>", lambda ev: self._schweben(self._nummer(ev)))
        self.bind("<Leave>", lambda _: self._schweben(None))
        self.bind("<MouseWheel>", lambda ev: self._rad(-1 if ev.delta > 0 else 1))
        self.bind("<Button-4>", lambda _: self._rad(-1))
        self.bind("<Button-5>", lambda _: self._rad(1))

    def setzen(self, zeilen, auswahl):
        self.zeilen, self.auswahl = zeilen, auswahl
        self.configure(scrollregion=(0, 0, 1, max(1, len(zeilen) * self.hoehe)), yscrollincrement=self.hoehe // 2)
        self.zeichnen()

    def _gescrollt(self, von, bis):
        self.leiste.set(von, bis)
        if (von, bis) != self.stand:  # Tk meldet auch ohne Änderung, sonst Endlosschleife
            self.stand = (von, bis)
            self.zeichnen()

    def _rad(self, schritt):
        if len(self.zeilen) * self.hoehe > self.winfo_height():
            self.yview_scroll(schritt * 2, "units")

    def _nummer(self, ev):
        nr = int(self.canvasy(ev.y) // self.hoehe)
        return nr if 0 <= nr < len(self.zeilen) else None

    def _schweben(self, nr):
        if nr != self.unter:
            self.unter = nr
            self.zeichnen()

    def _klick(self, ev):
        self.focus_set()
        nr = self._nummer(ev)
        if nr is not None:
            self.waehlen(nr)

    def _weiter(self, schritt):
        nummern = [i for i, z in enumerate(self.zeilen) if z["id"] == self.auswahl]
        nr = min(len(self.zeilen) - 1, max(0, nummern[0] + schritt)) if nummern else 0
        if self.zeilen:
            oben, unten = nr * self.hoehe, (nr + 1) * self.hoehe
            if oben < self.canvasy(0):
                self.yview_moveto(oben / (len(self.zeilen) * self.hoehe))
            elif unten > self.canvasy(self.winfo_height()):
                self.yview_moveto((unten - self.winfo_height()) / (len(self.zeilen) * self.hoehe))
            self.waehlen(nr)
        return "break"

    def waehlen(self, nr):
        self.auswahl = self.zeilen[nr]["id"]
        self.zeichnen()
        self.gewaehlt()

    def _kuerzen(self, inhalt, schriftart, breite):
        if schriftart.measure(inhalt) <= breite:
            return inhalt
        links, rechts = 0, len(inhalt)
        while links < rechts:
            mitte = (links + rechts + 1) // 2
            if schriftart.measure(inhalt[:mitte] + "…") <= breite:
                links = mitte
            else:
                rechts = mitte - 1
        return inhalt[:links].rstrip() + "…"

    def zeichnen(self):
        self.delete("all")
        if self["bg"] != farbe(GRUND):
            self.configure(bg=farbe(GRUND))
        f, breite, h = self.faktor, self.winfo_width(), self.hoehe
        if not hasattr(self, "s_titel"):
            from tkinter.font import Font
            art = {"family": SCHRIFTART} if SCHRIFTART else {}
            self.s_titel = Font(self, size=-int(14 * f), weight="bold", **art)
            self.s_klein = Font(self, size=-int(12 * f), **art)
            self.s_note = Font(self, size=-int(15 * f), weight="bold", **art)
        if not self.zeilen:
            self.create_text(breite / 2, 90 * f, text="Keine Stellen in dieser Ansicht", fill=farbe(LEISE),
                             font=self.s_klein)
            return
        erste = max(0, int(self.canvasy(0) // h))
        for nr in range(erste, min(len(self.zeilen), erste + self.winfo_height() // h + 2)):
            z, y = self.zeilen[nr], nr * h
            aktiv = z["id"] == self.auswahl
            grund = GEWAEHLT if aktiv else FLAECHE
            rand = AKZENT if aktiv or nr == self.unter else RAND
            self._rund(2, y + 3, breite - 4, y + h - 5, 9 * f, fill=farbe(grund), outline=farbe(rand))
            x, m = 14 * f, y + h / 2
            self._rund(x, m - 19 * f, x + 40 * f, m + 19 * f, 9 * f, fill=farbe(notenfarbe(z["note"])), outline="")
            self.create_text(x + 20 * f, m, text=str(z["note"]), fill="#ffffff", font=self.s_note)
            x += 54 * f
            platz = breite - x - 16 * f
            ort = z["ort"] or ("Remote" if z["remote"] else "")
            self.create_text(x, y + 20 * f, anchor="w", fill=farbe(TEXT), font=self.s_titel,
                             text=self._kuerzen(z["titel"], self.s_titel, platz))
            self.create_text(x, y + 39 * f, anchor="w", fill=farbe(TEXT), font=self.s_klein,
                             text=self._kuerzen(" · ".join(t for t in (z["firma"], ort) if t), self.s_klein, platz))
            datum = ".".join(reversed(z["datum"][:10].split("-"))) if z["datum"] else ""
            merkmale = [z["status"].capitalize() if z["status"] != "neu" else "",
                        "Firma schon angeschrieben" if z["bewerbung"].startswith("Firma") else "",
                        "Mappe fertig" if z["mappe"] else ""]
            merkmal = " · ".join(t for t in merkmale if t)
            self.create_text(x, y + 58 * f, anchor="w", fill=farbe(LEISE), font=self.s_klein,
                             text=self._kuerzen(" · ".join(t for t in (datum, z["quelle"]) if t), self.s_klein, platz))
            if merkmal:
                self.create_text(breite - 16 * f, y + 58 * f, anchor="e", fill=farbe(AKZENT), font=self.s_klein,
                                 text=merkmal)

    def _rund(self, x1, y1, x2, y2, r, **k):
        punkte = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
                  x1, y2 - r, x1, y1 + r, x1, y1]
        return self.create_polygon(punkte, smooth=True, **k)
