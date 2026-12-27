"""Fenster, Symbol in der Taskleiste und Zeitplan."""
import os
import queue
import shutil
import sys
import threading
import tkinter as tk
import webbrowser
import zipfile
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import BAU, ansicht, autostart, mappe, scan
from .bausteine import (AKZENT, FLAECHE, GRUND, LEISTE, RAND, ROT, Liste, eingabe, haken, karte, knopf,
                        notenfarbe, reihe, schrift, text, textfeld, wahl)
from .bewertung import Ki, KiFehler, stichwortnote
from .einstellungen import (MODELLE, Einstellungen, datenordner, schluessel_lesen, schluessel_setzen)
from .postfach import Gmail, PostfachFehler, abgleichen
from .profil import VORLAGEN, kontakt, pdf_text, vorschlag
from .speicher import STATUS, Speicher

ZEITEN = (("vz", "Vollzeit"), ("tz", "Teilzeit"), ("mj", "Minijob"))
ARTEN = (("arbeit", "Arbeitsstellen"), ("ausbildung", "Ausbildung und duales Studium"))
SEITEN = ("Stellen", "Profil", "Suche", "Unterlagen", "Zugänge", "Protokoll")
AUSSEHEN = {"System": "system", "Hell": "light", "Dunkel": "dark"}
MODELLNAMEN = dict(zip(("Opus (beste Texte)", "Sonnet (halber Preis)", "Haiku (am billigsten)"), MODELLE))


def zeilen(feld) -> list:
    return list(dict.fromkeys(z.strip() for z in feld.get("1.0", "end").splitlines() if z.strip()))


def fuellen(feld, inhalt: str) -> None:
    feld.delete("1.0", "end")
    feld.insert("1.0", inhalt)


def zeitpunkt(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d.%m. %H:%M") if iso else "noch nie"


def datei_oeffnen(pfad) -> None:
    if sys.platform == "win32":
        os.startfile(pfad)
    else:
        webbrowser.open(Path(pfad).as_uri())


def mappenordner() -> Path:
    dokumente = Path.home() / "Documents"
    return (dokumente if dokumente.is_dir() else Path.home()) / "Jobradar Bewerbungen"


class App:
    def __init__(self, hintergrund: bool = False, mit_symbol: bool = True):
        self.ordner = datenordner()
        self.e = Einstellungen.laden(self.ordner)
        self.speicher = Speicher(self.ordner / "jobradar.db")
        self.post = queue.Queue()  # Aufträge aus anderen Threads an die Oberfläche
        self.laeuft = self.baut = False
        self.symbol = None

        ctk.set_appearance_mode(AUSSEHEN.get(self.e.aussehen, "system"))
        self.root = ctk.CTk(fg_color=GRUND)
        self.root.title("Jobradar")
        self.root.geometry("1240x780")
        self.root.minsize(1020, 640)
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)
        self._leiste()
        self.seiten = {name: ctk.CTkFrame(self.root, fg_color="transparent") for name in SEITEN}
        for name, bauen in zip(SEITEN, (self._stellen, self._profil, self._suche, self._unterlagen,
                                        self._zugaenge, self._protokoll)):
            bauen(self.seiten[name])

        if mit_symbol:
            self._symbol_starten()
        self.root.protocol("WM_DELETE_WINDOW", self._schliessen)
        if hintergrund and self.symbol:
            self.root.withdraw()
        self.auffrischen()
        self.seite("Stellen" if self.e.suchbegriffe else "Profil")
        self.root.after(200, self._post_lesen)
        self.root.after(5000, self._zeitplan)

    # Aufbau ---------------------------------------------------------------
    def _leiste(self):
        f = ctk.CTkFrame(self.root, fg_color=LEISTE, corner_radius=0, width=210)
        f.grid(row=0, column=0, sticky="ns")
        f.grid_propagate(False)
        f.pack_propagate(False)
        text(f, "Jobradar", 21, True, text_color="#ffffff").pack(anchor="w", padx=22, pady=(24, 0))
        text(f, f"Version {BAU}" if BAU else "Entwicklung", 12, text_color="#a9b4c9").pack(
            anchor="w", padx=22, pady=(0, 14))
        self.reiter = {}
        for name in SEITEN:
            b = ctk.CTkButton(f, text=name, anchor="w", height=38, corner_radius=8, font=schrift(14),
                              fg_color="transparent", hover_color="#27345a", text_color="#cfd6e4",
                              command=lambda n=name: self.seite(n))
            b.pack(fill="x", padx=12, pady=2)
            self.reiter[name] = b
        self.fuss = ctk.CTkLabel(f, text="", font=schrift(12), text_color="#a9b4c9", justify="left", anchor="w",
                                 wraplength=176)
        self.fuss.pack(side="bottom", fill="x", padx=18, pady=(8, 18))
        self.knopf = knopf(f, "Jetzt suchen", self.scan_starten, haupt=True)
        self.knopf.pack(side="bottom", fill="x", padx=14)

    def seite(self, name: str):
        for n, f in self.seiten.items():
            if n == name:
                f.grid(row=0, column=1, sticky="nsew", padx=22, pady=20)
            else:
                f.grid_forget()
            self.reiter[n].configure(fg_color="#27345a" if n == name else "transparent",
                                     text_color="#ffffff" if n == name else "#cfd6e4")

    def _kopf(self, f, titel, hinweis, speichern=True):
        oben = ctk.CTkFrame(f, fg_color="transparent")
        oben.pack(fill="x", pady=(0, 14))
        if speichern:
            knopf(oben, "Speichern", self.speichern, haupt=True, width=120).pack(side="right")
        text(oben, titel, 22, True).pack(anchor="w")
        text(oben, hinweis, leise=True).pack(anchor="w")

    def _rolle(self, f):
        rolle = ctk.CTkScrollableFrame(f, fg_color="transparent")
        rolle.pack(fill="both", expand=True)
        return rolle

    def _abschnitt(self, eltern, titel, hinweis=""):
        k = karte(eltern)
        k.pack(fill="x", pady=(0, 14), padx=(0, 8))
        innen = ctk.CTkFrame(k, fg_color="transparent")
        innen.pack(fill="x", padx=18, pady=16)
        text(innen, titel, 15, True).pack(anchor="w")
        if hinweis:
            text(innen, hinweis, 12, leise=True, wraplength=820).pack(anchor="w", pady=(0, 4))
        return innen

    def _zeile(self, eltern, beschriftung):
        z = ctk.CTkFrame(eltern, fg_color="transparent")
        z.pack(fill="x", pady=4)
        text(z, beschriftung, width=210).pack(side="left")
        return z

    def _stellen(self, f):
        oben = ctk.CTkFrame(f, fg_color="transparent")
        oben.pack(fill="x", pady=(0, 12))
        self.zaehler = text(oben, "", 22, True)
        self.zaehler.pack(side="left")
        self.v_suche = tk.StringVar()
        self.v_filter = tk.StringVar(value="Alle")
        self.v_sortierung = tk.StringVar(value=self.e.sortierung)
        self.nur_passend = tk.BooleanVar(value=True)
        wahl(oben, self.v_sortierung, ansicht.SORTIERUNG, self._sortieren, 125).pack(side="right")
        text(oben, "Sortieren", leise=True).pack(side="right", padx=(14, 6))
        wahl(oben, self.v_filter, ["Alle", *[s.capitalize() for s in STATUS]], lambda _: self.auffrischen(),
             135).pack(side="right")
        haken(oben, "nur ab Mindestnote", self.nur_passend).pack(side="right", padx=14)
        self.nur_passend.trace_add("write", lambda *_: self.auffrischen())

        teile = ctk.CTkFrame(f, fg_color="transparent")
        teile.pack(fill="both", expand=True)
        teile.grid_rowconfigure(0, weight=1)
        teile.grid_columnconfigure(0, weight=5, uniform="t")
        teile.grid_columnconfigure(1, weight=6, uniform="t")
        links = ctk.CTkFrame(teile, fg_color="transparent")
        links.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        links.grid_rowconfigure(1, weight=1)
        links.grid_columnconfigure(0, weight=1)
        suchzeile = ctk.CTkFrame(links, fg_color="transparent")
        suchzeile.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        text(suchzeile, "Filtern", leise=True).pack(side="left", padx=(2, 8))
        eingabe(suchzeile, self.v_suche).pack(side="left", fill="x", expand=True)
        self.v_suche.trace_add("write", lambda *_: self.auffrischen())
        self.liste = Liste(links, self._zeigen, self._oeffnen)
        self.liste.grid(row=1, column=0, sticky="nsew")
        self.liste.leiste.grid(row=1, column=1, sticky="ns")

        rechts = karte(teile)
        rechts.grid(row=0, column=1, sticky="nsew")
        innen = ctk.CTkFrame(rechts, fg_color="transparent")
        innen.pack(fill="both", expand=True, padx=20, pady=18)
        self.d_kopf = ctk.CTkFrame(innen, fg_color="transparent")
        self.d_kopf.pack(fill="x")
        self.d_note = ctk.CTkLabel(self.d_kopf, text="", width=54, height=46, corner_radius=10, text_color="#ffffff",
                                   font=schrift(20, True))
        self.d_note.pack(side="left", anchor="n", padx=(0, 14))
        spalte = ctk.CTkFrame(self.d_kopf, fg_color="transparent")
        spalte.pack(side="left", fill="x", expand=True)
        self.d_titel = text(spalte, "", 17, True, wraplength=400)
        self.d_titel.pack(anchor="w")
        self.d_meta = text(spalte, "", leise=True, wraplength=400)
        self.d_meta.pack(anchor="w")
        self.d_hinweis = text(innen, "", 12, text_color=AKZENT, wraplength=470)
        self.d_knoepfe = ctk.CTkFrame(innen, fg_color="transparent")
        self.d_bauen = knopf(self.d_knoepfe, "Mappe bauen", self.mappe_starten, haupt=True, width=130)
        self.d_bauen.pack(side="left")
        self.d_ansehen = knopf(self.d_knoepfe, "Mappe ansehen", self._mappe_ansehen, width=130)
        knopf(self.d_knoepfe, "Anzeige öffnen", self._oeffnen, width=130).pack(side="left", padx=8)
        self.v_status = tk.StringVar(value="Neu")
        wahl(self.d_knoepfe, self.v_status, [s.capitalize() for s in STATUS],
             lambda s: self._status(s.lower()), 135).pack(side="left")
        self.d_stand = text(innen, "", 12, leise=True, wraplength=470)
        self.detail = textfeld(innen)
        self.detail.configure(fg_color="transparent", border_width=0, state="disabled")
        self.detail.pack(side="bottom", fill="both", expand=True, pady=(8, 0))

    def _profil(self, f):
        self._kopf(f, "Profil", "Daraus entstehen Suche, Note und Anschreiben.")
        leiste = ctk.CTkFrame(f, fg_color="transparent")
        leiste.pack(fill="x", pady=(0, 12))
        knopf(leiste, "Lebenslauf und LinkedIn-PDF einlesen", self._einlesen, width=270).pack(side="left")
        text(leiste, "Suchbegriffe aus Vorlage", leise=True).pack(side="left", padx=(24, 8))
        self.v_vorlage = tk.StringVar(value="auswählen")
        wahl(leiste, self.v_vorlage, VORLAGEN, self._vorlage, 190).pack(side="left")
        raster = ctk.CTkFrame(f, fg_color="transparent")
        raster.pack(fill="both", expand=True)
        raster.grid_rowconfigure(0, weight=1)
        felder = []
        for spalte, (titel, hinweis, breite) in enumerate((
                ("Suchbegriffe", "Ein Beruf je Zeile", 3), ("Kenntnisse", "Eine je Zeile, erhöht die Note", 3),
                ("Profiltext", "Aus den PDFs, für Claude", 5))):
            raster.grid_columnconfigure(spalte, weight=breite, uniform="p")
            k = karte(raster)
            k.grid(row=0, column=spalte, sticky="nsew", padx=(0, 12 if spalte < 2 else 0))
            text(k, titel, 15, True).pack(anchor="w", padx=16, pady=(12, 0))
            text(k, hinweis, 12, leise=True).pack(anchor="w", padx=16)
            feld = textfeld(k)
            feld.pack(fill="both", expand=True, padx=14, pady=(4, 14))
            felder.append(feld)
        self.f_begriffe, self.f_kenntnisse, self.f_profil = felder
        fuellen(self.f_begriffe, "\n".join(self.e.suchbegriffe))
        fuellen(self.f_kenntnisse, "\n".join(self.e.kenntnisse))
        fuellen(self.f_profil, self.e.profiltext)

    def _suche(self, f):
        e = self.e
        self._kopf(f, "Suche", "Was gesucht wird und was dir wichtig ist.")
        f = self._rolle(f)
        a = self._abschnitt(f, "Wo und was")
        self.v_ort, self.v_umkreis = tk.StringVar(value=e.ort), tk.StringVar(value=str(e.umkreis))
        z = self._zeile(a, "Ort (leer = ganz Deutschland)")
        eingabe(z, self.v_ort, 200).pack(side="left")
        text(z, "Umkreis in km").pack(side="left", padx=(20, 8))
        eingabe(z, self.v_umkreis, 70).pack(side="left")
        self.v_arten = {k: tk.BooleanVar(value=k in e.angebote) for k, _ in ARTEN}
        z = self._zeile(a, "Art der Stelle")
        for k, t in ARTEN:
            haken(z, t, self.v_arten[k]).pack(side="left", padx=(0, 18))
        self.v_zeiten = {k: tk.BooleanVar(value=k in e.arbeitszeit) for k, _ in ZEITEN}
        z = self._zeile(a, "Arbeitszeit (nichts = alles)")
        for k, t in ZEITEN:
            haken(z, t, self.v_zeiten[k]).pack(side="left", padx=(0, 18))
        self.v_remote, self.v_zeitarbeit = tk.BooleanVar(value=e.remote), tk.BooleanVar(value=e.zeitarbeit)
        z = self._zeile(a, "Außerdem")
        haken(z, "Remote-Stellen bundesweit", self.v_remote).pack(side="left", padx=(0, 18))
        haken(z, "Zeitarbeit einbeziehen", self.v_zeitarbeit).pack(side="left")

        a = self._abschnitt(f, "Was dir wichtig ist", "Verschiebt die Note nach oben oder unten.")
        self.v_homeoffice = tk.StringVar(value=e.homeoffice.capitalize())
        reihe(self._zeile(a, "Homeoffice"), self.v_homeoffice, ("Egal", "Lieber", "Unbedingt")).pack(side="left")
        self.v_gehalt = tk.StringVar(value=str(e.mindestgehalt or ""))
        z = self._zeile(a, "Mindestgehalt brutto im Monat")
        eingabe(z, self.v_gehalt, 90).pack(side="left")
        text(z, "€, leer = egal. Zählt nur, wenn die Anzeige ein Gehalt nennt.", 12, leise=True).pack(side="left", padx=8)
        self.v_oeffentlich = tk.BooleanVar(value=e.oeffentlich)
        haken(self._zeile(a, "Arbeitgeber"), "Öffentlichen Dienst bevorzugen", self.v_oeffentlich).pack(side="left")
        zwei = ctk.CTkFrame(a, fg_color="transparent")
        zwei.pack(fill="x", pady=(6, 0))
        felder = []
        for titel, inhalt in (("Wunschfirmen, eine je Zeile", "\n".join(e.wunschfirmen)),
                              ("Ausschließen, Wörter in Titel oder Firma", "\n".join(e.ausschluss)),
                              ("Weitere Wünsche in eigenen Worten, für Claude", e.wuensche)):
            s = ctk.CTkFrame(zwei, fg_color="transparent")
            s.pack(side="left", fill="both", expand=True, padx=(0, 10))
            text(s, titel, 12, leise=True).pack(anchor="w")
            feld = textfeld(s, 100, width=120)
            feld.pack(fill="both", expand=True)
            fuellen(feld, inhalt)
            felder.append(feld)
        self.f_firmen, self.f_ausschluss, self.f_wuensche = felder

        a = self._abschnitt(f, "Anzeigen und melden")
        self.v_note, self.v_intervall = tk.StringVar(value=str(e.mindestnote)), tk.StringVar(value=str(e.intervall_stunden))
        self.v_alter = tk.StringVar(value=str(e.hoechstalter or ""))
        z = self._zeile(a, "Melden ab Note")
        eingabe(z, self.v_note, 70).pack(side="left")
        text(z, "Suche alle ... Stunden").pack(side="left", padx=(20, 8))
        eingabe(z, self.v_intervall, 70).pack(side="left")
        z = self._zeile(a, "Älter als ... Tage verbergen")
        eingabe(z, self.v_alter, 70).pack(side="left")
        text(z, "leer = alle zeigen", 12, leise=True).pack(side="left", padx=8)
        self.v_verbergen = tk.BooleanVar(value=e.firmen_verbergen)
        haken(self._zeile(a, "Schon beworben"), "Neue Stellen dieser Firmen verbergen", self.v_verbergen).pack(side="left")
        self.v_autostart = tk.BooleanVar(value=autostart.aktiv())
        h = haken(self._zeile(a, "Programmstart"), "Mit Windows starten", self.v_autostart)
        h.configure(state="normal" if autostart.moeglich() else "disabled")
        h.pack(side="left")
        self.v_aussehen = tk.StringVar(value=e.aussehen)
        reihe(self._zeile(a, "Aussehen"), self.v_aussehen, AUSSEHEN, self._aussehen).pack(side="left")

    def _unterlagen(self, f):
        e = self.e
        self._kopf(f, "Unterlagen", "Damit baut Jobradar deine Bewerbungsmappen.")
        f = self._rolle(f)
        a = self._abschnitt(f, "Absender")
        self.v_person = {}
        for name, t in (("name", "Name"), ("strasse", "Straße und Nummer"), ("plz_ort", "PLZ und Ort"),
                        ("telefon", "Telefon"), ("mail", "E-Mail")):
            self.v_person[name] = tk.StringVar(value=getattr(e, name))
            eingabe(self._zeile(a, t), self.v_person[name], 340).pack(side="left")
        a = self._abschnitt(f, "Dateien", "Jobradar legt sich eigene Kopien an, die Originale bleiben, wo sie sind.")
        z = self._zeile(a, "Alles auf einmal")
        knopf(z, "ZIP einlesen", self._paket, haupt=True, width=130).pack(side="left")
        text(z, "Lebenslauf, Zeugnisse und Unterschrift, erkannt am Dateinamen", 12, leise=True).pack(side="left", padx=10)
        self.d_unterlagen = {}
        for name, t in (("lebenslauf", "Lebenslauf (PDF)"), ("zeugnisse", "Zeugnisse (PDFs)"),
                        ("unterschrift", "Unterschrift (Bild, freiwillig)")):
            z = self._zeile(a, t)
            knopf(z, "Auswählen", lambda n=name: self._datei_waehlen(n), width=100).pack(side="left", anchor="n")
            knopf(z, "Leeren", lambda n=name: self._unterlage_setzen(n, []), width=80).pack(
                side="left", padx=8, anchor="n")
            self.d_unterlagen[name] = text(z, "", 12, leise=True, wraplength=430)
            self.d_unterlagen[name].pack(side="left", padx=6)
        self._unterlagen_zeigen()
        self.v_cv = tk.BooleanVar(value=e.lebenslauf_neu)
        haken(self._zeile(a, "Lebenslauf"), "Für jede Stelle passend ordnen und neu gestalten, sonst eigene PDF beilegen",
              self.v_cv).pack(side="left")
        a = self._abschnitt(f, "Angaben fürs Anschreiben", "Zum Beispiel „Verfügbar ab sofort in Vollzeit.“ Sätze zu "
                            "Beginn und Arbeitszeit kommen wörtlich ins Anschreiben. Alles andere hier beachtet nur Claude.")
        self.f_angaben = textfeld(a, 110)
        self.f_angaben.pack(fill="x", pady=(6, 0))
        fuellen(self.f_angaben, e.angaben)

    def _zugaenge(self, f):
        e = self.e
        self._kopf(f, "Zugänge", "Alles freiwillig, die Suche läuft auch ohne. Schlüssel liegen in der "
                   "Windows-Anmeldeinformationsverwaltung.")
        f = self._rolle(f)
        self.v_schluessel = {}

        def geheim(eltern, name, t):
            self.v_schluessel[name] = tk.StringVar(value=schluessel_lesen(name))
            eingabe(self._zeile(eltern, t), self.v_schluessel[name], 380, show="•").pack(side="left")

        a = self._abschnitt(f, "Gmail: schon beworben?", "Jobradar sucht in deinen Mails nach Bewerbungen und markiert "
                            "die Stellen. Es liest nur, und nichts davon verlässt den PC.")
        self.v_mail = tk.StringVar(value=e.mail_adresse)
        eingabe(self._zeile(a, "Gmail-Adresse"), self.v_mail, 380).pack(side="left")
        geheim(a, "gmail", "App-Passwort")
        z = self._zeile(a, "")
        knopf(z, "App-Passwort holen", lambda: webbrowser.open("https://myaccount.google.com/apppasswords"),
              width=150).pack(side="left")
        self.knopf_post = knopf(z, "Speichern und Postfach prüfen", self.postfach_starten, width=220)
        self.knopf_post.pack(side="left", padx=8)
        self.post_stand = text(a, "", 12, text_color=AKZENT, wraplength=760)
        self.post_stand.pack(anchor="w")

        a = self._abschnitt(f, "Claude: freier formulierte Texte", "Mappen baut Jobradar auch ohne. Mit Schlüssel schreibt "
                            "Claude sie freier. Abgerechnet wird nach Verbrauch, Lebenslauf und Anzeige gehen an Anthropic.")
        geheim(a, "anthropic", "Claude-API-Schlüssel")
        self.v_modell = tk.StringVar(value=next((n for n, m in MODELLNAMEN.items() if m == e.ki_modell),
                                                next(iter(MODELLNAMEN))))
        z = self._zeile(a, "Modell")
        wahl(z, self.v_modell, MODELLNAMEN, breite=210).pack(side="left")
        knopf(z, "Schlüssel holen", lambda: webbrowser.open("https://platform.claude.com/"), width=130).pack(
            side="left", padx=8)
        self.v_kimappe = tk.BooleanVar(value=e.ki_mappe)
        haken(self._zeile(a, "Mappen"), "Von Claude schreiben lassen, wenn ein Schlüssel da ist", self.v_kimappe).pack(side="left")
        self.v_ki, self.v_limit = tk.BooleanVar(value=e.ki_aktiv), tk.StringVar(value=str(e.ki_limit))
        z = self._zeile(a, "Noten")
        haken(z, "Neue Stellen von Claude bewerten lassen, höchstens", self.v_ki).pack(side="left")
        eingabe(z, self.v_limit, 60).pack(side="left", padx=8)
        text(z, "je Suche").pack(side="left")

        a = self._abschnitt(f, "Adzuna: eine Jobbörse mehr", "Kostenloser Schlüssel nach Registrierung.")
        geheim(a, "adzuna_id", "App-ID")
        geheim(a, "adzuna_key", "App-Key")
        knopf(self._zeile(a, ""), "Schlüssel holen", lambda: webbrowser.open("https://developer.adzuna.com/"),
              width=130).pack(side="left")

    def _protokoll(self, f):
        self._kopf(f, "Protokoll", "Was zuletzt passiert ist.", speichern=False)
        self.protokoll = textfeld(f)
        self.protokoll.configure(state="disabled", fg_color=FLAECHE)
        self.protokoll.pack(fill="both", expand=True)

    # Profil und Unterlagen ------------------------------------------------
    def _einlesen(self):
        dateien = filedialog.askopenfilenames(title="PDFs wählen", filetypes=[("PDF", "*.pdf")])
        if dateien:
            self._profil_aus(dateien)

    def _profil_aus(self, dateien):
        try:
            inhalt = "\n\n".join(pdf_text(d) for d in dateien)
        except Exception as f:  # pypdf wirft je nach defekter Datei sehr verschiedene Fehler
            messagebox.showerror("Jobradar", f"PDF nicht lesbar: {f}")
            return
        fuellen(self.f_profil, inhalt)
        self._vorschlag_eintragen(*vorschlag(inhalt))
        for name, wert in kontakt(inhalt).items():
            if not self.v_person[name].get().strip():
                self.v_person[name].set(wert)
        if len(dateien) == 1 and not self.e.lebenslauf:
            self._unterlage_setzen("lebenslauf", dateien)
        schluessel = self.v_schluessel["anthropic"].get().strip()
        if self.v_ki.get() and schluessel:
            self.melden("Claude liest den Lebenslauf")
            threading.Thread(target=self._ki_profil, daemon=True,
                             args=(schluessel, MODELLNAMEN[self.v_modell.get()], inhalt)).start()

    def _ki_profil(self, schluessel, modell, inhalt):
        try:
            v = Ki(schluessel, modell).profil(inhalt)
        except KiFehler as f:
            self.post.put(lambda f=str(f): self.melden(f"Profil: {f}"))
            return
        self.post.put(lambda: self._vorschlag_eintragen(v.suchbegriffe, v.kenntnisse))

    def _vorschlag_eintragen(self, begriffe, kenntnisse):
        for feld, neu in ((self.f_begriffe, begriffe), (self.f_kenntnisse, kenntnisse)):
            fuellen(feld, "\n".join(dict.fromkeys([*zeilen(feld), *neu])))
        self.melden("Vorschläge eingetragen, bitte prüfen und speichern")

    def _vorlage(self, name):
        self.v_vorlage.set("auswählen")
        if name == "IT-Ausbildung":
            self.v_arten["ausbildung"].set(True)
        self._vorschlag_eintragen(VORLAGEN[name], [])

    def _paket(self):
        datei = filedialog.askopenfilename(title="ZIP wählen", filetypes=[("ZIP", "*.zip")])
        if datei:
            self.paket_einlesen(datei)

    def paket_einlesen(self, datei):
        try:
            with zipfile.ZipFile(datei) as z:
                if sum(i.file_size for i in z.infolist()) > 200_000_000:
                    raise ValueError("Das ZIP ist zu groß")
                wahl = mappe.paket_sortieren(z.namelist())
                inhalte = {k: [(Path(n).name, z.read(n)) for n in namen] for k, namen in wahl.items()}
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as f:
            messagebox.showerror("Jobradar", f"ZIP nicht lesbar: {f}")
            return
        for name, teile in inhalte.items():
            if teile:
                self._unterlage_ablegen(name, teile)
        if self.e.lebenslauf and inhalte["lebenslauf"]:
            self._profil_aus([self.e.lebenslauf])
        self.melden(f"Eingelesen: {len(inhalte['lebenslauf'])} Lebenslauf, {len(inhalte['zeugnisse'])} Zeugnisse, "
                    f"{len(inhalte['unterschrift'])} Unterschrift. Bitte prüfen und speichern.")

    def _datei_waehlen(self, name):
        arten = [("Bild", "*.png *.jpg *.jpeg")] if name == "unterschrift" else [("PDF", "*.pdf")]
        if name == "zeugnisse":
            dateien = filedialog.askopenfilenames(title="Zeugnisse wählen", filetypes=arten)
        else:
            dateien = [d for d in (filedialog.askopenfilename(title="Datei wählen", filetypes=arten),) if d]
        if dateien:
            self._unterlage_setzen(name, dateien)

    def _unterlage_setzen(self, name, dateien):
        try:
            inhalte = [(Path(d).name, Path(d).read_bytes()) for d in dateien]
        except OSError as f:
            messagebox.showerror("Jobradar", f"Datei nicht lesbar: {f}")
            return
        self._unterlage_ablegen(name, inhalte)

    def _unterlage_ablegen(self, name, inhalte):
        ziel = self.ordner / "unterlagen" / name
        try:
            shutil.rmtree(ziel, ignore_errors=True)
            ziel.mkdir(parents=True, exist_ok=True)
            for dateiname, inhalt in inhalte:
                (ziel / dateiname).write_bytes(inhalt)
            pfade = [str(ziel / n) for n, _ in inhalte]
            setattr(self.e, name, pfade if name == "zeugnisse" else (pfade or [""])[0])
            self.e.speichern(self.ordner)
        except OSError as f:
            messagebox.showerror("Jobradar", f"Datei nicht übernommen: {f}")
        self._unterlagen_zeigen()

    def _unterlagen_zeigen(self):
        for name, feld in self.d_unterlagen.items():
            wert = getattr(self.e, name)
            dateien = wert if isinstance(wert, list) else [wert] if wert else []
            feld.configure(text="\n".join(Path(d).name for d in dateien) or "noch nichts gewählt")

    def _aussehen(self, name):
        ctk.set_appearance_mode(AUSSEHEN[name])
        self.liste.zeichnen()

    def speichern(self) -> bool:
        e = self.e
        try:
            zahlen = [int(v.get().strip() or 0) for v in (
                self.v_umkreis, self.v_note, self.v_intervall, self.v_limit, self.v_gehalt, self.v_alter)]
        except ValueError:
            messagebox.showerror("Jobradar", "Umkreis, Note, Stunden, Gehalt, Tage und Anzahl müssen ganze Zahlen sein.")
            return False
        if not any(v.get() for v in self.v_arten.values()):
            messagebox.showerror("Jobradar", "Bitte unter „Suche“ mindestens eine Art der Stelle wählen.")
            return False
        e.umkreis, e.mindestnote = max(0, min(200, zahlen[0])), max(0, min(100, zahlen[1]))
        e.intervall_stunden, e.ki_limit = max(1, min(168, zahlen[2])), max(1, min(200, zahlen[3]))
        e.mindestgehalt, e.hoechstalter = max(0, zahlen[4]), max(0, zahlen[5])
        e.suchbegriffe, e.kenntnisse = zeilen(self.f_begriffe), zeilen(self.f_kenntnisse)
        e.profiltext = self.f_profil.get("1.0", "end").strip()
        e.ort, e.remote, e.zeitarbeit = self.v_ort.get().strip(), self.v_remote.get(), self.v_zeitarbeit.get()
        e.arbeitszeit = [k for k, _ in ZEITEN if self.v_zeiten[k].get()]
        e.angebote = [k for k, _ in ARTEN if self.v_arten[k].get()]
        e.homeoffice, e.oeffentlich = self.v_homeoffice.get().lower(), self.v_oeffentlich.get()
        e.wunschfirmen, e.firmen_verbergen = zeilen(self.f_firmen), self.v_verbergen.get()
        e.ausschluss, e.wuensche = zeilen(self.f_ausschluss), self.f_wuensche.get("1.0", "end").strip()
        e.ki_aktiv, e.ki_modell = self.v_ki.get(), MODELLNAMEN[self.v_modell.get()]
        e.ki_mappe, e.lebenslauf_neu = self.v_kimappe.get(), self.v_cv.get()
        e.mail_adresse, e.aussehen = self.v_mail.get().strip(), self.v_aussehen.get()
        e.angaben = self.f_angaben.get("1.0", "end").strip()
        for name, var in self.v_person.items():
            setattr(e, name, var.get().strip())
        try:
            e.speichern(self.ordner)
            if not e.mail_adresse or not self.v_schluessel["gmail"].get().strip():
                self.speicher.postfach_vergessen()
            for name, var in self.v_schluessel.items():
                if var.get().strip() != schluessel_lesen(name):
                    schluessel_setzen(name, var.get().strip())
            if autostart.moeglich():
                autostart.setzen(self.v_autostart.get())
            self.speicher.neu_benoten(lambda z: stichwortnote(ansicht.als_stelle(z), e))
        except Exception as f:
            messagebox.showerror("Jobradar", f"Nicht vollständig gespeichert: {f}")
            return False
        self.auffrischen()
        self.melden("Gespeichert")
        return True

    # Postfach und Suche ---------------------------------------------------
    def postfach_starten(self):
        if self.laeuft:
            self.post_stand.configure(text="Gerade läuft eine Suche, bitte danach noch einmal.")
            return
        passwort = self.v_schluessel["gmail"].get().strip()
        if not self.v_mail.get().strip() or not passwort:
            self.post_stand.configure(text="Bitte Adresse und App-Passwort eintragen.")
            return
        if not self.speichern():
            return
        self._beschaeftigt(True)
        self.post_stand.configure(text="Postfach wird gelesen, beim ersten Mal ein paar Minuten")
        threading.Thread(target=self._postfach, daemon=True,
                         args=(Gmail(self.e.mail_adresse, passwort),)).start()

    def _postfach(self, gmail):
        try:
            mails, neu = abgleichen(self.speicher, gmail,
                                    lambda t: self.post.put(lambda: self.melden(t)))
            stand = f"Verbunden: {mails} Bewerbungsmails, {neu} Stellen neu als beworben erkannt"
        except PostfachFehler as f:
            stand = str(f)
        except Exception as f:
            stand = f"Fehler: {type(f).__name__}: {f}"
        self.post.put(lambda: self._postfach_fertig(stand))

    def _postfach_fertig(self, stand):
        self._beschaeftigt(False)
        self.auffrischen()
        self.post_stand.configure(text=stand)
        self.melden(f"Postfach: {stand}")

    def _beschaeftigt(self, an: bool):
        self.laeuft = an
        for b in (self.knopf, self.knopf_post):
            b.configure(state="disabled" if an else "normal")
        self.knopf.configure(text="Suche läuft" if an else "Jetzt suchen")

    def scan_starten(self):
        if self.laeuft:
            return
        if not self.e.suchbegriffe:
            self.seite("Profil")
            self.melden("Zuerst Suchbegriffe eintragen und speichern")
            return
        self._beschaeftigt(True)
        # Kopie, damit Änderungen in der Oberfläche den laufenden Scan nicht treffen
        threading.Thread(target=self._scan, args=(Einstellungen(**vars(self.e)),), daemon=True).start()

    def _scan(self, e):
        try:
            erg = scan.scannen(e, self.speicher,
                               lambda t: self.post.put(lambda: self.melden(t)))
            self.post.put(lambda: self._scan_fertig(erg))
        except Exception as f:
            fehler = f"Suche abgebrochen: {type(f).__name__}: {f}"
            self.post.put(lambda: self._scan_fertig(scan.Ergebnis(fehler=[fehler])))

    def _scan_fertig(self, erg):
        self._beschaeftigt(False)
        for f in erg.fehler:
            self.melden(f)
        self.melden(f"Fertig: {erg.neu} neue Stellen, {len(erg.melden)} ab Mindestnote")
        self.auffrischen()
        if erg.melden:
            beste = erg.melden[0]
            anzahl = len(erg.melden)
            self._benachrichtigen(
                f"{anzahl} passende neue Stelle{'n' if anzahl > 1 else ''}",
                f"{beste['titel']}\n{beste['firma']}, {beste['ort']} (Note {beste['note']})")

    # Stellen --------------------------------------------------------------
    def _sortieren(self, nach):
        self.e.sortierung = nach
        self.e.speichern(self.ordner)
        self.liste.yview_moveto(0)
        self.auffrischen()

    def auffrischen(self):
        status = self.v_filter.get().lower()
        funde = self.speicher.liste("" if status == "alle" else status,
                                    self.e.mindestnote if self.nur_passend.get() else 0)
        funde = ansicht.auswahl(funde, self.e, self.v_suche.get(), date.today())
        gewaehlt = self.liste.auswahl
        if gewaehlt not in {z["id"] for z in funde}:
            gewaehlt = funde[0]["id"] if funde else None
        self.liste.setzen(funde, gewaehlt)
        self.zaehler.configure(text=f"{len(funde)} Stelle{'' if len(funde) == 1 else 'n'}")
        self._zeigen()
        self.fuss.configure(text=f"Letzte Suche: {zeitpunkt(self.speicher.merker('letzter_scan'))}\n"
                                 f"Nächste: {self._naechste()}")

    def _gewaehlt(self):
        return self.speicher.eine(self.liste.auswahl) if self.liste.auswahl else None

    def _zeigen(self):
        s = self._gewaehlt()
        self.d_hinweis.pack_forget()
        self.d_knoepfe.pack_forget()
        self.d_stand.pack_forget()
        inhalt = ""
        if s:
            self.d_note.configure(text=str(s["note"]), fg_color=notenfarbe(s["note"]))
            self.d_titel.configure(text=s["titel"])
            self.d_meta.configure(text=" · ".join(t for t in (
                s["firma"], s["ort"], "Remote" if s["remote"] else "", s["gehalt"], s["quelle"]) if t))
            hinweis = s["bewerbung"]
            if hinweis.startswith("Firma"):
                hinweis = f"Bei dieser Firma schon beworben, Mail vom {hinweis[7:]}"
            if hinweis:
                self.d_hinweis.configure(text=hinweis)
                self.d_hinweis.pack(anchor="w", pady=(8, 0))
            self.v_status.set(s["status"].capitalize())
            self.d_ansehen.pack_forget()
            if s["mappe"]:
                self.d_ansehen.pack(side="left", padx=(8, 0), after=self.d_bauen)
            self.d_knoepfe.pack(fill="x", pady=(14, 0))
            self.d_stand.pack(anchor="w", pady=(6, 0))
            inhalt = f"{s['grund']}\n\n{s['beschreibung'] or 'Keine Beschreibung geladen, bitte Anzeige öffnen.'}"
        else:
            self.d_note.configure(text="", fg_color="transparent")
            self.d_titel.configure(text="Keine Stelle ausgewählt")
            self.d_meta.configure(text="Links eine Stelle anklicken oder „Jetzt suchen“ starten.")
        self.detail.configure(state="normal")
        fuellen(self.detail, inhalt)
        self.detail.configure(state="disabled")

    def _oeffnen(self):
        s = self._gewaehlt()
        if s and s["url"].lower().startswith(("https://", "http://")):
            webbrowser.open(s["url"])

    def _status(self, status):
        s = self._gewaehlt()
        if s:
            self.speicher.status_setzen(s["id"], status)
            self.auffrischen()

    # Mappe ----------------------------------------------------------------
    def mappe_starten(self):
        s = self._gewaehlt()
        if not s or self.baut:
            return
        schluessel = schluessel_lesen("anthropic") if self.e.ki_mappe else ""
        e = Einstellungen(**vars(self.e))
        unterlagen = mappe.Unterlagen(Path(e.lebenslauf) if e.lebenslauf else None,
                                      [Path(z) for z in e.zeugnisse],
                                      Path(e.unterschrift) if e.unterschrift else None)
        if schluessel and not self.speicher.merker("mappe_ok"):
            if not messagebox.askyesno("Jobradar", "Mappe bauen?\n\nLebenslauf und Anzeige gehen an Anthropic, "
                                       "zwei Anfragen je Mappe, abgerechnet über deinen Claude-Schlüssel. "
                                       "Verschickt wird nichts.\n\nDiese Frage kommt nur einmal."):
                return
            self.speicher.merken("mappe_ok", "1")
        self.baut = True
        self.d_bauen.configure(state="disabled", text="Baut gerade")
        threading.Thread(target=self._mappe, daemon=True,
                         args=(dict(s), e, Ki(schluessel, e.ki_modell) if schluessel else None, unterlagen)).start()

    def _mappe(self, s, e, ki, unterlagen):
        def melde(t):
            self.post.put(lambda: self._mappe_stand(f"{s['firma'] or s['titel']}: {t}"))
        try:
            erg = mappe.bauen(s, e, ki, unterlagen, mappenordner(), melde)
            self.speicher.mappe_setzen(s["id"], erg["ordner"])
            self.post.put(lambda: self._mappe_fertig("Mappe fertig", erg))
        except (mappe.MappeFehler, KiFehler) as f:
            self.post.put(lambda f=str(f): self._mappe_fertig(f, None))
        except Exception as f:
            self.post.put(lambda f=f"Mappe nicht gebaut: {type(f).__name__}: {f}": self._mappe_fertig(f, None))

    def _mappe_stand(self, stand):
        self.d_stand.configure(text=stand)
        self.melden(stand)

    def _mappe_fertig(self, stand, erg):
        self.baut = False
        self.d_bauen.configure(state="normal", text="Mappe bauen")
        self.auffrischen()
        self._mappe_stand(stand)
        if erg:
            self._benachrichtigen("Bewerbungsmappe fertig", f"{erg['titel']}\n{erg['firma']}")
            self._mappe_fenster(erg)

    def _mappe_ansehen(self):
        s = self._gewaehlt()
        erg = mappe.laden(s["mappe"]) if s else None
        if erg:
            self._mappe_fenster(erg)
        else:
            self._mappe_stand("Der Ordner dieser Mappe ist nicht mehr da")

    def _mappe_fenster(self, erg):
        w = self.fenster = ctk.CTkToplevel(self.root, fg_color=GRUND)
        w.title("Bewerbungsmappe")
        w.geometry("1120x760")
        w.after(200, w.lift)
        innen = ctk.CTkFrame(w, fg_color="transparent")
        innen.pack(fill="both", expand=True, padx=22, pady=18)
        text(innen, erg["titel"], 19, True, wraplength=1040).pack(anchor="w")
        text(innen, f"{erg['firma']} · {erg['stellentyp']}", leise=True).pack(anchor="w")
        beste = erg["fassungen"][erg["beste"]]
        text(innen, f"Empfehlung: Fassung {erg['beste'] + 1} ({beste['ansatz']}). {erg['begruendung']}",
             text_color=AKZENT, wraplength=1040).pack(anchor="w", pady=(8, 0))
        hinweise = [f"Bewerbungsweg: {erg['bewerbungsweg']}"] if erg["bewerbungsweg"] else []
        if erg["fehlend"]:
            hinweise.append("Verlangt, aber nicht vorhanden: " + ", ".join(erg["fehlend"]))
        if erg["weggelassen"]:
            hinweise.append("Nicht beigelegt: " + ", ".join(erg["weggelassen"]))
        if erg.get("keywords"):
            ohne = erg["ohne_beleg"]
            hinweise.append(f"Schlagwörter der Anzeige: {erg['keywords'] - len(ohne)} von {erg['keywords']} belegt"
                            + (", nicht im Lebenslauf: " + ", ".join(ohne) if ohne else ""))
        hinweise += erg.get("hinweise", [])
        if erg["kurze_anzeige"]:
            hinweise.append("Der Anzeigentext war sehr kurz, bitte mit der Originalanzeige vergleichen.")
        text(innen, "\n".join(hinweise), 12, leise=True, wraplength=1040).pack(anchor="w", pady=(4, 10))
        unten = ctk.CTkFrame(innen, fg_color="transparent")
        unten.pack(side="bottom", fill="x", pady=(12, 0))
        knopf(unten, "Ordner öffnen", lambda: self._datei(erg["ordner"]), width=130).pack(side="left")
        text(unten, "Bitte vor dem Absenden lesen. Jobradar verschickt nichts.", 12, leise=True).pack(side="left", padx=12)
        spalten = ctk.CTkFrame(innen, fg_color="transparent")
        spalten.pack(fill="both", expand=True)
        spalten.grid_rowconfigure(0, weight=1)
        for i, f in enumerate(erg["fassungen"]):
            spalten.grid_columnconfigure(i, weight=1, uniform="f")
            k = karte(spalten)
            k.configure(border_color=AKZENT if i == erg["beste"] else RAND, border_width=2 if i == erg["beste"] else 1)
            k.grid(row=0, column=i, sticky="nsew", padx=(0, 12 if i < 2 else 0))
            kopf = ctk.CTkFrame(k, fg_color="transparent")
            kopf.pack(fill="x", padx=14, pady=(14, 4))
            ctk.CTkLabel(kopf, text=str(f["note"]), width=44, height=36, corner_radius=8, text_color="#ffffff",
                         font=schrift(16, True), fg_color=notenfarbe(f["note"])).pack(side="left", padx=(0, 10))
            text(kopf, f"Fassung {i + 1}: {f['ansatz']}", 14, True).pack(anchor="w")
            text(kopf, f"Passung {f['passung']} · Konkret {f['konkret']} · Sprache {f['sprache']}", 11,
                 leise=True).pack(anchor="w")
            text(k, f"Plus: {f['staerke']}\nMinus: {f['schwaeche']}", 12, wraplength=300).pack(anchor="w", padx=14)
            if f["maengel"]:
                text(k, "\n".join(f["maengel"]), 12, text_color=ROT, wraplength=300).pack(anchor="w", padx=14, pady=(4, 0))
            knopf(k, "PDF öffnen", lambda d=f["datei"]: self._datei(Path(erg["ordner"]) / d),
                  haupt=i == erg["beste"]).pack(side="bottom", fill="x", padx=14, pady=14)
            feld = textfeld(k)
            feld.pack(fill="both", expand=True, padx=12, pady=(8, 0))
            fuellen(feld, f["text"])
            feld.configure(state="disabled")

    def _datei(self, pfad):
        try:
            datei_oeffnen(pfad)
        except OSError as f:
            messagebox.showerror("Jobradar", f"Nicht zu öffnen: {f}")

    # Hintergrund ----------------------------------------------------------
    def _naechste(self) -> str:
        if not self.e.suchbegriffe:
            return "sobald Suchbegriffe gespeichert sind"
        naechste = self.speicher.merker("naechster_scan")
        return zeitpunkt(naechste) if naechste else "gleich"

    def melden(self, inhalt: str):
        self.protokoll.configure(state="normal")
        self.protokoll.insert("end", f"{datetime.now():%d.%m. %H:%M:%S}  {inhalt}\n")
        self.protokoll.see("end")
        self.protokoll.configure(state="disabled")
        self.fuss.configure(text=inhalt)

    def _post_lesen(self):
        try:
            while True:
                self.post.get_nowait()()
        except queue.Empty:
            pass
        except Exception as f:  # sonst bliebe die Oberfläche nach einem einzelnen Fehler stehen
            self.melden(f"Interner Fehler: {type(f).__name__}: {f}")
        self.root.after(200, self._post_lesen)

    def _zeitplan(self):
        # Wanduhr statt langer Timer: holt nach Ruhezustand oder Neustart sofort nach.
        if not self.laeuft and scan.faellig(self.speicher, self.e, datetime.now()):
            self.scan_starten()
        self.root.after(60_000, self._zeitplan)

    def _symbol_starten(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
            bild = Image.new("RGBA", (64, 64))
            z = ImageDraw.Draw(bild)
            z.ellipse((2, 2, 62, 62), fill="#0f766e")
            z.ellipse((16, 16, 48, 48), outline="white", width=4)
            z.ellipse((27, 27, 37, 37), fill="white")
            self.symbol = pystray.Icon("jobradar", bild, "Jobradar", pystray.Menu(
                pystray.MenuItem("Öffnen", lambda: self.post.put(self.zeigen), default=True),
                pystray.MenuItem("Jetzt suchen", lambda: self.post.put(self.scan_starten)),
                pystray.MenuItem("Beenden", lambda: self.post.put(self.beenden))))
            self.symbol.run_detached()
        except Exception as f:
            self.symbol = None
            self.melden(f"Kein Symbol in der Taskleiste: {f}")

    def _benachrichtigen(self, titel, inhalt):
        if self.symbol:
            try:
                self.symbol.notify(inhalt[:250], titel)
            except Exception as f:
                self.melden(f"Benachrichtigung nicht möglich: {f}")

    def ruht(self) -> bool:
        return self.root.state() == "withdrawn" and not self.laeuft and not self.baut

    def zeigen(self):
        self.root.deiconify()
        self.root.lift()
        self.auffrischen()

    def _schliessen(self):
        if self.symbol:
            self.root.withdraw()  # läuft im Hintergrund weiter
        else:
            self.beenden()

    def beenden(self):
        if self.symbol:
            self.symbol.stop()
        self.root.destroy()
