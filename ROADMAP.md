# Roadmap

Stand: Version 0.6.0. Die Reihenfolge ist ein Vorschlag, Termine gibt es keine. Was schon fertig ist, steht im [Changelog](CHANGELOG.md).

## Als Nächstes

- [ ] **Geschützte Ordner:** Lesen geht ohne Anmeldung. Einzelne Ordner, etwa mit Altersfreigabe, sollen nur für bestimmte Konten sichtbar sein.
- [ ] **Schalter „Lesen nur mit Anmeldung“** in der Verwaltung, standardmäßig aus. Konten und Lesestände bleiben beim Umschalten erhalten.
- [ ] **Lesestand mitnehmen:** Fortschritt und Lesezeichen eines Browsers beim Anmelden ins Konto übernehmen
- [ ] **PDF** lesen
- [ ] **Seitenübersicht** im Reader mit kleinen Vorschaubildern
- [ ] **Sichern und Wiederherstellen** in der Verwaltung, mit automatischer Sicherung der Datenbank
- [ ] **Installierbare Web-App (PWA)** mit Offline-Lesen einzelner Bände

## Später

- [ ] **Metadaten bearbeiten:** Titel, Autor, Beschreibung und Cover im Browser ändern
- [ ] **AniList:** Metadaten holen und Lesefortschritt übertragen, standardmäßig aus
- [ ] **OPDS und Mihon-Anbindung**, um in anderen Apps zu lesen
- [ ] **Leselisten** und Favoriten
- [ ] **Doppelte Dateien** auf dem NAS finden. Kopien zwischen NAS und lokalem Ordner werden schon zusammengefasst.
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
