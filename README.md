# Jobradar

Windows-Programm, das alle 12 Stunden Stellenportale durchsucht, neue Stellen mit dem eigenen Profil abgleicht und passende meldet.

## Quellen in Version 1
- Bundesagentur für Arbeit, Stellen und Ausbildungen (Schnittstelle ohne offizielle Zusage, kann sich ändern)
- oberfrankenJOBS.de und remotely.de: Stellenliste aus der Sitemap, abgerufen werden nur Anzeigen mit passendem Titel, mit Pause (10 und 3 Sekunden)
- Remotive und Jobicy (Remote, vor allem englische Titel)
- Arbeitnow (viele Stellen im Ausland, für Kronach meist nur Remote-Stellen interessant)
- Adzuna, sobald ein eigener kostenloser Schlüssel eingetragen ist

We Work Remotely ist bewusst nicht dabei, die Bedingungen schließen Jobsuch-Dienste aus. LinkedIn, Indeed, StepStone und Xing werden nicht ausgelesen. Bewerbungen über Indeed, StepStone und LinkedIn erkennt das Programm an den Bestätigungsmails im Postfach.

## Installieren
1. [Jobradar.exe laden](https://github.com/Fazeris/jobradar/releases/latest/download/Jobradar.exe).
2. Doppelklicken und das Einrichten bestätigen. Das Programm legt sich nach `%LOCALAPPDATA%\Programs\Jobradar`, dazu Desktop-Symbol und Autostart. Die Datei ist nicht signiert, Windows kann beim ersten Start warnen.
3. „Einstellungen“, „Unterlagen“: ZIP mit Lebenslauf, Zeugnissen und Unterschrift einlesen oder ins Fenster ziehen. Die Suchbegriffe schlägt das Programm daraus vor.
4. „Einstellungen“, „Suche“: Ort, Umkreis, Homeoffice, Ausschlüsse, Jobbörsen. Änderungen gelten sofort.

Bei jedem Start sucht Jobradar nach einer neueren Fassung, prüft sie und ersetzt sich selbst. Das geht nur, solange dieses Repo öffentlich ist. Die laufende Version steht unter „Einstellungen“, „Programm“.

Beim Schließen läuft das Programm neben der Uhr weiter. Bei ausgeschaltetem PC wird nicht gesucht, verpasste Suchen werden nachgeholt.

## Bedienung
- **Stellen**: Liste mit Note, Filtern und Suche, daneben Anzeige, Begründung der Note, Notiz und Verlauf. Rechtsklick auf eine oder mehrere Stellen: Mappe bauen, bewerben, Status, kopieren, Firma merken oder verwerfen. Verwerfen geht auch mit dem Kreuz in der Zeile, dem Knopf oder Entf.
- **Bewerbungen**: Tafel von „Vorgemerkt“ bis „Absage“, Karten lassen sich ziehen.
- **Mappen**: fertige PDFs ansehen, drei Fassungen vergleichen, Anschreiben mit Rechtschreibprüfung, Lebenslauf, Aufbau und Aussehen ändern. Die Auswahl oben trennt offene, beworbene und nicht mehr ausgeschriebene. Im Explorer gelöschte Ordner verschwinden, zurückgeholte kommen wieder dazu.
- **Postfach**: gefundene Bewerbungsmails, zugeordnet zur Stelle.
- Tasten: F5 suchen, Strg+N eigene Stelle, Strg+F Suche, Strg+1 bis 6 Seiten.

## Schon beworben?
Unter „Einstellungen“, „Konten“ Gmail-Adresse und ein [App-Passwort](https://myaccount.google.com/apppasswords) eintragen (setzt die Zwei-Faktor-Anmeldung voraus). Jobradar liest per IMAP nur lesend Bewerbungsmails der letzten zwölf Monate und erkennt Stellen über die Referenznummer der Arbeitsagentur oder über Firma und Titel. Eindeutige Einladungen und Absagen setzen den Status. Bestätigungen und Absagen von Indeed und StepStone werden eigene Einträge oder ändern den Stand der passenden Stelle; für LinkedIn ist das Mailformat noch nicht an echten Mails geprüft. Auszüge dieser Mails liegen nur in der lokalen Datenbank.

## Noch online? An welche Adresse?
Nach jeder Suche, vor dem Bauen einer Mappe und beim Öffnen von „Bewerben“ prüft das Programm, ob die Anzeige noch da ist. „Nicht mehr online“ heißt: Die Arbeitsagentur kennt die Nummer nicht mehr, die Seite der Anzeige ist gelöscht, abgelaufen oder nennt die Stelle besetzt. Ist die Seite nur nicht erreichbar, ändert sich nichts. Verschwundene neue Stellen fallen aus der Liste und stehen unter dem Status „Nicht mehr online“. Ob eine Firma intern schon jemanden hat, während die Anzeige noch läuft, lässt sich nicht erkennen.

Die Mailadresse kommt aus der Anzeige, sonst von der Seite der Firma (Karriere, Kontakt, Impressum). Geraten wird keine: Die Adresse muss dort stehen und die Seite zur Firma passen. Der Fundort steht dabei. Kontaktdaten hinter dem Captcha der Arbeitsagentur werden nicht ausgelesen.

## Bewerbungsmappe
„Mappe bauen“ fragt nach Inhalt, Reihenfolge, Stationen, Anrede und Design (drei Designs, fünf Farben, drei Schriften). Es schreibt Deckblatt, drei Fassungen des Anschreibens (Nachweis, Bezug, Knapp), einen passend geordneten Lebenslauf mit den belegten Schlagwörtern der Anzeige und auf Wunsch eine Profilseite, legt die Zeugnisse nach Stellentyp dazu und speichert drei fertige PDFs nach `Dokumente\Jobradar Bewerbungen`. Fassungen mit unbelegten Aussagen, Platzhaltern oder Überlänge werden nur empfohlen, wenn es keine bessere gibt.

Das geht ohne KI und ohne Kosten (`baukasten.py`: Textbausteine mit wörtlichen Angaben aus dem Lebenslauf). Mit einem eigenen kostenlosen [Gemini-Schlüssel](https://aistudio.google.com/apikey) schreibt Google Gemini die Texte freier. Gemini bekommt je Mappe höchstens drei Minuten, mit „Ohne Gemini fertig bauen“ geht es sofort weiter. Ist das Tageslimit erreicht oder Gemini nicht erreichbar, baut das Programm die Mappe mit Textbausteinen. Schlagwörter ohne Beleg im Lebenslauf werden angezeigt und nie behauptet.

## Bewerben
„Bewerben“ zeigt Empfänger, Betreff, Text und Anhang. Von dort: über Gmail senden, als Gmail-Entwurf ablegen oder im eigenen Mailprogramm öffnen. Ohne diesen Klick wird nichts verschickt. Ohne Antwort erinnert das Programm nach 14 Tagen ans Nachfassen.

## Daten
Alles liegt in `%LOCALAPPDATA%\Jobradar`, Schlüssel in der Windows-Anmeldeinformationsverwaltung. Suchbegriffe und Ort gehen an die Portale. Für die Mailsuche ruft das Programm Firmenseiten auf, ohne persönliche Angaben. Lebenslauftext ohne Adresse, Telefon und Mail sowie die Anzeige gehen nur bei hinterlegtem Gemini-Schlüssel an Google. Lebensläufe und Schlüssel gehören nicht in dieses Repo.

## Entwickeln
`pip install -r requirements.txt pytest`, dann `python start.py` oder `python -m pytest`.

Oberfläche: PySide6 und [QFluentWidgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets). Wegen deren Lizenz steht das Programm unter GPLv3. Schriften: Source Sans 3, Source Serif 4 und Lato (OFL). Wörterbuch: igerman98 von Björn Jacke (GPL 2 oder 3), geprüft mit spylls.

Jeder Push baut, testet und veröffentlicht eine neue Fassung, die beim nächsten Start auf dem PC ankommt. Mit `[probe]` in der Commit-Nachricht wird nur gebaut und getestet.
