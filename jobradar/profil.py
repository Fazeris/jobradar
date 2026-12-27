"""Lebenslauf und LinkedIn-Export (PDF) auslesen, einfache Vorschläge ohne KI."""
import re

from .modell import normal

BERUF = re.compile(
    r"\b(?:[A-ZÄÖÜ][\w-]+[ -])?[A-ZÄÖÜ]?[\w-]*(?:entwickler|designer|gestalter|manager|berater|"
    r"kaufmann|kauffrau|developer|engineer|consultant|administrator|techniker|mechaniker|"
    r"informatiker|redakteur|assistent|agent|sachbearbeiter|leiter)(?:in)?\b", re.I)
KENNTNISSE = """HTML;CSS;JavaScript;TypeScript;PHP;Python;Java;C#;SQL;React;Vue;Angular;Node.js;
WordPress;TYPO3;Shopify;Figma;Photoshop;Illustrator;InDesign;Webdesign;UX;UI;SEO;SEA;Google Ads;
Google Analytics;Social Media;Content Marketing;Marketing;Vertrieb;Kundenservice;Kundenbetreuung;
Telefonie;CRM;Salesforce;HubSpot;SAP;Excel;Word;PowerPoint;MS Office;Buchhaltung;DATEV;
Projektmanagement;Scrum;Jira;Git;Docker;Linux;Azure;AWS;Automatisierung;KI;Datenschutz;
Teamleitung;Schulung;Englisch;Russisch;Französisch;Spanisch""".replace("\n", "").split(";")


def pdf_text(datei: str) -> str:
    from pypdf import PdfReader
    text = "\n".join(s.extract_text() or "" for s in PdfReader(datei).pages).strip()
    if len(text) < 50:
        raise ValueError("In der PDF ist kein lesbarer Text, vermutlich ein Scan.")
    return text


def vorschlag(text: str) -> tuple:
    berufe = {}
    for t in BERUF.findall(text):
        t = " ".join(t.split())
        if len(t) > 5:
            berufe.setdefault(normal(t), t)
    alles = f" {normal(text)} "
    return list(berufe.values())[:8], [k for k in KENNTNISSE if f" {normal(k)} " in alles]


VORLAGEN = {
    "Kundenservice": ["Kundenberater", "Kundenbetreuer", "Kundenservice", "Customer Support", "Customer Success",
                      "Servicecenter"],
    "Vertrieb": ["Vertriebsinnendienst", "Sales Manager", "Vertriebsmitarbeiter", "Account Manager"],
    "Büro und Verwaltung": ["Sachbearbeiter", "Bürokraft", "Verwaltungsangestellter", "Verwaltungskraft",
                            "Serviceeinheit", "Sekretär", "Bürosachbearbeiter"],
    "IT-Ausbildung": ["Fachinformatiker", "Digitalisierungsmanagement", "IT-System-Management", "IT-Systemkaufmann"],
    "Web und Medien": ["Webdesigner", "Webentwickler", "Mediengestalter", "Content Manager", "SEO Manager",
                       "Social Media Manager"],
    "Videoschnitt": ["Cutter", "Video Editor", "Videoproducer"],
}


def kontakt(text: str) -> dict:
    """Name und Kontaktdaten aus dem Lebenslauf, nur als Vorschlag zum Prüfen."""
    muster = {
        "name": r"\A\s*((?:[A-ZÄÖÜ][a-zäöüß]+[ -]){1,3}[A-ZÄÖÜ][a-zäöüß]+)(?=[A-ZÄÖÜ\n]|$)",
        "strasse": r"(?m)^\s*([A-ZÄÖÜ][\wäöüß. -]*(?i:stra(?:ß|ss)e|str\.|weg|platz|allee|gasse|ring) \d+ ?[a-z]?)\b",
        "plz_ort": r"\b(\d{5} [A-ZÄÖÜ][a-zäöüß]+(?:[ -][A-ZÄÖÜ][a-zäöüß]+)*)",
        "telefon": r"((?:\+49|\b0)[\d /()-]{7,}\d)",
        "mail": r"([\w.+-]+@[\w-]+\.[\w.]+\w)",
    }
    treffer = {k: re.search(m, text) for k, m in muster.items()}
    return {k: t.group(1).strip() for k, t in treffer.items() if t}
