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
