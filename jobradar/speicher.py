"""SQLite-Datenbank mit allen Funden und ihrem Status."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .modell import Stelle

STATUS = ("neu", "interessant", "beworben", "antwort", "absage", "ausgeblendet")
NOTE = "COALESCE(ki_note, wort_note)"


class Speicher:
    def __init__(self, datei: Path):
        self.datei = str(datei)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS stellen (
                id INTEGER PRIMARY KEY, schluessel TEXT UNIQUE, quelle TEXT, quelle_id TEXT,
                titel TEXT, firma TEXT, ort TEXT, url TEXT, beschreibung TEXT, datum TEXT,
                gehalt TEXT, remote INTEGER, gefunden TEXT, wort_note INTEGER DEFAULT 0,
                ki_note INTEGER, grund TEXT DEFAULT '', status TEXT DEFAULT 'neu',
                gemeldet INTEGER DEFAULT 0)""")
            # Abgerufene, aber verworfene oder doppelte Anzeigen, damit sie nicht erneut geladen werden
            db.execute("CREATE TABLE IF NOT EXISTS gesehen (quelle TEXT, quelle_id TEXT, "
                       "PRIMARY KEY (quelle, quelle_id))")
            db.execute("CREATE TABLE IF NOT EXISTS merker (name TEXT PRIMARY KEY, wert TEXT)")

    @contextmanager
    def _db(self):
        # Eigene Verbindung je Zugriff: Oberfläche und Scan laufen in verschiedenen Threads.
        db = sqlite3.connect(self.datei, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def bekannt(self, stelle: Stelle) -> bool:
        with self._db() as db:
            return db.execute(
                "SELECT 1 FROM stellen WHERE schluessel=? OR (quelle=? AND quelle_id=?) "
                "UNION SELECT 1 FROM gesehen WHERE quelle=? AND quelle_id=?",
                (stelle.schluessel, *[stelle.quelle, stelle.quelle_id] * 2)).fetchone() is not None

    def gesehen(self, quelle: str, ids: list) -> None:
        with self._db() as db:
            db.executemany("INSERT OR IGNORE INTO gesehen VALUES (?,?)", [(quelle, i) for i in ids])

    def neue_suche(self, kennung: str) -> None:
        """Andere Suche: wieder den vollen Zeitraum ansehen und Verworfenes neu prüfen."""
        with self._db() as db:
            db.execute("DELETE FROM merker WHERE name LIKE 'erfolg:%'")
            db.execute("DELETE FROM gesehen")
            db.execute("INSERT OR REPLACE INTO merker VALUES ('suchkennung',?)", (kennung,))

    def anlegen(self, s: Stelle, wort_note: int, grund: str) -> bool:
        with self._db() as db:
            cur = db.execute("""INSERT OR IGNORE INTO stellen
                (schluessel,quelle,quelle_id,titel,firma,ort,url,beschreibung,datum,gehalt,remote,
                 gefunden,wort_note,grund) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (s.schluessel, s.quelle, s.quelle_id, s.titel, s.firma, s.ort, s.url,
                 s.beschreibung, s.datum, s.gehalt, int(s.remote),
                 datetime.now().isoformat(timespec="seconds"), wort_note, grund))
            return cur.rowcount == 1

    def ohne_ki(self, limit: int) -> list:
        with self._db() as db:
            return db.execute("""SELECT * FROM stellen WHERE ki_note IS NULL AND status='neu'
                AND wort_note>=30 ORDER BY wort_note DESC, id DESC LIMIT ?""", (limit,)).fetchall()

    def ki_setzen(self, id_: int, note: int, grund: str) -> None:
        with self._db() as db:
            db.execute("UPDATE stellen SET ki_note=?, grund=? WHERE id=?", (note, grund, id_))

    def zu_melden(self, mindestnote: int) -> list:
        with self._db() as db:
            return db.execute(f"""SELECT *, {NOTE} AS note FROM stellen WHERE gemeldet=0
                AND status='neu' AND {NOTE}>=? ORDER BY note DESC""", (mindestnote,)).fetchall()

    def gemeldet(self, ids: list) -> None:
        with self._db() as db:
            db.executemany("UPDATE stellen SET gemeldet=1 WHERE id=?", [(i,) for i in ids])

    def liste(self, status: str = "", mindestnote: int = 0) -> list:
        wo, werte = f"{NOTE}>=?", [mindestnote]
        if status:
            wo += " AND status=?"
            werte.append(status)
        else:
            wo += " AND status<>'ausgeblendet'"
        with self._db() as db:
            return db.execute(f"SELECT *, {NOTE} AS note FROM stellen WHERE {wo} "
                              "ORDER BY note DESC, gefunden DESC LIMIT 1000", werte).fetchall()

    def eine(self, id_: int):
        with self._db() as db:
            return db.execute(f"SELECT *, {NOTE} AS note FROM stellen WHERE id=?",
                              (id_,)).fetchone()

    def status_setzen(self, id_: int, status: str) -> None:
        if status not in STATUS:
            raise ValueError(status)
        with self._db() as db:
            db.execute("UPDATE stellen SET status=? WHERE id=?", (status, id_))

    def merker(self, name: str, standard: str = "") -> str:
        with self._db() as db:
            zeile = db.execute("SELECT wert FROM merker WHERE name=?", (name,)).fetchone()
        return zeile["wert"] if zeile else standard

    def merken(self, name: str, wert: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO merker VALUES (?,?)", (name, wert))
