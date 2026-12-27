"""Fenster, Symbol in der Taskleiste und Zeitplan."""
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from . import autostart, scan
from .bewertung import Ki, KiFehler
from .einstellungen import (MODELLE, SCHLUESSEL, Einstellungen, datenordner, schluessel_lesen,
                            schluessel_setzen)
from .postfach import Gmail, PostfachFehler, abgleichen
from .profil import pdf_text, vorschlag
from .speicher import STATUS, Speicher

ZEITEN = (("vz", "Vollzeit"), ("tz", "Teilzeit"), ("mj", "Minijob"))


def zeilen(feld: tk.Text) -> list:
    return list(dict.fromkeys(z.strip() for z in feld.get("1.0", "end").splitlines() if z.strip()))


def fuellen(feld: tk.Text, text: str) -> None:
    feld.delete("1.0", "end")
    feld.insert("1.0", text)


def zeitpunkt(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d.%m. %H:%M") if iso else "noch nie"


class App:
    def __init__(self, hintergrund: bool = False, mit_symbol: bool = True):
        self.ordner = datenordner()
        self.e = Einstellungen.laden(self.ordner)
        self.speicher = Speicher(self.ordner / "jobradar.db")
        self.post = queue.Queue()  # Aufträge aus anderen Threads an die Oberfläche
        self.laeuft = False
        self.symbol = None

        self.root = tk.Tk()
        self.root.title("Jobradar")
        self.root.geometry("1100x720")
        self.root.minsize(900, 600)
        ttk.Style().configure("Treeview", rowheight=26)
        self.buch = ttk.Notebook(self.root)
        self.buch.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self._funde()
        self._profil()
        self._suche()
        self._zugaenge()
        self._protokoll()
        self.fuss = ttk.Label(self.root, padding=8)
        self.fuss.pack(fill="x")

        if mit_symbol:
            self._symbol_starten()
        self.root.protocol("WM_DELETE_WINDOW", self._schliessen)
        if hintergrund and self.symbol:
            self.root.withdraw()
        self.auffrischen()
        if not self.e.suchbegriffe:
            self.buch.select(1)
        self.root.after(200, self._post_lesen)
        self.root.after(5000, self._zeitplan)

    # Reiter ---------------------------------------------------------------
    def _reiter(self, titel: str) -> ttk.Frame:
        f = ttk.Frame(self.buch, padding=12)
        self.buch.add(f, text=titel)
        return f

    def _funde(self):
        f = self._reiter("Funde")
        oben = ttk.Frame(f)
        oben.pack(fill="x", pady=(0, 8))
        self.knopf = ttk.Button(oben, text="Jetzt suchen", command=self.scan_starten)
        self.knopf.pack(side="left")
        ttk.Label(oben, text="Status").pack(side="left", padx=(20, 4))
        self.filter = ttk.Combobox(oben, values=("alle", *STATUS), state="readonly", width=14)
        self.filter.set("alle")
        self.filter.pack(side="left")
        self.nur_passend = tk.BooleanVar(value=True)
        ttk.Checkbutton(oben, text="nur ab Mindestnote", variable=self.nur_passend,
                        command=self.auffrischen).pack(side="left", padx=12)
        self.filter.bind("<<ComboboxSelected>>", lambda _: self.auffrischen())

        teile = ttk.PanedWindow(f, orient="vertical")
        teile.pack(fill="both", expand=True)
        rahmen = ttk.Frame(teile)
        spalten = (("note", "Note", 50), ("titel", "Stelle", 280), ("firma", "Firma", 180),
                   ("ort", "Ort", 120), ("quelle", "Quelle", 110), ("datum", "Datum", 95),
                   ("status", "Status", 90), ("bewerbung", "Bewerbung", 160))
        self.tabelle = ttk.Treeview(rahmen, columns=[s[0] for s in spalten], show="headings",
                                    selectmode="browse")
        for name, titel, breite in spalten:
            self.tabelle.heading(name, text=titel)
            self.tabelle.column(name, width=breite, stretch=name in ("titel", "firma"))
        leiste = ttk.Scrollbar(rahmen, command=self.tabelle.yview)
        self.tabelle.configure(yscrollcommand=leiste.set)
        leiste.pack(side="right", fill="y")
        self.tabelle.pack(fill="both", expand=True)
        self.tabelle.bind("<<TreeviewSelect>>", lambda _: self._zeigen())
        self.tabelle.bind("<Double-1>", lambda _: self._oeffnen())
        teile.add(rahmen, weight=3)

        unten = ttk.Frame(teile)
        knoepfe = ttk.Frame(unten)
        knoepfe.pack(fill="x", pady=8)
        ttk.Button(knoepfe, text="Anzeige öffnen", command=self._oeffnen).pack(side="left")
        for status, text in (("interessant", "Interessant"), ("beworben", "Beworben"),
                             ("antwort", "Antwort da"), ("absage", "Absage"),
                             ("ausgeblendet", "Ausblenden")):
            ttk.Button(knoepfe, text=text,
                       command=lambda s=status: self._status(s)).pack(side="left", padx=(6, 0))
        self.detail = tk.Text(unten, wrap="word", height=10, state="disabled", relief="flat",
                              padx=8, pady=8, font="TkDefaultFont")
        self.detail.pack(fill="both", expand=True)
        teile.add(unten, weight=2)

    def _textfeld(self, eltern, titel: str, hinweis: str, hoehe: int) -> tk.Text:
        ttk.Label(eltern, text=titel, font="TkHeadingFont").pack(anchor="w", pady=(8, 0))
        ttk.Label(eltern, text=hinweis).pack(anchor="w")
        feld = tk.Text(eltern, height=hoehe, width=40, wrap="word", font="TkDefaultFont")
        feld.pack(fill="both", expand=True, pady=(2, 0))
        return feld

    def _profil(self):
        f = self._reiter("Profil")
        oben = ttk.Frame(f)
        oben.pack(fill="x")
        ttk.Button(oben, text="Lebenslauf und LinkedIn-PDF einlesen",
                   command=self._einlesen).pack(side="left")
        ttk.Label(oben, text="Beide Dateien zusammen auswählen. LinkedIn: Profil, Mehr, "
                             "Als PDF speichern.").pack(side="left", padx=10)
        ttk.Button(f, text="Speichern", command=self.speichern).pack(side="bottom", anchor="w",
                                                                     pady=(10, 0))
        spalten = ttk.Frame(f)
        spalten.pack(fill="both", expand=True)
        links, rechts = ttk.Frame(spalten), ttk.Frame(spalten)
        links.pack(side="left", fill="both", expand=True, padx=(0, 12))
        rechts.pack(side="left", fill="both", expand=True)
        self.f_begriffe = self._textfeld(links, "Suchbegriffe", "Ein Beruf je Zeile, danach wird gesucht", 8)
        self.f_kenntnisse = self._textfeld(links, "Kenntnisse", "Eine je Zeile, erhöht die Note", 10)
        self.f_profil = self._textfeld(rechts, "Profiltext", "Aus den PDFs, geht nur bei aktiver KI-Bewertung an Claude", 20)
        fuellen(self.f_begriffe, "\n".join(self.e.suchbegriffe))
        fuellen(self.f_kenntnisse, "\n".join(self.e.kenntnisse))
        fuellen(self.f_profil, self.e.profiltext)

    def _suche(self):
        f = self._reiter("Suche")
        gitter = ttk.Frame(f)
        gitter.pack(fill="x")
        self.v_ort = tk.StringVar(value=self.e.ort)
        self.v_umkreis = tk.IntVar(value=self.e.umkreis)
        self.v_note = tk.IntVar(value=self.e.mindestnote)
        self.v_intervall = tk.IntVar(value=self.e.intervall_stunden)
        for zeile, (text, var, von, bis) in enumerate((
                ("Ort (leer = ganz Deutschland)", self.v_ort, None, None),
                ("Umkreis in km", self.v_umkreis, 0, 200),
                ("Melden ab Note", self.v_note, 0, 100),
                ("Suche alle ... Stunden", self.v_intervall, 1, 168))):
            ttk.Label(gitter, text=text).grid(row=zeile, column=0, sticky="w", pady=4, padx=(0, 16))
            if von is None:
                w = ttk.Entry(gitter, textvariable=var, width=30)
            else:
                w = ttk.Spinbox(gitter, textvariable=var, from_=von, to=bis, width=8)
            w.grid(row=zeile, column=1, sticky="w")
        self.v_remote = tk.BooleanVar(value=self.e.remote)
        self.v_zeitarbeit = tk.BooleanVar(value=self.e.zeitarbeit)
        self.v_autostart = tk.BooleanVar(value=autostart.aktiv())
        self.v_zeiten = {k: tk.BooleanVar(value=k in self.e.arbeitszeit) for k, _ in ZEITEN}
        reihe = ttk.Frame(f)
        reihe.pack(fill="x", pady=(8, 0))
        ttk.Label(reihe, text="Arbeitszeit (nichts gewählt = alles)").pack(side="left", padx=(0, 12))
        for k, text in ZEITEN:
            ttk.Checkbutton(reihe, text=text, variable=self.v_zeiten[k]).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Remote-Stellen bundesweit mitsuchen",
                        variable=self.v_remote).pack(anchor="w", pady=2)
        ttk.Checkbutton(f, text="Zeitarbeit einbeziehen",
                        variable=self.v_zeitarbeit).pack(anchor="w", pady=2)
        ttk.Checkbutton(f, text="Mit Windows starten", variable=self.v_autostart,
                        state="normal" if autostart.moeglich() else "disabled").pack(anchor="w", pady=2)
        ttk.Button(f, text="Speichern", command=self.speichern).pack(side="bottom", anchor="w",
                                                                     pady=(10, 0))
        self.f_ausschluss = self._textfeld(f, "Ausschließen", "Wörter in Titel oder Firma, eins je Zeile", 5)
        self.f_wuensche = self._textfeld(f, "Wünsche", "Freitext für die KI-Bewertung, zum Beispiel Mindestgehalt", 4)
        fuellen(self.f_ausschluss, "\n".join(self.e.ausschluss))
        fuellen(self.f_wuensche, self.e.wuensche)

    def _zugaenge(self):
        f = self._reiter("Zugänge")
        ttk.Label(f, text="Schlüssel liegen in der Windows-Anmeldeinformationsverwaltung, "
                          "nicht in einer Datei.").pack(anchor="w", pady=(0, 10))
        self.v_schluessel = {}
        post = ttk.LabelFrame(f, text="Gmail: schon beworben?", padding=10)
        post.pack(fill="x", pady=(0, 12))
        ttk.Label(post, text="Jobradar sucht in deinen Mails nach Bewerbungen und markiert die Stellen. "
                             "Es liest nur, und nichts davon verlässt den PC.").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.v_mail = tk.StringVar(value=self.e.mail_adresse)
        self.v_schluessel["gmail"] = tk.StringVar(value=schluessel_lesen("gmail"))
        ttk.Label(post, text="Gmail-Adresse").grid(row=1, column=0, sticky="w", pady=4, padx=(0, 16))
        ttk.Entry(post, textvariable=self.v_mail, width=40).grid(row=1, column=1, sticky="w")
        ttk.Label(post, text="App-Passwort").grid(row=2, column=0, sticky="w", pady=4, padx=(0, 16))
        ttk.Entry(post, textvariable=self.v_schluessel["gmail"], show="•", width=40).grid(
            row=2, column=1, sticky="w")
        reihe = ttk.Frame(post)
        reihe.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(reihe, text="App-Passwort holen", command=lambda: webbrowser.open(
            "https://myaccount.google.com/apppasswords")).pack(side="left")
        self.knopf_post = ttk.Button(reihe, text="Speichern und Postfach prüfen",
                                     command=self.postfach_starten)
        self.knopf_post.pack(side="left", padx=6)
        self.post_stand = ttk.Label(reihe)
        self.post_stand.pack(side="left", padx=6)

        ttk.Label(f, text="Freiwillig, die Suche läuft auch ohne:").pack(anchor="w")
        gitter = ttk.Frame(f)
        gitter.pack(fill="x")
        for zeile, (name, text) in enumerate(zip(SCHLUESSEL, (
                "Adzuna App-ID", "Adzuna App-Key", "Claude-API-Schlüssel"))):
            var = self.v_schluessel[name] = tk.StringVar(value=schluessel_lesen(name))
            ttk.Label(gitter, text=text).grid(row=zeile, column=0, sticky="w", pady=4, padx=(0, 16))
            ttk.Entry(gitter, textvariable=var, show="•", width=60).grid(row=zeile, column=1)
        self.v_ki = tk.BooleanVar(value=self.e.ki_aktiv)
        self.v_modell = tk.StringVar(value=self.e.ki_modell)
        self.v_limit = tk.IntVar(value=self.e.ki_limit)
        ttk.Checkbutton(f, text="Stellen von Claude bewerten lassen (kostet je Stelle, Lebenslauf "
                                "und Anzeige gehen an Anthropic)",
                        variable=self.v_ki).pack(anchor="w", pady=(16, 4))
        reihe = ttk.Frame(f)
        reihe.pack(anchor="w")
        ttk.Label(reihe, text="Modell").pack(side="left")
        ttk.Combobox(reihe, textvariable=self.v_modell, values=MODELLE, state="readonly",
                     width=22).pack(side="left", padx=(6, 20))
        ttk.Label(reihe, text="höchstens je Suche").pack(side="left")
        ttk.Spinbox(reihe, textvariable=self.v_limit, from_=1, to=200, width=6).pack(side="left", padx=6)
        reihe = ttk.Frame(f)
        reihe.pack(anchor="w", pady=16)
        ttk.Button(reihe, text="Adzuna-Schlüssel holen", command=lambda: webbrowser.open(
            "https://developer.adzuna.com/")).pack(side="left")
        ttk.Button(reihe, text="Claude-Schlüssel holen", command=lambda: webbrowser.open(
            "https://platform.claude.com/")).pack(side="left", padx=6)
        ttk.Button(f, text="Speichern", command=self.speichern).pack(side="bottom", anchor="w")

    def _protokoll(self):
        f = self._reiter("Protokoll")
        self.protokoll = tk.Text(f, state="disabled", wrap="word", font="TkFixedFont")
        self.protokoll.pack(fill="both", expand=True)

    # Aktionen -------------------------------------------------------------
    def _einlesen(self):
        dateien = filedialog.askopenfilenames(title="PDFs wählen", filetypes=[("PDF", "*.pdf")])
        if not dateien:
            return
        try:
            text = "\n\n".join(pdf_text(d) for d in dateien)
        except Exception as f:  # pypdf wirft je nach defekter Datei sehr verschiedene Fehler
            messagebox.showerror("Jobradar", f"PDF nicht lesbar: {f}")
            return
        fuellen(self.f_profil, text)
        begriffe, kenntnisse = vorschlag(text)
        self._vorschlag_eintragen(begriffe, kenntnisse)
        schluessel = self.v_schluessel["anthropic"].get().strip()
        if self.v_ki.get() and schluessel:
            self.melden("Claude liest den Lebenslauf")
            threading.Thread(target=self._ki_profil, daemon=True,
                             args=(schluessel, self.v_modell.get(), text)).start()

    def _ki_profil(self, schluessel, modell, text):
        try:
            v = Ki(schluessel, modell).profil(text)
        except KiFehler as f:
            self.post.put(lambda f=str(f): self.melden(f"Profil: {f}"))
            return
        self.post.put(lambda: self._vorschlag_eintragen(v.suchbegriffe, v.kenntnisse))

    def _vorschlag_eintragen(self, begriffe, kenntnisse):
        for feld, neu in ((self.f_begriffe, begriffe), (self.f_kenntnisse, kenntnisse)):
            fuellen(feld, "\n".join(dict.fromkeys([*zeilen(feld), *neu])))
        self.melden("Vorschläge eingetragen, bitte prüfen und speichern")

    def speichern(self) -> bool:
        e = self.e
        try:
            zahlen = [v.get() for v in (self.v_umkreis, self.v_note, self.v_intervall, self.v_limit)]
        except tk.TclError:
            messagebox.showerror("Jobradar", "Umkreis, Note, Stunden und Anzahl müssen Zahlen sein.")
            return False
        e.umkreis, e.mindestnote = max(0, zahlen[0]), max(0, min(100, zahlen[1]))
        e.intervall_stunden, e.ki_limit = max(1, zahlen[2]), max(1, zahlen[3])
        e.suchbegriffe, e.kenntnisse = zeilen(self.f_begriffe), zeilen(self.f_kenntnisse)
        e.profiltext = self.f_profil.get("1.0", "end").strip()
        e.ort, e.remote, e.zeitarbeit = self.v_ort.get().strip(), self.v_remote.get(), self.v_zeitarbeit.get()
        e.arbeitszeit = [k for k, _ in ZEITEN if self.v_zeiten[k].get()]
        e.ausschluss, e.wuensche = zeilen(self.f_ausschluss), self.f_wuensche.get("1.0", "end").strip()
        e.ki_aktiv, e.ki_modell = self.v_ki.get(), self.v_modell.get()
        e.mail_adresse = self.v_mail.get().strip()
        try:
            e.speichern(self.ordner)
            if not e.mail_adresse or not self.v_schluessel["gmail"].get().strip():
                self.speicher.postfach_vergessen()
            for name, var in self.v_schluessel.items():
                if var.get().strip() != schluessel_lesen(name):
                    schluessel_setzen(name, var.get().strip())
            if autostart.moeglich():
                autostart.setzen(self.v_autostart.get())
        except Exception as f:
            messagebox.showerror("Jobradar", f"Nicht vollständig gespeichert: {f}")
            return False
        self.melden("Gespeichert")
        self.auffrischen()
        return True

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
            text = f"Verbunden: {mails} Bewerbungsmails, {neu} Stellen neu als beworben erkannt"
        except PostfachFehler as f:
            text = str(f)
        except Exception as f:
            text = f"Fehler: {type(f).__name__}: {f}"
        self.post.put(lambda: self._postfach_fertig(text))

    def _postfach_fertig(self, text):
        self._beschaeftigt(False)
        self.auffrischen()
        self.post_stand.configure(text=text)
        self.melden(f"Postfach: {text}")

    def _beschaeftigt(self, an: bool):
        self.laeuft = an
        for knopf in (self.knopf, self.knopf_post):
            knopf.configure(state="disabled" if an else "normal")

    def scan_starten(self):
        if self.laeuft:
            return
        if not self.e.suchbegriffe:
            self.buch.select(1)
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
            text = f"Suche abgebrochen: {type(f).__name__}: {f}"
            self.post.put(lambda: self._scan_fertig(scan.Ergebnis(fehler=[text])))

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

    def _gewaehlt(self):
        auswahl = self.tabelle.selection()
        return self.speicher.eine(int(auswahl[0])) if auswahl else None

    def _zeigen(self):
        s = self._gewaehlt()
        text = ""
        if s:
            zusatz = " · ".join(t for t in (s["firma"], s["ort"], "Remote" if s["remote"] else "",
                                            s["gehalt"], s["quelle"]) if t)
            if s["bewerbung"].startswith("Firma"):
                zusatz += f"\nBei dieser Firma schon beworben, Mail vom {s['bewerbung'][7:]}"
            elif s["bewerbung"]:
                zusatz += f"\n{s['bewerbung']} (laut Postfach)"
            text = (f"{s['titel']}\n{zusatz}\n\nNote {s['note']}: {s['grund']}\n\n"
                    f"{s['beschreibung'] or 'Keine Beschreibung geladen, bitte Anzeige öffnen.'}")
        self.detail.configure(state="normal")
        fuellen(self.detail, text)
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

    def auffrischen(self):
        status = self.filter.get()
        gewaehlt = self.tabelle.selection()
        self.tabelle.delete(*self.tabelle.get_children())
        for s in self.speicher.liste("" if status == "alle" else status,
                                     self.e.mindestnote if self.nur_passend.get() else 0):
            self.tabelle.insert("", "end", iid=str(s["id"]), values=[
                s["note"], s["titel"], s["firma"], s["ort"] or ("Remote" if s["remote"] else ""),
                s["quelle"], s["datum"], s["status"], s["bewerbung"]])
        if gewaehlt and self.tabelle.exists(gewaehlt[0]):
            self.tabelle.selection_set(gewaehlt[0])
        else:
            self._zeigen()
        self.fuss.configure(text=f"Letzte Suche: {zeitpunkt(self.speicher.merker('letzter_scan'))}"
                                 f"   Nächste: {self._naechste()}")

    def _naechste(self) -> str:
        if not self.e.suchbegriffe:
            return "sobald Suchbegriffe gespeichert sind"
        naechste = self.speicher.merker("naechster_scan")
        return zeitpunkt(naechste) if naechste else "gleich"

    def melden(self, text: str):
        self.protokoll.configure(state="normal")
        self.protokoll.insert("end", f"{datetime.now():%d.%m. %H:%M:%S}  {text}\n")
        self.protokoll.see("end")
        self.protokoll.configure(state="disabled")
        self.fuss.configure(text=text)

    # Hintergrund ----------------------------------------------------------
    def _post_lesen(self):
        try:
            while True:
                self.post.get_nowait()()
        except queue.Empty:
            pass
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
            z.ellipse((2, 2, 62, 62), fill="#1f5f8b")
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

    def _benachrichtigen(self, titel, text):
        if self.symbol:
            try:
                self.symbol.notify(text[:250], titel)
            except Exception as f:
                self.melden(f"Benachrichtigung nicht möglich: {f}")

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
