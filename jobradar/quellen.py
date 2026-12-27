"""Abfrage der Stellenquellen. Jede Quelle liefert eine Liste von Stelle."""
import base64
import time

import requests

from . import __version__
from .modell import Stelle, normal, ohne_html

KOPF = {"User-Agent": f"Jobradar/{__version__}", "Accept": "application/json"}
BA = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"


class QuellenFehler(Exception):
    pass


def _json(url: str, params=None, kopf=None) -> dict:
    try:
        antwort = requests.get(url, params=params, headers={**KOPF, **(kopf or {})}, timeout=30)
    except requests.RequestException as f:
        # Nur der Fehlertyp: der volle Text enthält die Adresse samt Zugangsschlüssel.
        raise QuellenFehler(f"nicht erreichbar ({type(f).__name__})") from None
    if antwort.status_code != 200:
        raise QuellenFehler(f"Antwort {antwort.status_code}")
    try:
        return antwort.json()
    except ValueError:
        raise QuellenFehler("Antwort ist kein JSON") from None


class Arbeitsagentur:
    name = "Arbeitsagentur"
    kopf = {"X-API-Key": "jobboerse-jobsuche"}

    def suchen(self, e, tage: int) -> list:
        funde = {}
        for begriff in e.suchbegriffe:
            basis = {"was": begriff, "size": 100, "angebotsart": 1,
                     "veroeffentlichtseit": min(tage, 100),
                     "zeitarbeit": str(e.zeitarbeit).lower()}
            laeufe = [{**basis, "wo": e.ort, "umkreis": e.umkreis}] if e.ort else [basis]
            if e.arbeitszeit:
                laeufe[0]["arbeitszeit"] = ";".join(e.arbeitszeit)
            if e.remote and e.ort:
                laeufe.append({**basis, "arbeitszeit": "ho"})
            for params in laeufe:
                ist_remote = params.get("arbeitszeit") == "ho"
                for seite in (1, 2, 3):
                    daten = _json(f"{BA}/pc/v4/jobs", {**params, "page": seite}, self.kopf)
                    treffer = daten.get("stellenangebote") or []
                    for t in treffer:
                        s = self._stelle(t, ist_remote)
                        funde.setdefault(s.quelle_id, s)
                    if len(treffer) < 100:
                        break
                    time.sleep(0.3)
        return list(funde.values())

    def _stelle(self, t: dict, remote: bool) -> Stelle:
        ort = t.get("arbeitsort") or {}
        return Stelle(
            quelle=self.name, quelle_id=t["refnr"], titel=t.get("titel") or t.get("beruf") or "",
            firma=t.get("arbeitgeber") or "", ort=ort.get("ort") or "",
            url=t.get("externeUrl")
            or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{t['refnr']}",
            datum=(t.get("aktuelleVeroeffentlichungsdatum") or "")[:10], remote=remote)

    def ergaenzen(self, s: Stelle) -> None:
        """Beschreibung nachladen, sie steht nicht im Suchergebnis."""
        code = base64.b64encode(s.quelle_id.encode()).decode()
        d = _json(f"{BA}/pc/v4/jobdetails/{code}", kopf=self.kopf)
        s.beschreibung = ohne_html(d.get("stellenangebotsBeschreibung")
                                   or d.get("stellenbeschreibung") or "")


class Arbeitnow:
    name = "Arbeitnow"

    def suchen(self, e, tage: int) -> list:
        """Die Schnittstelle kennt keine Suche, deshalb wird hier gefiltert."""
        funde, grenze = [], time.time() - tage * 86400
        for seite in range(1, 11):
            daten = _json("https://www.arbeitnow.com/api/job-board-api", {"page": seite})
            treffer = daten.get("data") or []
            for t in treffer:
                if (t.get("created_at") or 0) < grenze:
                    continue
                s = Stelle(
                    quelle=self.name, quelle_id=t["slug"], titel=t.get("title") or "",
                    firma=t.get("company_name") or "", ort=t.get("location") or "",
                    url=t.get("url") or "", beschreibung=ohne_html(t.get("description")),
                    datum=time.strftime("%Y-%m-%d", time.localtime(t.get("created_at") or 0)),
                    remote=bool(t.get("remote")))
                if self._passt(s, e):
                    funde.append(s)
            aelteste = min((t.get("created_at") or 0 for t in treffer), default=0)
            if not treffer or aelteste < grenze or not (daten.get("links") or {}).get("next"):
                break
            time.sleep(0.5)
        return funde

    @staticmethod
    def _passt(s: Stelle, e) -> bool:
        ort_ok = (s.remote and e.remote) or not e.ort or normal(e.ort) in normal(s.ort)
        titel = normal(s.titel)
        return ort_ok and any(all(w in titel for w in normal(b).split()) for b in e.suchbegriffe)


class Adzuna:
    name = "Adzuna"

    def __init__(self, app_id: str, app_key: str):
        self.zugang = {"app_id": app_id, "app_key": app_key}

    def suchen(self, e, tage: int) -> list:
        funde = {}
        for begriff in e.suchbegriffe:
            params = {**self.zugang, "what": begriff, "results_per_page": 50,
                      "max_days_old": tage, "sort_by": "date"}
            if e.ort:
                params.update(where=e.ort, distance=e.umkreis)
            if e.arbeitszeit == ["vz"]:
                params["full_time"] = 1
            elif e.arbeitszeit == ["tz"]:
                params["part_time"] = 1
            daten = _json("https://api.adzuna.com/v1/api/jobs/de/search/1", params)
            for t in daten.get("results") or []:
                gehalt = ""
                if t.get("salary_min") and str(t.get("salary_is_predicted")) != "1":
                    gehalt = f"ab {t['salary_min']:.0f} €"
                funde.setdefault(str(t["id"]), Stelle(
                    quelle=self.name, quelle_id=str(t["id"]), titel=ohne_html(t.get("title")),
                    firma=(t.get("company") or {}).get("display_name") or "",
                    ort=(t.get("location") or {}).get("display_name") or "",
                    url=t.get("redirect_url") or "", beschreibung=ohne_html(t.get("description")),
                    datum=(t.get("created") or "")[:10], gehalt=gehalt))
            time.sleep(0.5)
        return list(funde.values())
