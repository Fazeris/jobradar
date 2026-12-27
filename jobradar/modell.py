"""Eine Stelle, einheitlich über alle Quellen."""
import html
import re
from dataclasses import dataclass, field


@dataclass
class Stelle:
    quelle: str
    quelle_id: str
    titel: str
    firma: str = ""
    ort: str = ""
    url: str = ""
    beschreibung: str = ""
    datum: str = ""
    gehalt: str = ""
    remote: bool = False
    fern: bool = False  # außerhalb des Umkreises und nicht sicher remote, senkt die Note
    lage: tuple | None = None  # Breite, Länge
    arten: list = field(default_factory=list)  # FULL_TIME, PART_TIME

    @property
    def schluessel(self) -> str:
        """Gleicher Titel, gleiche Firma, gleicher Ort = gleiche Stelle, egal aus welcher Quelle."""
        firma = re.sub(r"\b(gmbh|ag|kg|co|se|ug|mbh|e v|ohg)\b", " ", normal(self.firma))
        titel = normal(re.sub(r"\([^)]*\)", " ", self.titel))
        ort = normal(re.split(r"[,(/]", self.ort)[0])
        ort = re.sub(r"^\d+\s*", "", ort)
        if not firma.strip():
            return f"{self.quelle}|{self.quelle_id}"
        return "|".join(" ".join(t.split()) for t in (titel, firma, ort))


GESCHLECHT = re.compile(r"\(?\b[mwfdxi](?:\s*[/|,*]\s*[mwfdxi]){1,3}\b\)?\*?|\((?:all genders?|gn|divers)\)", re.I)


def kurztitel(titel: str, firma: str = "") -> str:
    """Stellentitel, wie man ihn in einem Brief schreibt: ohne „(m/w/d)“, ohne vorangestellte Firma, ohne Strich am Ende."""
    kurz = titel.strip()
    if firma and kurz.lower().startswith(firma.lower() + ":"):
        kurz = kurz[len(firma) + 1:]
    kurz = " ".join(GESCHLECHT.sub(" ", kurz).split())
    return re.sub(r" ([,.])", r"\1", kurz).strip(" -–|,:") or titel


def normal(text: str) -> str:
    text = (text or "").lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", text).split())


def ohne_css(text: str) -> str:
    """Manche Anzeigen bringen Gestaltungscode als sichtbaren Text mit, „align-content“ wäre sonst ein Schlagwort."""
    if "{" not in text:
        return text
    text = re.sub(r"(?m)(?:^|(?<=\}))[^{}\n]*\{\s*[a-z-]+\s*:[^{}]*\}", "", text)
    text = re.sub(r"(?m)^\s*@(?:import [^\n]*|[a-z-]+[^{}\n]*\{\s*\})", "", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def ohne_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return ohne_css(re.sub(r"\s*\n\s*(\n\s*)*", "\n", text).strip())
