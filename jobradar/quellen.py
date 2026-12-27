"""Abfrage der Stellenquellen. Jede Quelle liefert eine Liste von Stelle."""
import base64
import html
import json
import re
import time
import unicodedata
from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

import requests

from . import __version__
from .modell import Stelle, normal, ohne_html

KOPF = {"User-Agent": f"Jobradar/{__version__}", "Accept": "application/json"}
BA = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
GEHALT = {"STUNDENLOHN": "je Stunde", "MONATSGEHALT": "je Monat", "JAHRESGEHALT": "je Jahr"}
ANGEBOTE = {"arbeit": 1, "ausbildung": 4}
ARTEN = {"vz": ["FULL_TIME"], "tz": ["PART_TIME"], "mj": ["PART_TIME"]}
ZEITRAEUME = (7, 14, 28)  # andere Werte ignoriert die Schnittstelle stillschweigend


class QuellenFehler(Exception):
    def __init__(self, text: str, code: int = 0):
        super().__init__(text)
        self.code = code


def _holen(url: str, params=None, kopf=None):
    try:
        antwort = requests.get(url, params=params, headers={**KOPF, **(kopf or {})}, timeout=30)
    except requests.RequestException as f:
        # Nur der Fehlertyp: der volle Text enthält die Adresse samt Zugangsschlüssel.
        raise QuellenFehler(f"nicht erreichbar ({type(f).__name__})") from None
    if antwort.status_code != 200:
        raise QuellenFehler(f"Antwort {antwort.status_code}", antwort.status_code)
    return antwort


def _json(url: str, params=None, kopf=None) -> dict:
    try:
        return _holen(url, params, kopf).json()
    except ValueError:
        raise QuellenFehler("Antwort ist kein JSON") from None


def begriff_im_titel(titel: str, e) -> bool:
    titel = normal(titel)
    return any(all(w in titel for w in normal(b).split()) for b in e.suchbegriffe if normal(b))


def ortslage(ort: str):
    """Koordinaten des Suchorts, die Arbeitsagentur liefert sie zu jeder Umkreissuche mit."""
    daten = _json(f"{BA}/pc/v6/jobs", {"wo": ort, "umkreis": 10, "size": 1}, Arbeitsagentur.kopf)
    punkte = (daten.get("woOutput") or {}).get("koordinaten") or []
    return (punkte[0]["lat"], punkte[0]["lon"]) if punkte else None


def entfernung(a, b) -> float:
    (b1, l1), (b2, l2) = [(radians(x), radians(y)) for x, y in (a, b)]
    h = sin((b2 - b1) / 2) ** 2 + cos(b1) * cos(b2) * sin((l2 - l1) / 2) ** 2
    return 12742 * asin(sqrt(h))


class Arbeitsagentur:
    name = "Arbeitsagentur"
    kopf = {"X-API-Key": "jobboerse-jobsuche"}

    def suchen(self, e, tage: int) -> list:
        funde = {}
        for begriff, art in ((b, a) for b in e.suchbegriffe for a in ANGEBOTE if a in e.angebote):
            basis = {"was": begriff, "size": 100, "angebotsart": ANGEBOTE[art]}
            passend = [z for z in ZEITRAEUME if z >= tage]
            if passend:
                basis["veroeffentlichtseit"] = passend[0]
            if not e.zeitarbeit:
                basis["zeitarbeit"] = "false"  # "true" hieße: ausschließlich Zeitarbeit
            if e.arbeitszeit and art == "arbeit":
                basis["arbeitszeit"] = ";".join(e.arbeitszeit)
            if e.ort:
                for t in self._seiten({**basis, "wo": e.ort, "umkreis": e.umkreis}):
                    funde[t["referenznummer"]] = self._stelle(t, fern=False)
            if e.remote or not e.ort:
                # Der Homeoffice-Filter der Schnittstelle liefert nichts, das Feld im Treffer schon.
                for t in self._seiten(basis):
                    if not e.ort or t.get("homeofficemoeglich"):
                        funde.setdefault(t["referenznummer"], self._stelle(t, fern=bool(e.ort)))
        return list(funde.values())

    def _seiten(self, params: dict):
        for seite in range(1, 6):
            daten = _json(f"{BA}/pc/v6/jobs", {**params, "page": seite}, self.kopf)
            treffer = daten.get("ergebnisliste") or []
            if not treffer and daten.get("maxErgebnisse") and seite == 1:
                raise ValueError("Treffer gemeldet, aber keine Liste")
            yield from treffer
            if seite * 100 >= (daten.get("maxErgebnisse") or 0):
                break
            time.sleep(0.3)

    def _stelle(self, t: dict, fern: bool) -> Stelle:
        orte = t.get("stellenlokationen") or [{}]
        nummer = t["referenznummer"]
        prozent = t.get("homeofficeprozent") or 0
        homeoffice = ""
        if t.get("homeofficemoeglich"):
            homeoffice = f"Homeoffice: {prozent} %" if prozent else "Homeoffice: nach Vereinbarung"
        if t.get("stellenangebotsart") == "AUSBILDUNG":
            beginn = ((t.get("eintrittszeitraum") or {}).get("von") or "")[:10]
            homeoffice = "\n".join(x for x in (f"Ausbildung, Beginn {beginn}".removesuffix(", Beginn "), homeoffice) if x)
        von, bis = t.get("gehaltsspanneVon"), t.get("gehaltsspanneBis")
        betraege = [t["festgehalt"]] if t.get("festgehalt") else [b for b in (von, bis) if b]
        gehalt = " bis ".join(f"{b:g}".replace(".", ",") if b < 1000 else f"{b:.0f}" for b in betraege)
        return Stelle(
            quelle=self.name, quelle_id=nummer,
            titel=t.get("stellenangebotsTitel") or t.get("hauptberuf") or "",
            firma=t.get("firma") or "", ort=(orte[0].get("adresse") or {}).get("ort") or "",
            url=t.get("externeURL") or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{nummer}",
            beschreibung=homeoffice, datum=t.get("datumErsteVeroeffentlichung") or "",
            gehalt=f"{gehalt} € ({GEHALT.get(t.get('verguetungsangabe'), 'laut Anzeige')})" if gehalt else "",
            remote=prozent >= 80, fern=fern and prozent < 80)

    def ergaenzen(self, s: Stelle) -> None:
        """Beschreibung nachladen, sie steht nicht im Suchergebnis."""
        code = base64.b64encode(s.quelle_id.encode()).decode()
        d = _json(f"{BA}/pc/v4/jobdetails/{code}", kopf=self.kopf)
        text = ohne_html(d.get("stellenangebotsBeschreibung"))
        s.beschreibung = "\n\n".join(x for x in (s.beschreibung, text) if x)


class Arbeitnow:
    name = "Arbeitnow"

    def suchen(self, e, tage: int) -> list:
        """Die Schnittstelle kennt keine Suche, deshalb wird hier gefiltert."""
        funde, grenze = [], time.time() - tage * 86400
        for seite in range(1, 16):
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
            # Nicht streng nach Datum sortiert, daher erst aufhören, wenn eine ganze Seite zu alt ist.
            neueste = max((t.get("created_at") or 0 for t in treffer), default=0)
            if neueste < grenze or not (daten.get("links") or {}).get("next"):
                break
            time.sleep(0.5)
        return funde

    @staticmethod
    def _passt(s: Stelle, e) -> bool:
        ort_ok = (s.remote and e.remote) or not e.ort or normal(e.ort) in normal(s.ort)
        return ort_ok and begriff_im_titel(s.titel, e)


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


class Sitemapquelle:
    """Portal ohne Schnittstelle: Stellenliste aus der Sitemap, Details aus dem JobPosting-Block.

    Abgerufen werden nur Anzeigen, deren Adresse zu einem Suchbegriff passt, einzeln und mit Pause.
    """
    einzeln = True
    name = ""
    sitemaps = ()
    start = ""
    pause = 10
    hoechstens = 40
    braucht_ort = False

    def suchen(self, e, tage: int) -> list:
        funde = []
        for nr, adresse in enumerate(self.sitemaps):
            if nr:
                time.sleep(self.pause)
            for block in re.findall(r"(?s)<url>.*?</url>", _holen(adresse).text):
                ort = re.search(r"<loc>([^<]+)</loc>", block)
                stand = re.search(r"<lastmod>([^<]+)</lastmod>", block)
                url = html.unescape(ort.group(1)) if ort else ""
                if url.startswith(self.start) and self._begriff_in_adresse(url, e):
                    name = url[len(self.start):]
                    funde.append(Stelle(self.name, name, name.replace("-", " "), url=url,
                                        datum=stand.group(1)[:10] if stand else ""))
        funde.sort(key=lambda s: s.datum, reverse=True)
        return self._zeitraum(funde, tage)

    def _zeitraum(self, funde: list, tage: int) -> list:
        return funde

    def _begriff_in_adresse(self, url: str, e) -> bool:
        adresse = url[len(self.start):].lower()
        for b in e.suchbegriffe:
            # Umlaute stehen je nach Portal als "ae" oder als "a" in der Adresse.
            ohne = unicodedata.normalize("NFKD", b).encode("ascii", "ignore").decode()
            for form in (normal(b), normal(ohne)):
                if form and all(w in adresse for w in form.split()):
                    return True
        return False

    def ergaenzen(self, s: Stelle) -> None:
        d = self._jobposting(_holen(s.url).text)
        time.sleep(self.pause)
        orte = d.get("jobLocation") or {}
        orte = orte if isinstance(orte, list) else [orte]
        ort = orte[0] if orte else {}
        s.titel = ohne_html(html.unescape(d.get("title") or s.titel))
        s.firma = (d.get("hiringOrganization") or {}).get("name") or ""
        s.ort = (ort.get("address") or {}).get("addressLocality") or ""
        s.beschreibung = ohne_html(html.unescape(d.get("description") or ""))
        s.datum = (d.get("datePosted") or s.datum)[:10]
        s.remote = d.get("jobLocationType") == "TELECOMMUTE"
        geo = ort.get("geo") or {}
        s.lage = None
        if geo.get("latitude") and geo.get("longitude"):
            s.lage = (float(geo["latitude"]), float(geo["longitude"]))
        art = d.get("employmentType") or []
        s.arten = [art] if isinstance(art, str) else art

    @staticmethod
    def _jobposting(seite: str) -> dict:
        for block in re.findall(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", seite):
            try:
                daten = json.loads(block)
            except ValueError:
                continue
            for d in daten if isinstance(daten, list) else [daten]:
                if isinstance(d, dict) and d.get("@type") == "JobPosting":
                    return d
        raise QuellenFehler("Anzeige ohne lesbare Daten", 404)

    def passt(self, s: Stelle, e, zentrum) -> bool:
        if not begriff_im_titel(s.titel, e):
            return False
        gesucht = {a for z in e.arbeitszeit for a in ARTEN[z]}
        bekannt = set(s.arten) & {"FULL_TIME", "PART_TIME"}
        if gesucht and bekannt and not gesucht & bekannt:
            return False
        if s.remote and e.remote:
            return True
        return not (zentrum and s.lage) or entfernung(zentrum, s.lage) <= e.umkreis


class Oberfrankenjobs(Sitemapquelle):
    name = "oberfrankenJOBS"
    start = "https://oberfrankenjobs.de/job/"
    sitemaps = tuple(f"https://oberfrankenjobs.de/default_oberfranken/sitemap.xml?page={n}"
                     for n in (1, 2))
    braucht_ort = True
    # 10 Sekunden Abstand verlangt die robots.txt. Das Datum in der Sitemap ist dort kein
    # Anzeigendatum, deshalb zählt nur, ob die Anzeige schon bekannt ist.


class Remotely(Sitemapquelle):
    name = "remotely.de"
    start = "https://www.remotely.de/job/"
    sitemaps = ("https://www.remotely.de/sitemap-jobs.xml",)
    pause = 3
    hoechstens = 60

    def _zeitraum(self, funde: list, tage: int) -> list:
        ab = (datetime.now() - timedelta(days=tage)).strftime("%Y-%m-%d")
        return [s for s in funde if s.datum >= ab]

    def passt(self, s: Stelle, e, zentrum) -> bool:
        # Das Portal führt auch Stellen mit Bürotagen, ohne Koordinaten und Homeoffice-Anteil.
        s.fern = bool(not s.remote and e.ort and normal(e.ort) not in normal(s.ort))
        return super().passt(s, e, zentrum)


class Remotive:
    name = "Remotive"
    ERLAUBT = ("germany", "europe", "worldwide", "emea", "anywhere", "eu", "dach")

    def suchen(self, e, tage: int) -> list:
        funde = []
        for t in _json("https://remotive.com/api/remote-jobs").get("jobs") or []:
            gebiet = f" {normal(t.get('candidate_required_location'))} "
            if begriff_im_titel(t["title"], e) and any(f" {g} " in gebiet for g in self.ERLAUBT):
                funde.append(Stelle(
                    self.name, str(t["id"]), t["title"], t.get("company_name") or "", "",
                    t.get("url") or "", ohne_html(t.get("description")),
                    (t.get("publication_date") or "")[:10], t.get("salary") or "", True))
        return funde


class Jobicy:
    name = "Jobicy"

    def suchen(self, e, tage: int) -> list:
        daten = _json("https://jobicy.com/api/v2/remote-jobs", {"count": 100, "geo": "germany"})
        return [Stelle(self.name, str(t["id"]), html.unescape(t["jobTitle"]),
                       html.unescape(t.get("companyName") or ""), "", t.get("url") or "",
                       ohne_html(t.get("jobDescription")), (t.get("pubDate") or "")[:10], "", True)
                for t in daten.get("jobs") or [] if begriff_im_titel(html.unescape(t["jobTitle"]), e)]
