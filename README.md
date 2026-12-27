# Jobradar

Windows-Programm, das alle 12 Stunden Stellenportale durchsucht, neue Stellen mit dem eigenen Profil abgleicht und passende meldet.

## Quellen in Version 1
- Bundesagentur für Arbeit (Schnittstelle ohne offizielle Zusage, kann sich ändern)
- oberfrankenJOBS.de und remotely.de: Stellenliste aus der Sitemap, abgerufen werden nur Anzeigen mit passendem Titel, mit Pause (10 und 3 Sekunden)
- Remotive und Jobicy (Remote, vor allem englische Titel)
- Arbeitnow (viele Stellen im Ausland, für Kronach meist nur Remote-Stellen interessant)
- Adzuna, sobald ein eigener kostenloser Schlüssel eingetragen ist

We Work Remotely ist bewusst nicht dabei, die Bedingungen schließen Jobsuch-Dienste aus. LinkedIn, Indeed, StepStone und Xing werden nicht ausgelesen. Geplant ist, deren Job-Mails auszuwerten (Version 2). Danach folgen Anschreiben, Mappe und Statusliste (Version 3).

## Installieren
1. Unter „Releases“ beim neuesten Build `Jobradar.exe` laden.
2. Doppelklicken und das Einrichten bestätigen. Das Programm legt sich nach `%LOCALAPPDATA%\Programs\Jobradar`, dazu Desktop-Symbol und Autostart. Die Datei ist nicht signiert, Windows kann beim ersten Start warnen.
3. Reiter „Profil“: Lebenslauf und LinkedIn-PDF einlesen, Vorschläge prüfen, speichern.
4. Reiter „Suche“: Ort, Umkreis und Ausschlüsse festlegen, speichern.

Beim Schließen läuft das Programm neben der Uhr weiter. Bei ausgeschaltetem PC wird nicht gesucht, verpasste Suchen werden nachgeholt.

## Schon beworben?
Unter „Zugänge“ Gmail-Adresse und ein [App-Passwort](https://myaccount.google.com/apppasswords) eintragen (setzt die Zwei-Faktor-Anmeldung voraus). Jobradar liest per IMAP nur lesend Bewerbungsmails der letzten zwölf Monate und erkennt Stellen über die Referenznummer der Arbeitsagentur oder über Firma und Titel. Auszüge dieser Mails liegen nur in der lokalen Datenbank.

## Daten
Alles liegt in `%LOCALAPPDATA%\Jobradar`, Schlüssel in der Windows-Anmeldeinformationsverwaltung. Suchbegriffe und Ort gehen an die Portale. Profiltext und Anzeige gehen nur bei eingeschalteter KI-Bewertung an Anthropic. Lebensläufe und Schlüssel gehören nicht in dieses Repo.

## Entwickeln
`pip install -r requirements.txt pytest`, dann `python start.py` oder `python -m pytest`.
