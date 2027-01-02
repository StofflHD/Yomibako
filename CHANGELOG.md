# Änderungen

## 0.41.0

- Der Konverter hat eine zweite Ansicht **Erweitert umbenennen**: ganze Serien auf einmal umbenennen, Folgennummern bleiben erhalten und beginnen mit einer Null. Mit Vorschau für die Archive und für die Seiten darin.

## 0.40.1

- Fährt die Maus über ein Cover, erscheint der ganze Name, auch wenn er darunter gekürzt ist.

## 0.40.0

- In der Bibliothek steht am Ende der Liste der Knopf „Zum Anfang“.

## 0.39.0

- **Verwaltung → Bereinigen** entfernt Mangas und Comics, die nicht mehr verfügbar sind. Das geht jetzt auch, wenn der ganze Medienordner weg ist, etwa nach einem Umzug auf ein anderes NAS. Vorher entsteht eine Sicherung, Dateien werden nicht gelöscht.

## 0.38.0

- Reggae One nur noch für Logo und Überschriften. Alles andere steht in M PLUS Rounded 1c, das ist in langen Listen besser lesbar.

## 0.37.0

- Neue Schrift für die ganze Oberfläche: Reggae One, auch für japanische Titel. Sie wird mitgeliefert, es wird nichts aus dem Internet geladen.

## 0.36.0

- Der Konverter benennt auf Wunsch auch die Archive um: `SERIE - TITEL (VERLAG, ERSCHEINUNGSJAHR).cbz`, mit Feldern und Vorschau. Ändert sich nur der Name, bleiben Lesestand und Lesezeichen erhalten.

## 0.35.0

- Grand Comics Database als zweite Quelle für Comics, auch für deutsche Ausgaben. Geht ohne Konto; mit kostenlosem Konto sind mehr Abfragen erlaubt.
- Beim Zuordnen Quelle und Sprache der Ausgabe wählen.
- Ist das Kontingent einer Quelle aufgebraucht, geht das Zuordnen später dort weiter, wo es aufgehört hat.

## 0.34.0

- Angaben zu Büchern bearbeiten: alle Felder aus `ComicInfo.xml`, einzeln oder für die ganze Serie. Leser können sie ansehen.
- Comicdaten von Comic Vine: Hefte automatisch über Name, Nummer und Cover zuordnen oder selbst auswählen. Braucht einen kostenlosen Schlüssel.
- Angaben als `ComicInfo.xml` in lokale CBZ schreiben und Dateien danach benennen. Dateien auf dem NAS bleiben unverändert.
- US-Comics, die das Startjahr als Band eintragen, heißen „Nr. 12“ statt „Band 2016, Kapitel 12“, und die Serie trägt das Jahr im Namen.
- Beim ersten Scan nach dem Update liest Yomibako Bücher mit `ComicInfo.xml` einmal neu ein.

## 0.33.0

- Das Setup fragt nach der Größe der Festplatte und nach dem Arbeitsspeicher. Die Vorschläge bleiben 4 GB und 512 MB. Ohne Fragen geht es mit `YB_DISK` und `YB_RAM`.

## 0.32.0

- Der Konverter benennt auf Wunsch die Seiten nach dem Archiv: `Band 1.cbz` enthält danach `Band 1 - 001.jpg`, `Band 1 - 002.jpg` und so weiter. Die Reihenfolge bleibt gleich.
- Umbenannte Seiten sind in Yomibako sofort lesbar, auch vor dem nächsten Scan.

## 0.31.0

- Yomibako Konverter für Windows: wandelt CBR und CB7 verlustfrei in CBZ um und verkleinert vorhandene CBZ verlustfrei. Anleitung in [konverter/README.md](konverter/README.md).
- Wird aus einer CBR- oder CB7-Datei eine CBZ mit demselben Namen, bleiben Lesestand, Lesezeichen und Listen erhalten.

## 0.30.0

- Auch die Bibliothek zeigt Mangas und Comics getrennt untereinander, mit Suche, Filter und Sortierung für beide.

## 0.29.0

- Server-Einstellungen in der Verwaltung: Alle Werte aus `/etc/yomibako.env` anzeigen und im Browser ändern. Yomibako startet dabei selbst neu. Nur der Datenordner bleibt der `.env` vorbehalten.
- Ein neuer Reverse Proxy lässt sich mit einem Knopf eintragen.
- `yomibako settings-reset` verwirft die Änderungen, falls Yomibako danach nicht mehr erreichbar ist.

## 0.28.0

- Die Startseite zeigt die neuesten Mangas und Comics in zwei Zeilen untereinander statt in Spalten.
- Fußzeile mit der Version von Yomibako

## 0.27.0

- Lose Bücher in Ordnern wie `Comics` oder `Manga` erscheinen auch in der Bibliothek einzeln statt als eine gemeinsame Serie. Lesestände und Lesezeichen bleiben erhalten.

## 0.26.0

- Die Startseite zeigt unter „Neu hinzugefügt“ die sieben neuesten Mangas und die sieben neuesten Comics in zwei Spalten. Lose Bücher in Ordnern wie `Comics` oder `Manga` erscheinen dort einzeln.
- Ob eine Serie ein Comic ist, erkennt Yomibako schon kurz nach dem Einlesen statt erst beim Öffnen.
- Auch Ordner namens `Comic's` und `Manga's` werden erkannt.

## 0.25.0

- Comics: Yomibako erkennt beim ersten Öffnen, ob eine Serie ein Comic ist, und blättert dann von links nach rechts. Die Leserichtung lässt sich je Serie unter „Bearbeiten“ festlegen.

## 0.24.0

- Papierkorb: Gelöschte lokale Dateien bleiben 30 Tage liegen und lassen sich samt Lesestand wiederherstellen.

## 0.23.0

- In der Verwaltung wählen, ob Serien das Cover von AniList oder das aus dem Buch zeigen.

## 0.22.0

- Ordner lassen sich schon vor dem Hochladen umbenennen.

## 0.21.0

- Mehrere Ordner zusammen hochladen: Nach der Auswahl lassen sich weitere Ordner dazunehmen und einzelne Unterordner an- und abhaken.

## 0.20.0

- NFS: Unter „Verwaltung → NAS“ geht neben SMB jetzt auch eine NFS-Freigabe (Version 3), ebenfalls direkt, nur lesend und ohne Einhängen.
- Ganze Dateien kommen über SMB schneller an.

## 0.19.0

- NAS im Browser einrichten: Unter „Verwaltung → NAS“ Adresse, Freigabe, Ordner und Zugangsdaten eintragen. Yomibako liest die SMB-Freigabe direkt und nur lesend, der Container muss nichts einhängen. Ein eingehängter Ordner geht weiterhin.

## 0.18.0

- Kleinere Bilder: im Reader unter „Ansicht“ je Gerät einschaltbar, gilt auch beim Offline-Speichern
- Die Seite einer Serie zeigt Lücken, etwa „Band 4 fehlt“
- Serien ausblenden, für sich selbst und auch direkt unter „Als Nächstes“
- Behoben: In Leselisten sprang die Reihenfolge zurück, wenn man direkt nach dem Entfernen eines Bandes verschob

## 0.17.0

- Titel, Autor, Beschreibung und Cover einer Serie im Browser bearbeiten, auch die Übersetzungen von AniList
- Favoriten und Leselisten mit Bänden aus beliebigen Serien; beim Lesen geht es in der Reihenfolge der Liste weiter
- Doppelte Dateien auf dem NAS finden, nur zur Ansicht
- CB7 und 7z lesen

## 0.16.0

- Beschreibungen von AniList erscheinen auf Deutsch, wenn Yomibako auf Deutsch steht. Übersetzt wird im Browser des Admins, das Original bleibt abrufbar.

## 0.15.0

- Yomibako auf Englisch. Die Sprache lässt sich unter „Konto“ oder „Einstellungen“ wählen, sonst gilt die des Browsers.

## 0.14.0

- Reader: Helligkeit und Sepia, einstellbar je Gerät
- „Neu“-Hinweis an Bänden, die in einer angefangenen Serie dazukommen

## 0.13.0

- Metadaten von AniList: Beschreibung, Autor, Genres und Cover holen, Treffer selbst bestätigen. Standardmäßig aus.

## 0.12.0

- Yomibako lässt sich als App installieren (braucht HTTPS)
- Bücher zum Offline-Lesen auf dem Gerät speichern; der Lesestand wird nachgetragen, sobald der Server wieder erreichbar ist

## 0.11.0

- PDF lesen, mit allen Funktionen des Readers

## 0.10.0

- Geschützte Ordner: Unter Verwaltung → Zugriff festlegen, welche Konten einen Ordner sehen
- Schalter „Lesen nur mit Anmeldung“, standardmäßig aus
- Lesestand eines Browsers beim Anmelden oder später unter „Konto“ ins eigene Konto übernehmen
- Behoben: Die Bibliotheksseite fragte die Serienliste ständig neu ab

## 0.9.0

- „Weiterlesen“ auf der Startseite lässt sich bearbeiten: Bücher ausblenden, als gelesen markieren oder den Fortschritt zurücksetzen

## 0.8.0

- Reader: Ränder abschneiden, einstellbar je Serie. Doppelseiten bleiben dabei gleich groß, Seitenzahlen und Bilder werden nie angeschnitten.
- Reader: Doppelseiten um eine Seite versetzen, wenn die Paare nicht zusammenpassen
- Reader: Seitenübersicht mit Vorschaubildern und markierten Lesezeichen

## 0.7.0

- Sicherung in der Verwaltung: Lesestände, Lesezeichen und Konten werden täglich automatisch gesichert und lassen sich herunterladen und wiederherstellen
- Zweiter Ablageort für Sicherungen über `YOMIBAKO_BACKUP_COPY_DIR`, etwa auf dem NAS

## 0.6.0

- Unter „Dateien“ lassen sich ganze Ordner samt Unterordnern hochladen, per Knopf oder Drag & Drop. Ordner mit Einzelbildern gehen auch.
- Schon vorhandene Dateien werden dabei übersprungen, ein abgebrochener Ordner lässt sich also einfach erneut hochladen

## 0.5.0

**Achtung, neues Verhalten:** Lesen geht jetzt ohne Anmeldung. Wer die Adresse erreicht, kann alle Mangas lesen. Dateien und Verwaltung bleiben geschützt.

- Jeder Browser bekommt automatisch einen eigenen Lesestand mit Lesezeichen. Konten gibt es weiter, etwa für denselben Lesestand auf mehreren Geräten.
- Anleitung für Reverse Proxys. Die Verwaltung meldet, wenn der Proxy noch nicht eingetragen ist.
- Dieselbe Serie auf dem NAS und im lokalen Ordner erscheint nur noch einmal, doppelte Bände ebenso
- Bücher, die gerade nicht erreichbar sind, werden gekennzeichnet
- Ein hängendes NAS blockiert den Scan nicht mehr. Ist es zurück, wird von allein neu gescannt.
- Verschwundene Bücher lassen sich in der Verwaltung endgültig entfernen
- Mehrteilige RAR-Archive (`.part1.rar` und `.r00`)
- Browser-Tests in der CI

## 0.4.0

- Neuer Bereich „Dateien“ für lokale Bücher: Ordner anlegen, verschieben, umbenennen, löschen und direkt in Ordner hochladen
- Beim Verschieben bleiben Fortschritt, Lesezeichen und Reader-Einstellungen erhalten
- Roadmap mit den offenen Punkten

## 0.3.1

- CBR-Dateien mit Steuerzeichen im Inhaltsverzeichnis lassen sich öffnen (Meldung „Invalid control character“)

## 0.3.0

- Upload in der Verwaltung, mit eigenem lokalen Ordner neben `/mnt/manga`
- Ein ausgeschaltetes NAS hält das Einlesen der Uploads nicht auf

## 0.2.0

- Einfaches Setup auf dem Proxmox-Host mit `install.sh`, dazu `--update` und `--uninstall`
- Befehl `update` im Container
- CBR und RAR (Version 4 und 5), auch wenn die Dateiendung nicht zum Inhalt passt
- Unlesbare Bücher werden beim Start und bei „Jetzt scannen“ erneut geprüft

## 0.1.0

- Erste Version
