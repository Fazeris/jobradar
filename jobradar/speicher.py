"""SQLite-Datenbank mit allen Funden und ihrem Status."""
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .modell import Stelle, ohne_css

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
            da = {z["name"] for z in db.execute("PRAGMA table_info(stellen)")}
            for spalte, art in (("bewerbung", "TEXT DEFAULT ''"), ("mappe", "TEXT DEFAULT ''"),
                                ("fern", "INTEGER DEFAULT 0"), ("notiz", "TEXT DEFAULT ''"),
                                ("beworben_am", "TEXT DEFAULT ''"), ("kontakt", "TEXT DEFAULT ''"),
                                ("nachgefasst", "TEXT DEFAULT ''"), ("weg", "TEXT DEFAULT ''"),
                                ("geprueft", "TEXT DEFAULT ''"), ("online", "INTEGER DEFAULT 0"), ("mail", "TEXT DEFAULT ''"),
                                ("mail_quelle", "TEXT DEFAULT ''")):
                if spalte not in da:
                    db.execute(f"ALTER TABLE stellen ADD COLUMN {spalte} {art}")
                    if spalte == "fern":
                        db.execute("UPDATE stellen SET fern=1 WHERE grund LIKE '%Außerhalb des Umkreises%'")
            db.execute("CREATE TABLE IF NOT EXISTS mails (uid INTEGER PRIMARY KEY, datum TEXT, "
                       "gesendet INTEGER, betreff TEXT, gegenueber TEXT, text TEXT, bewerbung INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS verlauf (stelle INTEGER, zeit TEXT, text TEXT)")
            db.execute("""UPDATE stellen SET beworben_am = substr(bewerbung,19,4)||'-'||substr(bewerbung,16,2)||'-'||
                substr(bewerbung,13,2) WHERE beworben_am='' AND bewerbung LIKE 'Beworben am __.__.____'""")
            db.execute("CREATE TABLE IF NOT EXISTS merker (name TEXT PRIMARY KEY, wert TEXT)")
            for z in db.execute("SELECT id, beschreibung FROM stellen WHERE beschreibung LIKE '%{%:%;%}%'").fetchall():
                sauber = ohne_css(z["beschreibung"])
                if sauber != z["beschreibung"]:
                    db.execute("UPDATE stellen SET beschreibung=? WHERE id=?", (sauber, z["id"]))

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
                "SELECT 1 FROM stellen WHERE (schluessel=? AND weg='') OR (quelle=? AND quelle_id=?) "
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
                 gefunden,wort_note,grund,fern) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (s.schluessel, s.quelle, s.quelle_id, s.titel, s.firma, s.ort, s.url,
                 s.beschreibung, s.datum, s.gehalt, int(s.remote),
                 datetime.now().isoformat(timespec="seconds"), wort_note, grund, int(s.fern)))
            if cur.rowcount == 1:
                return True
            # Gleiche Stelle neu ausgeschrieben, nachdem die alte Anzeige verschwunden war
            alt = db.execute("SELECT id FROM stellen WHERE schluessel=? AND weg<>'' AND quelle_id<>?", (s.schluessel, s.quelle_id)).fetchone()
            if alt:
                db.execute("""UPDATE stellen SET quelle=?, quelle_id=?, url=?, beschreibung=?, datum=?, gehalt=?, weg='', geprueft='',
                    mail='', mail_quelle='' WHERE id=?""", (s.quelle, s.quelle_id, s.url, s.beschreibung, s.datum, s.gehalt, alt["id"]))
                self._notieren(db, alt["id"], "Wieder ausgeschrieben")
            return bool(alt)

    # Anzeige noch da, Mailadresse -----------------------------------------
    def online_setzen(self, id_: int, da: bool | None) -> bool:
        """da: None heißt nicht feststellbar, dann bleibt der alte Stand. True, wenn die Anzeige neu verschwunden ist."""
        jetzt = datetime.now().isoformat(timespec="seconds")
        with self._db() as db:
            alt = db.execute("SELECT weg FROM stellen WHERE id=?", (id_,)).fetchone()
            if not alt:
                return False
            db.execute("UPDATE stellen SET geprueft=?, online=? WHERE id=?", (jetzt, bool(da), id_))
            if da is None or bool(alt["weg"]) == (not da):
                return False
            db.execute("UPDATE stellen SET weg=? WHERE id=?", ("" if da else jetzt, id_))
            self._notieren(db, id_, "Anzeige ist wieder online" if da else "Anzeige ist nicht mehr online")
            return not da

    def mail_setzen(self, id_: int, mail: str, quelle: str) -> None:
        with self._db() as db:
            db.execute("UPDATE stellen SET mail=?, mail_quelle=? WHERE id=?", (mail, quelle, id_))

    def offene(self, mindestnote: int) -> list:
        """Noch nicht beworben und online, Vorgemerkte zuerst."""
        with self._db() as db:
            return db.execute(f"""SELECT *, {NOTE} AS note FROM stellen WHERE weg='' AND (status='interessant'
                OR (status='neu' AND {NOTE}>=?)) ORDER BY status='interessant' DESC, note DESC""", (mindestnote,)).fetchall()

    def ohne_ki(self, limit: int) -> list:
        with self._db() as db:
            return db.execute("""SELECT * FROM stellen WHERE ki_note IS NULL AND status='neu' AND weg=''
                AND wort_note>=30 ORDER BY wort_note DESC, id DESC LIMIT ?""", (limit,)).fetchall()

    def ki_setzen(self, id_: int, note: int, grund: str) -> None:
        with self._db() as db:
            db.execute("UPDATE stellen SET ki_note=?, grund=? WHERE id=?", (note, grund, id_))

    def zu_melden(self, mindestnote: int) -> list:
        with self._db() as db:
            return db.execute(f"""SELECT *, {NOTE} AS note FROM stellen WHERE gemeldet=0
                AND status='neu' AND weg='' AND {NOTE}>=? ORDER BY note DESC""", (mindestnote,)).fetchall()

    def gemeldet(self, ids: list) -> None:
        with self._db() as db:
            db.executemany("UPDATE stellen SET gemeldet=1 WHERE id=?", [(i,) for i in ids])

    def liste(self, status: str = "", mindestnote: int = 0) -> list:
        wo, werte = f"{NOTE}>=?", [mindestnote]
        if status == "weg":
            wo += " AND weg<>'' AND status<>'ausgeblendet'"
        elif status:
            wo += " AND status=? AND (status<>'neu' OR weg='')"
            werte.append(status)
        else:
            wo += " AND status<>'ausgeblendet' AND (status<>'neu' OR weg='')"
        with self._db() as db:
            return db.execute(f"SELECT *, {NOTE} AS note FROM stellen WHERE {wo} "
                              "ORDER BY note DESC, gefunden DESC", werte).fetchall()

    def neu_benoten(self, benote) -> None:
        """Nach geänderten Einstellungen. Bewertungen der KI und ihre Begründung bleiben."""
        with self._db() as db:
            for z in db.execute("SELECT * FROM stellen").fetchall():
                note, grund = benote(z)
                db.execute("UPDATE stellen SET wort_note=?, grund=CASE WHEN ki_note IS NULL THEN ? "
                           "ELSE grund END WHERE id=?", (note, grund, z["id"]))

    def mappe_setzen(self, id_: int, ordner: str) -> None:
        with self._db() as db:
            db.execute("UPDATE stellen SET mappe=? WHERE id=?", (ordner, id_))

    def eine(self, id_: int):
        with self._db() as db:
            return db.execute(f"SELECT *, {NOTE} AS note FROM stellen WHERE id=?",
                              (id_,)).fetchone()

    def status_setzen(self, id_: int, status: str, grund: str = "", tag: str = "") -> None:
        """tag: Tag der Bewerbung, sonst heute"""
        if status not in STATUS:
            raise ValueError(status)
        with self._db() as db:
            alt = db.execute("SELECT status FROM stellen WHERE id=?", (id_,)).fetchone()
            if not alt or alt["status"] == status:
                return
            db.execute("UPDATE stellen SET status=? WHERE id=?", (status, id_))
            if status == "beworben":
                db.execute("UPDATE stellen SET beworben_am=? WHERE id=? AND beworben_am=''",
                           (tag or datetime.now().date().isoformat(), id_))
            self._notieren(db, id_, grund or f"Status: {status}")

    def firma_setzen(self, id_: int, firma: str) -> None:
        with self._db() as db:
            db.execute("UPDATE stellen SET firma=? WHERE id=?", (firma, id_))

    @staticmethod
    def _notieren(db, id_: int, text: str) -> None:
        db.execute("INSERT INTO verlauf VALUES (?,?,?)", (id_, datetime.now().isoformat(timespec="seconds"), text))

    def eintragen(self, id_: int, text: str) -> None:
        with self._db() as db:
            self._notieren(db, id_, text)

    def verlauf(self, id_: int) -> list:
        with self._db() as db:
            return db.execute("SELECT zeit, text FROM verlauf WHERE stelle=? ORDER BY zeit DESC, rowid DESC",
                              (id_,)).fetchall()

    def feld_setzen(self, id_: int, feld: str, wert: str) -> None:
        if feld not in ("notiz", "kontakt", "nachgefasst"):
            raise ValueError(feld)
        with self._db() as db:
            db.execute(f"UPDATE stellen SET {feld}=? WHERE id=?", (wert, id_))

    def zahlen(self) -> dict:
        with self._db() as db:
            return {z["status"]: z["n"] for z in db.execute("SELECT status, COUNT(*) n FROM stellen WHERE status<>'neu' OR weg='' GROUP BY status")}

    def nachfassen(self, bis: str) -> list:
        """Beworben bis zu diesem Tag, ohne Antwort und noch nicht nachgefragt."""
        with self._db() as db:
            return db.execute(f"""SELECT *, {NOTE} AS note FROM stellen WHERE status='beworben' AND nachgefasst=''
                AND quelle NOT IN ('Indeed','StepStone','LinkedIn')
                AND beworben_am<>'' AND beworben_am<=? ORDER BY beworben_am DESC""", (bis,)).fetchall()

    # Postfach -------------------------------------------------------------
    def mail_uids(self) -> set:
        with self._db() as db:
            return {z["uid"] for z in db.execute("SELECT uid FROM mails")}

    def mails_anlegen(self, mails: list, leeren: bool) -> None:
        with self._db() as db:
            if leeren:
                db.execute("DELETE FROM mails")
            # Von anderen Mails bleibt nur die Nummer, damit sie nicht erneut geladen werden.
            db.executemany("INSERT OR REPLACE INTO mails VALUES (?,?,?,?,?,?,?)", [
                (m.uid, m.datum, int(m.gesendet), m.betreff, m.gegenueber, m.text, 1) if m.bewerbung
                else (m.uid, m.datum, 0, "", "", "", 0) for m in mails])

    def bewerbungsmails(self) -> list:
        with self._db() as db:
            return db.execute("SELECT * FROM mails WHERE bewerbung=1 "
                              "ORDER BY datum DESC, uid DESC").fetchall()

    def postfach_vergessen(self) -> None:
        with self._db() as db:
            db.execute("DELETE FROM mails")
            db.execute("DELETE FROM merker WHERE name='postfach'")

    def alle(self) -> list:
        with self._db() as db:
            return db.execute("SELECT * FROM stellen").fetchall()

    def bewerbung_setzen(self, s, hinweis: str, sicher: bool) -> bool:
        """True, wenn die Stelle dadurch auf „beworben“ wechselt."""
        # Nur beim ersten Erkennen, sonst würde eine Korrektur von Hand wieder überschrieben.
        wechsel = (sicher and s["status"] in ("neu", "interessant")
                   and not s["bewerbung"].startswith("Beworben"))
        with self._db() as db:
            db.execute("UPDATE stellen SET bewerbung=? WHERE id=?", (hinweis, s["id"]))
            if wechsel:
                db.execute("UPDATE stellen SET status='beworben' WHERE id=?", (s["id"],))
                self._notieren(db, s["id"], "Im Postfach als beworben erkannt")
            tag = re.fullmatch(r"Beworben am (\d\d)\.(\d\d)\.(\d{4})", hinweis)
            if tag:
                db.execute("UPDATE stellen SET beworben_am=? WHERE id=? AND beworben_am=''",
                           ("-".join(reversed(tag.groups())), s["id"]))
        return wechsel

    def merker(self, name: str, standard: str = "") -> str:
        with self._db() as db:
            zeile = db.execute("SELECT wert FROM merker WHERE name=?", (name,)).fetchone()
        return zeile["wert"] if zeile else standard

    def merken(self, name: str, wert: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO merker VALUES (?,?)", (name, wert))
