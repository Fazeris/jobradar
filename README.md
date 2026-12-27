# Jobradar

Windows-Programm, das alle 12 Stunden Stellenportale durchsucht, neue Stellen mit dem eigenen Profil abgleicht und passende meldet.

## Quellen in Version 1
- Bundesagentur für Arbeit, Stellen und Ausbildungen (Schnittstelle ohne offizielle Zusage, kann sich ändern)
- oberfrankenJOBS.de und remotely.de: Stellenliste aus der Sitemap, abgerufen werden nur Anzeigen mit passendem Titel, mit Pause (10 und 3 Sekunden)
- Remotive und Jobicy (Remote, vor allem englische Titel)
- Arbeitnow (viele Stellen im Ausland, für Kronach meist nur Remote-Stellen interessant)
- Adzuna, sobald ein eigener kostenloser Schlüssel eingetragen ist

We Work Remotely ist bewusst nicht dabei, die Bedingungen schließen Jobsuch-Dienste aus. LinkedIn, Indeed, StepStone und Xing werden nicht ausgelesen. Geplant ist, deren Job-Mails auszuwerten (Version 2).

## Installieren
1. [Jobradar.exe laden](https://github.com/Fazeris/jobradar/releases/latest/download/Jobradar.exe).
2. Doppelklicken und das Einrichten bestätigen. Das Programm legt sich nach `%LOCALAPPDATA%\Programs\Jobradar`, dazu Desktop-Symbol und Autostart. Die Datei ist nicht signiert, Windows kann beim ersten Start warnen.
3. Reiter „Profil“: Lebenslauf und LinkedIn-PDF einlesen, Vorschläge prüfen, speichern.
4. Reiter „Suche“: Ort, Umkreis und Ausschlüsse festlegen, speichern.

Bei jedem Start sucht Jobradar nach einer neueren Fassung, prüft sie und ersetzt sich selbst. Das geht nur, solange dieses Repo öffentlich ist. Die laufende Version steht links oben.

Beim Schließen läuft das Programm neben der Uhr weiter. Bei ausgeschaltetem PC wird nicht gesucht, verpasste Suchen werden nachgeholt.

## Schon beworben?
Unter „Zugänge“ Gmail-Adresse und ein [App-Passwort](https://myaccount.google.com/apppasswords) eintragen (setzt die Zwei-Faktor-Anmeldung voraus). Jobradar liest per IMAP nur lesend Bewerbungsmails der letzten zwölf Monate und erkennt Stellen über die Referenznummer der Arbeitsagentur oder über Firma und Titel. Auszüge dieser Mails liegen nur in der lokalen Datenbank.

## Bewerbungsmappe
Unter „Unterlagen“ Absender, Lebenslauf und Zeugnisse hinterlegen, am einfachsten als ZIP. „Mappe bauen“ schreibt Deckblatt, drei Fassungen des Anschreibens (Nachweis, Bezug, Knapp), eine Profilseite mit den Schlagwörtern der Anzeige und einen passend geordneten Lebenslauf, legt die Zeugnisse nach Stellentyp dazu und legt drei fertige PDFs nach `Dokumente\Jobradar Bewerbungen`. Fassungen mit unbelegten Aussagen, Platzhaltern oder Überlänge werden nur empfohlen, wenn es keine bessere gibt. Verschickt wird nichts.

Das geht ohne KI und ohne Kosten (`baukasten.py`: Textbausteine mit wörtlichen Angaben aus dem Lebenslauf). Mit Claude-Schlüssel unter „Zugänge“ schreibt Claude die Texte freier, zwei bis vier Anfragen je Mappe. Schlagwörter ohne Beleg im Lebenslauf werden angezeigt und nie behauptet.

## Daten
Alles liegt in `%LOCALAPPDATA%\Jobradar`, Schlüssel in der Windows-Anmeldeinformationsverwaltung. Suchbegriffe und Ort gehen an die Portale. Profiltext, Angaben und Anzeige gehen nur bei hinterlegtem Claude-Schlüssel an Anthropic. Lebensläufe und Schlüssel gehören nicht in dieses Repo.

## Entwickeln
`pip install -r requirements.txt pytest`, dann `python start.py` oder `python -m pytest`.
