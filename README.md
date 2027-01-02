# Yomibako

Schlanker, selbst gehosteter Manga-Reader für den Browser. Ein Dienst, eine
SQLite-Datei, kein Docker, keine Telemetrie, keine Verbindung ins Internet.

*A lightweight self-hosted manga reader for Debian/Ubuntu LXC containers. The user interface is currently German only.*

![Startseite](docs/home.png)
![Reader mit Doppelseite](docs/reader.png)

## Funktionen

- **Reader:** Einzelseite, Doppelseite und Webtoon-Modus, Leserichtung rechts-links für Mangas oder links-rechts für Comics, automatisch erkannt. Auf Wunsch schneidet er leere Ränder ab und versetzt falsch gepaarte Doppelseiten. Die Wahl gilt pro Serie und Benutzer, das Versetzen pro Buch. Helligkeit und Sepia gelten pro Gerät.
- **Lesen ohne Anmeldung:** Jeder Browser hat automatisch seinen eigenen Lesefortschritt und eigene Lesezeichen samt Notizen. Beim Anmelden lassen sie sich ins Konto übernehmen.
- **Deutsch und Englisch:** Die Sprache folgt dem Browser oder deiner Wahl unter „Konto“ beziehungsweise „Einstellungen“.
- **Als App und offline:** Auf Handy, Tablet und PC installieren und einzelne Bücher ohne Verbindung lesen
- **Zugriff einschränken:** Einzelne Ordner nur für bestimmte Konten freigeben oder das Lesen ganz an eine Anmeldung binden
- **Konten, wenn du willst:** für denselben Lesestand auf mehreren Geräten. Der Admin legt sie an.
- **Weiterlesen:** an der letzten Stelle, am Bandende geht es direkt mit dem nächsten Band weiter. Die Liste auf der Startseite lässt sich aufräumen. Kommt in einer angefangenen Serie ein Band dazu, ist er als „Neu“ markiert, bis du ihn öffnest, höchstens 30 Tage.
- **Bibliothek:** automatischer Scan, Suche, Filter und Metadaten aus `ComicInfo.xml`, auf Wunsch auch von AniList (Mangas), der Grand Comics Database und Comic Vine (Comics). Alle Angaben lassen sich von Hand ändern und bei lokalen Büchern in die Datei schreiben.
- **Favoriten und Leselisten:** Bände aus beliebigen Serien in eigener Reihenfolge lesen.
- **Aufgeräumt:** Serien ausblenden, die dich nicht interessieren. Lücken wie „Band 4 fehlt“ stehen auf der Seite der Serie.
- **Dateiverwaltung:** Der Admin kann Bücher im Browser hochladen, in Ordner sortieren, umbenennen und löschen. Sie liegen im Container und sind auch ohne NAS lesbar.
- **NAS und lokal gemischt:** Dieselbe Serie erscheint nur einmal. Ist das NAS aus, sind seine Bücher gekennzeichnet und die lokalen weiter lesbar.
- **Robust:** Umbenannte oder kurzzeitig fehlende Dateien verlieren weder Fortschritt noch Lesezeichen.

Unterstützt werden CBZ, CBR, CB7, ZIP, RAR (Version 4 und 5), 7Z, PDF und Bildordner mit JPG, PNG, WebP, GIF oder AVIF. Mehrteilige RAR-Archive (`.part1.rar` oder `.r00`) erscheinen als ein Buch.

CBR- und CB7-Dateien werden beim ersten Öffnen einmal entpackt und zwischengespeichert, höchstens 1 GB (einstellbar). PDF-Seiten zeichnet der Server beim Lesen als Bild; gescannte Seiten behalten ihre Auflösung. Dateien mit Passwort gehen nicht.

## Ordnerstruktur

```text
/mnt/manga
├── Meine Serie/
│   ├── Band 01.cbz
│   ├── Band 02.cbr
│   └── Kapitel 12/        Ordner mit Bildern
│       ├── 001.jpg
│       └── 002.jpg
└── Einzelband.cbz         wird eine eigene Serie
```

Der Ordner über einem Buch ist die Serie. Weitere Ebenen darüber, etwa nach Genre, sind erlaubt. Liegt ein Buch lose in einem Ordner namens `Comics` oder `Manga`, wird es wie im obersten Ordner eine eigene Serie. Mehrere Bände einer Reihe gehören dort also in einen Unterordner. Symbolische Links werden übersprungen.

## Installation (Proxmox)

Auf dem Proxmox-Host als root:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/StofflHD/Yomibako/main/install.sh)
```

Ein paar Fragen beantworten (Enter übernimmt den Vorschlag), fertig. Das Setup legt einen kleinen Debian-Container an (1 CPU, 512 MB RAM und 4 GB Platte, beides wählbar), bindet deinen Manga-Ordner nur lesend ein, richtet die Anmeldung für die Verwaltung ein und zeigt am Ende die Adresse.

| Option | Wirkung |
|---|---|
| *(keine)* | Neu installieren |
| `--update` | Yomibako aktualisieren, Einstellungen und Daten bleiben |
| `--uninstall` | Container löschen, der Manga-Ordner bleibt unberührt |
| `-y` | Keine Fragen, Vorschläge oder gesetzte `YB_*`-Variablen benutzen |

Ohne Fragen, zum Beispiel:

```bash
YB_CTID=150 YB_DISK=20 YB_RAM=1024 YB_MEDIA=/tank/manga bash <(curl -fsSL https://raw.githubusercontent.com/StofflHD/Yomibako/main/install.sh) -y
```

Alle Variablen stehen am Anfang von [install.sh](install.sh).

### Aktualisieren

Im Container, wie bei den Community Scripts:

```bash
update
```

`update --check` sieht nur nach, ob es eine neue Version gibt. Die Datenbank wird vorher nach `yomibako.db.vor-update` gesichert.

### NAS im Browser einrichten

Unter **Verwaltung → NAS** eine **Freigabe im Netzwerk** per SMB oder NFS wählen und Adresse, Freigabe und Ordner eintragen, bei SMB auch die Zugangsdaten. Yomibako liest die Freigabe selbst und nur lesend, auf dem Proxmox-Host ist nichts zu tun. Mit **Eingehängter Ordner** geht es jederzeit zurück.

- Zeigen beide auf dieselben Mangas, bleiben Lesestände, Lesezeichen und Listen erhalten.
- Bei SMB am besten ein eigenes Konto am NAS anlegen, das nur diese Freigabe lesen darf. Das Passwort steht im Klartext in `/var/lib/yomibako/nas.json`, lesbar nur für den Dienst, und ist in den Sicherungen nicht enthalten.
- CBR und CB7 müssen beim ersten Einlesen ganz übertragen werden. Bei vielen solchen Dateien dauert der erste Scan entsprechend länger.

Für NFS außerdem:

- Am NAS die IP-Adresse des Containers in den NFS-Regeln der Freigabe eintragen, Lesen genügt.
- Als Freigabe gilt der ganze Pfad, den das NAS anzeigt, bei Synology etwa `/volume1/manga`.
- Das NAS muss NFS in Version 3 anbieten. Ein NAS, das nur Version 4 spricht, lässt sich nur über Proxmox einbinden, siehe nächster Abschnitt.
- NFS kennt kein Passwort. Die Benutzer-ID bleibt leer, außer der Ordner ist nur für ein bestimmtes Konto lesbar. Dann dessen Nummer eintragen, etwa `1000` oder mit Gruppe `1000:100`.

### Manga-Ordner über Proxmox einbinden

Auf dem Host, hier für Container `120`:

```bash
pct set 120 -mp0 /pfad/auf/dem/host/manga,mp=/mnt/manga,ro=1 && pct reboot 120
```

**Der Ordner ist nicht lesbar?** In unprivilegierten Containern sind Benutzer-IDs verschoben. Am einfachsten gibst du auf dem Host allen Leserechte:

```bash
chmod -R o+rX /pfad/auf/dem/host/manga
```

### Lokale Bücher ohne NAS

Unter **Dateien** lassen sich CBZ, CBR, CB7, ZIP, RAR, 7Z und PDF oder ganze Ordner hochladen, auch mehrere auf einmal, und wie in einem Dateimanager verwalten. `/mnt/manga` wird dabei nie verändert. Die Bücher liegen in `/var/lib/yomibako/uploads` auf der Platte des Containers, zusätzlich zu `/mnt/manga`. Wie groß die Platte ist, fragt das Setup bei der Installation (`YB_DISK`). Später gibst du dem Container auf dem Host mehr Platz, hier 10 GB für Container `120`:

```bash
pct resize 120 rootfs +10G
```

Mehr Arbeitsspeicher, hier 1024 MB:

```bash
pct set 120 -memory 1024
```

Gelöschtes liegt 30 Tage im **Papierkorb** und belegt so lange noch Platz. Beim Wiederherstellen kommen auch Lesestände und Lesezeichen zurück. Wer den Platz sofort braucht, leert ihn unter **Dateien → Papierkorb**.

### Einstellungen

Alle Einstellungen stehen kommentiert in `/etc/yomibako.env`. Danach neu starten:

```bash
systemctl restart yomibako
```

### Als App und offline lesen

Browser erlauben beides nur über HTTPS, also über einen [Reverse Proxy](docs/reverse-proxy.md) mit Zertifikat. Unter `http://192.168.1.50:8080` fehlen die Knöpfe dafür.

- **Installieren:** unter **Einstellungen** (oder **Konto**), auf iPhone und iPad in Safari über *Teilen → Zum Home-Bildschirm*. Die App hat dort einen eigenen Lesestand; mit einem Konto ist er überall gleich.
- **Offline lesen:** In einer Serie beim Buch auf **Offline speichern** tippen und warten, bis es fertig ist. Unter **Offline** stehen alle gespeicherten Bücher. Den Lesestand trägt Yomibako nach, sobald der Server wieder erreichbar ist. Lesezeichen und Einstellungen brauchen eine Verbindung.
- Beim Abmelden werden die gespeicherten Bücher vom Gerät entfernt. Schützt du einen Ordner nachträglich, bleiben schon gespeicherte Kopien auf den Geräten.

### Unterwegs Daten sparen

Im Reader unter **Ansicht → Bilder** auf **Kleiner, spart Daten** stellen. Der Server verkleinert die Seiten dann beim Lesen auf Handygröße. Das gilt nur für dieses Gerät, auch beim Offline-Speichern. Beim starken Vergrößern ist das Original schärfer.

### Fehlende Bände

Yomibako liest die Nummern aus `ComicInfo.xml` oder dem Dateinamen, etwa `v04`, `Band 4`, `Kapitel 12` oder `Naruto 012`. Gezählt wird bis zur höchsten vorhandenen Nummer. Ob danach noch Bände erschienen sind, zeigt es nicht an.

### Comics und Leserichtung

Mangas blättern von rechts nach links, Comics von links nach rechts. Yomibako entscheidet das je Serie, der erste Hinweis zählt:

1. die Angabe `Manga` in `ComicInfo.xml`
2. ein Ordner namens `Comics` oder `Manga`, in dem die Serie liegt, etwa `/mnt/manga/Comics/Meine Serie`
3. die Zuordnung: bei AniList das Herkunftsland, bei den Quellen für Comics immer von links nach rechts
4. die Seiten: Sind sie überwiegend farbig, gilt die Serie als Comic

Als Ordnername gehen `Comic`, `Comics`, `Comic's`, `Manga`, `Mangas` und `Manga's`, groß oder klein geschrieben. Danach richtet sich auch, ob eine Serie auf der Startseite und in der Bibliothek bei den Mangas oder den Comics steht. Ohne einen solchen Ordner zählt dort alles als Manga, was AniList zugeordnet ist, und als Comic, was einer Quelle für Comics zugeordnet ist.

Die Seiten sieht sich Yomibako einmal nach dem Einlesen im Hintergrund an. Bei Comics in Schwarz-Weiß und farbigen Mangas liegt er falsch. Dann hilft der Ordnername, oder der Admin legt die Leserichtung auf der Seite der Serie unter **Bearbeiten** für alle fest. Jeder kann sie außerdem im Reader unter **Ansicht** für sich ändern.

### Serien bearbeiten

Als Admin auf der Seite einer Serie auf **Bearbeiten** tippen. Eigene Angaben gehen denen von AniList und aus `ComicInfo.xml` vor und bleiben bei jedem Scan erhalten. Ein geleertes Feld stellt die automatische Angabe wieder her. Bearbeitet wird die Beschreibung in der Sprache, in der du Yomibako gerade nutzt. Die Dateien selbst ändert Yomibako dabei nicht.

### Angaben zu Büchern

Als Admin auf der Seite einer Serie bei einem Buch auf **Angaben** tippen. Dort stehen alle Felder aus `ComicInfo.xml`, etwa Serie, Nummer, Autor, Zeichner, Verlag, Genre und Figuren. Unter **Bearbeiten → Angaben aller Bücher** änderst du ein Feld für die ganze Serie auf einmal. Leser sehen die Angaben, ohne sie ändern zu können.

Gespeichert wird in Yomibako, und das übersteht jeden Scan. **Zurücksetzen** zeigt wieder, was in der Datei steht. Bei CBZ im lokalen Ordner gibt es zwei weitere Knöpfe:

- **In die Datei schreiben** legt die Angaben als `ComicInfo.xml` im Archiv ab, damit auch andere Programme sie lesen. Die Seiten bleiben unverändert: Yomibako schreibt erst eine Kopie, prüft sie und ersetzt dann das Original.
- **Datei danach benennen** macht daraus zum Beispiel `Batman (2016) 012.cbz` oder `Blume Band 03.cbz`. Lesestand und Lesezeichen bleiben erhalten.

Dateien auf dem NAS ändert Yomibako nie.

### CBR und CB7 in CBZ umwandeln

CBZ öffnet Yomibako sofort, CBR und CB7 muss es erst entpacken. Der [Yomibako Konverter](konverter/README.md) für Windows wandelt ganze Ordner verlustfrei um und macht auf Wunsch auch vorhandene CBZ kleiner. Auch Archive und Seiten benennt er um. Lesestände bleiben erhalten, solange Ordner und Dateiname gleich bleiben und das Original dabei verschwindet oder umbenannt wird.

### Doppelte Dateien

**Verwaltung → Doppelte Dateien** vergleicht auf Knopfdruck gleich große Dateien auf dem NAS an 16 Stellen und zeigt außerdem Bände, die in einer Serie mehrfach vorkommen. Gelöscht wird nichts, das machst du selbst auf dem NAS.

### Metadaten von AniList

Unter **Verwaltung → Metadaten von AniList** einschalten, dann die Serien nacheinander zuordnen oder auf der Seite einer Serie auf **Bearbeiten** tippen. Yomibako sucht nur, wenn du es anstößt, und übernimmt nur, was du bestätigst. Übertragen wird allein der Suchbegriff. Serien in geschützten Ordnern sind ausgenommen. Deine Dateien und Ordnernamen bleiben unverändert, die Daten liegen in der Datenbank. Der Container braucht dafür Internetzugang.

Unter **Cover der Serien** stellst du dort für alle Serien ein, ob das Cover von AniList oder das aus dem Buch erscheint. Selbst hochgeladene Cover haben immer Vorrang.

Steht Yomibako auf Deutsch, übersetzt der Browser des Admins die englischen Beschreibungen, und der Server speichert das Ergebnis für alle. Die Texte gehen dabei an keinen Übersetzungsdienst. Das Sprachmodell stammt aus Firefox; der Container lädt es beim ersten Mal von Mozilla (`storage.googleapis.com`, rund 25 MB). Die Übersetzung ist automatisch und manchmal holprig, das Original ist einen Klick entfernt.

### Comicdaten

AniList kennt fast nur Mangas. Für Comics gibt es unter **Verwaltung → Comicdaten** zwei weitere Quellen:

| | Grand Comics Database | Comic Vine |
|---|---|---|
| Stärke | Ausgaben aus vielen Ländern, auch deutsche: Asterix, Die Schlümpfe, Clever & Smart, Lustiges Taschenbuch | US-Comics mit Figuren und Beschreibungen zu jedem Heft |
| Schwäche | Autoren und Inhalt fehlen bei deutschen Ausgaben oft | Texte nur auf Englisch |
| Zugang | ohne Konto 30 Abfragen in der Stunde, mit kostenlosem [Konto](https://www.comics.org/accounts/register/) 2000 am Tag | kostenloser [Schlüssel](https://comicvine.gamespot.com/api/), etwa 200 Abfragen in der Stunde |

Danach ordnet **Comics zuordnen** die Sammlung automatisch zu. Übernommen wird nur, wo Name, Nummer und Cover passen. Gibt es eine Reihe in mehreren Auflagen mit demselben Cover, wählst du selbst aus, mit beiden Covern nebeneinander. Das geht auch auf der Seite einer Serie unter **Bearbeiten**.

Jedes Heft braucht eine Abfrage. Ist das Kontingent aufgebraucht, machst du später dort weiter, wo es aufgehört hat. Yomibako sucht nur, wenn du es anstößt; Serien in geschützten Ordnern sind ausgenommen. Der Container braucht Internetzugang.

Die Daten der [Grand Comics Database](https://www.comics.org/) stehen unter [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Das Vorgehen beim Zuordnen stammt von [ComicTagger](https://github.com/comictagger/comictagger).

### Bereinigen

**Verwaltung → Bereinigen** zeigt Mangas und Comics, die nicht mehr verfügbar sind, und entfernt sie aus Yomibako. Dateien löscht das nicht, auch nicht auf dem NAS.

- **Datei nicht mehr da:** Der letzte Scan hat sie nicht mehr gefunden. Diese Bücher sind schon aus der Bibliothek verschwunden und hier vorausgewählt.
- **Medienordner nicht erreichbar:** Das ganze NAS fehlt. Entferne die Bücher nur, wenn es den Ordner so nicht mehr gibt. Kommt er zurück, erscheinen sie wieder, aber ohne Lesestand.

Lesestände und Lesezeichen der entfernten Bücher gehen verloren. Vorher legt Yomibako eine Sicherung an, die du unter **Sicherung** wiederherstellen kannst.

### Server-Einstellungen

Unter **Verwaltung → Server-Einstellungen** stehen alle Werte aus `/etc/yomibako.env`: Ordner, Scan-Abstand, Platz für entpackte Bücher, Abmeldefrist, vertraute Proxys, Adresse und Port. Yomibako prüft neue Werte und startet beim Speichern kurz neu.

Was du dort änderst, liegt in `/var/lib/yomibako/settings.json` und geht der `.env` vor. Die Datei `.env` selbst bleibt unverändert. Nur der Datenordner lässt sich im Browser nicht ändern, weil dort auch diese Einstellungen liegen. In Sicherungen sind die Server-Einstellungen nicht enthalten.

Erreichst du Yomibako nach einer Änderung nicht mehr, gilt so wieder die `.env`, im Container:

```bash
yomibako settings-reset && systemctl restart yomibako
```

### Sichern

Yomibako sichert Lesestände, Lesezeichen und Konten jeden Tag selbst und behält 14 Tage. Unter **Verwaltung → Sicherung** kannst du Sicherungen herunterladen, von Hand anlegen und wiederherstellen, auch in einem frisch installierten Container. Hochgeladene Bücher sind nicht enthalten.

Die Sicherungen liegen in `/var/lib/yomibako/backups`, also im selben Container. Damit sie ihn überleben, binde einen zweiten, beschreibbaren Ordner ein. Auf dem Host, hier für Container `120`:

```bash
pct set 120 -mp1 /pfad/auf/dem/host/yomibako-backup,mp=/mnt/backup && pct reboot 120
```

In unprivilegierten Containern sind Benutzer-IDs um 100000 verschoben. So darf Yomibako in den Ordner schreiben, auf dem Host:

```bash
chown $((100000 + $(pct exec 120 -- id -u yomibako))) /pfad/auf/dem/host/yomibako-backup
```

Danach `/mnt/backup` unter **Verwaltung → Server-Einstellungen → Zweiter Ort für Sicherungen** eintragen. Klappt die Kopie nicht, steht der Grund in der Verwaltung.

Alles zusammen, auch die hochgeladenen Bücher, sichert Proxmox selbst mit `vzdump` oder den Backup-Jobs der Weboberfläche.

### Ohne Setup-Skript

In einem vorhandenen Container mit Debian 12, Ubuntu 24.04 oder neuer, als root:

```bash
git clone https://github.com/StofflHD/Yomibako.git /opt/yomibako-src && /opt/yomibako-src/deploy/install.sh
```

### Passwort vergessen

```bash
yomibako user-password admin
```

### Reverse Proxy

Die [Anleitung](docs/reverse-proxy.md) zeigt Schritt für Schritt Nginx Proxy Manager, nginx, Caddy und Traefik.

Lesen geht ohne Anmeldung, solange du unter **Verwaltung → Zugriff** nichts anderes einstellst. Dort kannst du auch einzelne Ordner schützen: Sie und alles darin sehen nur die ausgewählten Konten und Admins. Benennst du einen geschützten Ordner um, zieht der Schutz mit um. Verteilst du seinen Inhalt auf dem NAS auf andere Ordner, prüfe danach die Einstellung. Stelle Yomibako deshalb nicht ungeschützt ins Internet, sondern nutze es im Heimnetz oder per VPN, oder schalte im Proxy eine Anmeldung davor.

## Tastatur

| Taste | Aktion |
|---|---|
| Pfeiltasten | Blättern, passend zur Leserichtung |
| Leertaste, Bild ↓ / Bild ↑ | Weiter / zurück |
| Pos1 / Ende | Erste / letzte Seite |
| B | Seite merken |
| O | Seitenübersicht |
| R | Ränder abschneiden an / aus |
| V | Doppelseiten versetzen |
| S | Sepia an / aus |
| M | Menü |
| F | Vollbild |
| + / − / 0 | Zoom |
| Esc | Menü oder Reader schließen |

Auf dem Handy blätterst du durch Wischen oder Tippen am Rand. Tippen in die Mitte öffnet das Menü.

## Entwicklung

Backend mit FastAPI (Python ab 3.11), Frontend mit Svelte (Node ab 22.12). Für CBR und CB7 braucht es die Pakete `libarchive-tools` und `unar`.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```bash
.venv/bin/python scripts/demo_library.py ./media && .venv/bin/yomibako user-add admin --admin && .venv/bin/yomibako serve
```

Frontend mit automatischem Neuladen in einem zweiten Terminal:

```bash
cd frontend && npm install && npm run dev
```

Tests:

```bash
.venv/bin/pytest -n auto
```

Browser-Tests (starten selbst einen Server mit Beispielbüchern):

```bash
cd frontend && npx playwright install chromium && PYTHON=$PWD/../.venv/bin/python npm run e2e
```

Der fertige Frontend-Build in `yomibako/static` ist eingecheckt, damit der LXC kein Node braucht. Nach Änderungen am Frontend `npm run build` ausführen und mit einchecken.

## Roadmap

Offene Punkte und Ideen stehen in [ROADMAP.md](ROADMAP.md).

## Lizenz

[MIT](LICENSE). Für die Übersetzung enthält Yomibako unverändert [Bergamot Translator](https://github.com/browsermt/bergamot-translator) 0.4.9 unter der [MPL 2.0](https://www.mozilla.org/MPL/2.0/). Die Schriften [Reggae One](https://github.com/fontworks-fonts/Reggae) und [M PLUS Rounded 1c](https://fonts.google.com/specimen/M+PLUS+Rounded+1c) stehen unter der SIL Open Font License 1.1 (Lizenztexte: [Reggae One](frontend/public/reggae-one-license.txt), [M PLUS](frontend/public/m-plus-rounded-license.txt)). Im Repository liegen keine Mangas; die Bilder in den Screenshots erzeugt `scripts/demo_library.py`.
