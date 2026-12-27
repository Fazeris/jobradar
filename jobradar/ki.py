"""Google Gemini mit kostenlosem Schlüssel. Freiwillig, ohne Schlüssel arbeiten die Textbausteine."""
import json
import re
import threading
import time

import requests
from pydantic import ValidationError

from .bewertung import SYSTEM, KiFehler, Profilvorschlag, Urteil, wunschtext

JE_ANFRAGE, JE_MAPPE = 90, 180  # Sekunden
ADRESSE = "https://generativelanguage.googleapis.com/v1beta/"
KEINTEXT = re.compile(r"image|tts|live|audio|embed|robot|computer|vision|veo|imagen|exp|preview|pro\b|customtools|research")


class Weiter(Exception):
    """Dieses Modell geht gerade nicht, das nächste versuchen."""


class Traege(Weiter):
    """Keine Antwort in der vorgesehenen Zeit."""


def reihenfolge(namen: list, gruendlich: bool) -> list:
    """Flash schreibt besser, Flash-Lite hat das größere Tageskontingent. Neueste zuerst."""
    def rang(n):
        zahl = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        art = 0 if re.search(r"flash(?!-lite)", n) else 1 if "flash-lite" in n else 2
        if not gruendlich and art < 2:
            art = 1 - art
        return art, not n.endswith("-latest"), -float(zahl.group(1)) if zahl else 0, len(n)
    return sorted((n for n in namen if n.startswith("gemini-") and not KEINTEXT.search(n)), key=rang)


class Gemini:
    def __init__(self, schluessel: str, warten=None):
        self.kopf = {"x-goog-api-key": "".join(schluessel.split())}
        self.modelle, self.gesperrt = None, set()
        self.stopp, self.frist = threading.Event(), None
        self.warten = warten or self.stopp.wait

    def frist_setzen(self, sekunden: float) -> None:
        """Ab jetzt höchstens so lange, über alle Anfragen und Modelle zusammen."""
        self.frist = time.monotonic() + sekunden

    def _rest(self) -> float:
        rest = JE_ANFRAGE if self.frist is None else min(JE_ANFRAGE, self.frist - time.monotonic())
        if self.stopp.is_set():
            raise KiFehler("Gemini wurde übersprungen")
        if rest <= 0:
            raise KiFehler("Gemini hat zu lange gebraucht")
        return rest

    def _abruf(self, art: str, pfad: str, **k):
        """Eigener Faden, damit Frist und Abbruch auch greifen, während die Verbindung wartet."""
        rest, da, erg = self._rest(), threading.Event(), {}

        def lauf():
            try:
                erg["antwort"] = requests.request(art, ADRESSE + pfad, headers=self.kopf, timeout=(10, rest), **k)
            except Exception as f:
                erg["fehler"] = f
            da.set()
        threading.Thread(target=lauf, daemon=True).start()
        ende = time.monotonic() + rest
        while not da.wait(0.2) and time.monotonic() < ende:
            if self.stopp.is_set():
                break
        if "antwort" in erg:
            return erg["antwort"]
        if self.stopp.is_set():
            raise KiFehler("Gemini wurde übersprungen")
        fehler = erg.get("fehler")
        if fehler is None or isinstance(fehler, requests.ReadTimeout):
            raise Traege("antwortet nicht")
        raise KiFehler(f"Gemini nicht erreichbar ({type(fehler).__name__})")

    @staticmethod
    def _meldung(antwort) -> str:
        try:
            return str(antwort.json()["error"]["message"])[:200]
        except (ValueError, KeyError, TypeError):
            return f"Fehler {antwort.status_code}"

    def verfuegbar(self) -> list:
        if self.modelle is None:
            try:
                antwort = self._abruf("GET", "models", params={"pageSize": 1000})
            except Traege:
                raise KiFehler("Gemini antwortet nicht") from None
            if antwort.status_code in (400, 401, 403):
                raise KiFehler("Gemini nimmt den Schlüssel nicht an: " + self._meldung(antwort))
            if antwort.status_code != 200:
                raise KiFehler("Gemini: " + self._meldung(antwort))
            self.modelle = [m["name"].removeprefix("models/") for m in antwort.json().get("models", [])
                            if "generateContent" in m.get("supportedGenerationMethods", [])]
        return self.modelle

    def _senden(self, modell: str, inhalt: dict, versuche: int = 2):
        antwort = self._abruf("POST", f"models/{modell}:generateContent", json=inhalt)
        if antwort.status_code == 429:
            pause = re.search(r'"retryDelay":\s*"(\d+)', antwort.text)
            if versuche > 1 and pause and int(pause.group(1)) <= 20 and "PerDay" not in antwort.text:
                self.warten(int(pause.group(1)) + 1)
                return self._senden(modell, inhalt, versuche - 1)
            raise Weiter("Tageslimit erreicht")
        if antwort.status_code in (403, 404, 500, 503):
            raise Weiter(self._meldung(antwort))
        return antwort

    def _einmal(self, modell: str, system: str, text: str, form):
        schema = form.model_json_schema()
        inhalt = {"systemInstruction": {"parts": [{"text": system}]},
                  "contents": [{"role": "user", "parts": [{"text": text}]}],
                  "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema,
                                       "maxOutputTokens": 32000, "thinkingConfig": {"thinkingLevel": "low"}}}
        antwort = self._senden(modell, inhalt)
        if antwort.status_code == 400 and "thinking" in antwort.text.lower():  # ältere Modelle kennen die Stufe nicht
            del inhalt["generationConfig"]["thinkingConfig"]
            antwort = self._senden(modell, inhalt)
        if antwort.status_code == 400 and "API key" not in antwort.text:
            # Schema oder Feld wird von diesem Modell nicht unterstützt: Schema in den Auftrag schreiben.
            inhalt["generationConfig"] = {"responseMimeType": "application/json"}
            inhalt["contents"][0]["parts"].append(
                {"text": "Antworte nur mit JSON nach diesem Schema:\n" + json.dumps(schema, ensure_ascii=False)})
            antwort = self._senden(modell, inhalt)
        if antwort.status_code != 200:
            raise KiFehler("Gemini: " + self._meldung(antwort))
        try:
            kandidat = antwort.json()["candidates"][0]
            roh = "".join(t.get("text", "") for t in kandidat["content"]["parts"] if not t.get("thought"))
            return form.model_validate_json(re.sub(r"^```(?:json)?|```$", "", roh.strip()).strip())
        except (ValueError, KeyError, IndexError, TypeError, ValidationError):
            raise Weiter("Antwort unlesbar") from None

    def frage(self, system: str, text: str, form, gruendlich: bool = False):
        grund = "kein passendes Modell"
        offen = [m for m in reihenfolge(self.verfuegbar(), gruendlich) if m not in self.gesperrt]
        for _ in range(min(6, len(offen))):
            modell = offen.pop(0)
            try:
                return self._einmal(modell, system, text, form)
            except Weiter as f:
                grund = str(f)
                if isinstance(f, Traege):  # dann lieber gleich eines der schnellen Modelle
                    offen.sort(key=lambda m: "lite" not in m)
                if grund != "Antwort unlesbar":
                    self.gesperrt.add(modell)
        raise KiFehler(f"Gemini gerade nicht nutzbar: {grund}")

    def bewerten(self, zeile, e) -> Urteil:
        system = SYSTEM.format(profil=ohne_kontakt(e.profiltext, e) or ", ".join(e.kenntnisse),
                               gesucht=", ".join(e.suchbegriffe), wuensche=wunschtext(e))
        text = (f"<anzeige>\nTitel: {zeile['titel']}\nFirma: {zeile['firma']}\n"
                f"Ort: {zeile['ort']}{' (remote)' if zeile['remote'] else ''}\n"
                f"Gehalt: {zeile['gehalt'] or 'keine Angabe'}\n\n{zeile['beschreibung']}\n</anzeige>")
        urteil = self.frage(system, text, Urteil)
        urteil.note = max(0, min(100, urteil.note))
        return urteil

    def profil(self, text: str) -> Profilvorschlag:
        return self.frage(
            "Leite aus dem Lebenslauf Suchbegriffe für Stellenportale und belegte Kenntnisse ab. "
            "Nimm nur auf, was im Text steht oder direkt daraus folgt.",
            f"<lebenslauf>\n{text}\n</lebenslauf>", Profilvorschlag)


def ohne_kontakt(text: str, e) -> str:
    """Straße, Telefon und Mail braucht die KI nicht."""
    for wert in (e.strasse, e.telefon, e.mail):
        if wert.strip():
            text = text.replace(wert.strip(), "")
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+\w", "", text)
    return re.sub(r"(?:\+49|\b0)[\d /()-]{8,}\d", "", text)
