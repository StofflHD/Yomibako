# Roadmap

Stand: Version 0.4.0. Die Reihenfolge ist ein Vorschlag, Termine gibt es keine. Was schon fertig ist, steht im [Changelog](CHANGELOG.md).

## Bekannte Lücken

Kleinere Punkte, die im Alltag auffallen können.

- [ ] **Gleiche Serie lokal und auf dem NAS** erscheint zweimal. Ziel: in der Bibliothek zusammenfassen.
- [ ] **Nicht erreichbare Bücher kennzeichnen.** Ist das NAS aus, merkt man das erst beim Öffnen.
- [ ] **Hängendes NAS:** Antwortet eine NFS-Freigabe gar nicht mehr, bleibt der Scan stehen, bis sie zurück ist. Lokale Bücher sind davon nicht betroffen.
- [ ] **Alte Einträge aufräumen:** Gelöschte Bücher bleiben unsichtbar in der Datenbank, damit der Fortschritt bei einer Rückkehr noch da ist. Es fehlt ein Knopf zum endgültigen Entfernen.
- [ ] **Mehrteilige RAR-Archive** (`.part1.rar`) werden nicht unterstützt.
- [ ] **Browser-Tests in der CI:** Reader und Dateiverwaltung werden bisher nur von Hand im Browser geprüft.

## Als Nächstes

- [ ] **Zugriffsrechte:** pro Benutzer festlegen, welche Ordner sichtbar sind, dazu eine Altersfreigabe
- [ ] **PDF** lesen
- [ ] **Seitenübersicht** im Reader mit kleinen Vorschaubildern
- [ ] **Sichern und Wiederherstellen** in der Verwaltung, mit automatischer Sicherung der Datenbank
- [ ] **Installierbare Web-App (PWA)** mit Offline-Lesen einzelner Bände

## Später

- [ ] **Metadaten bearbeiten:** Titel, Autor, Beschreibung und Cover im Browser ändern
- [ ] **AniList:** Metadaten holen und Lesefortschritt übertragen, standardmäßig aus
- [ ] **OPDS und Mihon-Anbindung**, um in anderen Apps zu lesen
- [ ] **Leselisten** und Favoriten
- [ ] **Doppelte Dateien** finden
- [ ] **Englische Oberfläche**
- [ ] **CB7** (7-Zip-Archive)

## Bewusst nicht geplant

Yomibako soll schlank bleiben: ein Dienst, eine SQLite-Datei, keine Telemetrie.

- E-Books (EPUB)
- Bewertungen, Rezensionen und Empfehlungen
- Kobo-Sync und E-Mail-Versand an Geräte
- Herunterladen von Mangas aus dem Internet
- Archive mit Passwort
- Schreibzugriff auf `/mnt/manga`
