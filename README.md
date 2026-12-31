# Yomibako

Schlanker, selbst gehosteter Manga-Reader für den Browser. Ein Dienst, eine
SQLite-Datei, kein Docker, keine Telemetrie, keine Verbindung ins Internet.

*A lightweight self-hosted manga reader for Debian/Ubuntu LXC containers. The user interface is currently German only.*

![Startseite](docs/home.png)
![Reader mit Doppelseite](docs/reader.png)

## Funktionen

- **Reader:** Einzelseite, Doppelseite und Webtoon-Modus, Leserichtung rechts-links oder links-rechts. Die Wahl gilt pro Serie und Benutzer.
- **Mehrere Benutzer:** eigene Konten mit Lesefortschritt und Lesezeichen samt Notizen. Der Admin legt sie an, eine offene Registrierung gibt es nicht.
- **Weiterlesen:** auf jedem Gerät an der letzten Stelle, am Bandende geht es direkt mit dem nächsten Band weiter.
- **Bibliothek:** automatischer Scan, Suche, Filter und Metadaten aus `ComicInfo.xml`.
- **Upload:** Der Admin kann Dateien im Browser hochladen. Sie liegen im Container und sind auch ohne NAS lesbar.
- **Robust:** Umbenannte oder kurzzeitig fehlende Dateien verlieren weder Fortschritt noch Lesezeichen.

Unterstützt werden CBZ, CBR, ZIP, RAR (Version 4 und 5) und Bildordner mit JPG, PNG, WebP, GIF oder AVIF. PDF geht noch nicht.

CBR-Dateien werden beim ersten Öffnen einmal entpackt und zwischengespeichert, höchstens 1 GB (`YOMIBAKO_CACHE_MB`). Archive mit Passwort gehen nicht.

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

Der Ordner über einem Buch ist die Serie. Weitere Ebenen darüber, etwa nach Genre, sind erlaubt. Symbolische Links werden übersprungen.

## Installation (Proxmox)

Auf dem Proxmox-Host als root:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/StofflHD/Yomibako/main/install.sh)
```

Ein paar Fragen beantworten (Enter übernimmt den Vorschlag), fertig. Das Setup legt einen kleinen Debian-Container an (1 CPU, 512 MB RAM, 4 GB), bindet deinen Manga-Ordner nur lesend ein, richtet die Anmeldung ein und zeigt am Ende die Adresse.

| Option | Wirkung |
|---|---|
| *(keine)* | Neu installieren |
| `--update` | Yomibako aktualisieren, Einstellungen und Daten bleiben |
| `--uninstall` | Container löschen, der Manga-Ordner bleibt unberührt |
| `-y` | Keine Fragen, Vorschläge oder gesetzte `YB_*`-Variablen benutzen |

Ohne Fragen, zum Beispiel:

```bash
YB_CTID=150 YB_MEDIA=/tank/manga bash <(curl -fsSL https://raw.githubusercontent.com/StofflHD/Yomibako/main/install.sh) -y
```

Alle Variablen stehen am Anfang von [install.sh](install.sh).

### Aktualisieren

Im Container, wie bei den Community Scripts:

```bash
update
```

`update --check` sieht nur nach, ob es eine neue Version gibt. Die Datenbank wird vorher nach `yomibako.db.vor-update` gesichert.

### Manga-Ordner nachträglich einbinden

Auf dem Host, hier für Container `120`:

```bash
pct set 120 -mp0 /pfad/auf/dem/host/manga,mp=/mnt/manga,ro=1 && pct reboot 120
```

**Der Ordner ist nicht lesbar?** In unprivilegierten Containern sind Benutzer-IDs verschoben. Am einfachsten gibst du auf dem Host allen Leserechte:

```bash
chmod -R o+rX /pfad/auf/dem/host/manga
```

### Hochladen ohne NAS

In der Verwaltung lassen sich CBZ, CBR, ZIP und RAR hochladen und wieder löschen. Sie liegen in `/var/lib/yomibako/uploads` auf der Platte des Containers, zusätzlich zu `/mnt/manga`. Mehr Platz gibst du dem Container auf dem Host, hier 10 GB für Container `120`:

```bash
pct resize 120 rootfs +10G
```

Hinter einem Reverse Proxy muss dieser große Dateien durchlassen, bei nginx zum Beispiel mit `client_max_body_size 0;`.

### Einstellungen

Alle Einstellungen stehen kommentiert in `/etc/yomibako.env`. Danach neu starten:

```bash
systemctl restart yomibako
```

### Sichern

Fortschritt, Lesezeichen und Konten liegen in `/var/lib/yomibako`, ebenso die Uploads:

```bash
systemctl stop yomibako && tar czf /root/yomibako-backup.tar.gz --exclude=yomibako/cbr -C /var/lib yomibako; systemctl start yomibako
```

### Ohne Setup-Skript

In einem vorhandenen Container mit Debian 12, Ubuntu 24.04 oder neuer, als root:

```bash
git clone https://github.com/StofflHD/Yomibako.git /opt/yomibako-src && /opt/yomibako-src/deploy/install.sh
```

### Passwort vergessen

```bash
yomibako user-password admin
```

### Zugriff von außen

Yomibako spricht nur HTTP. Stelle es nicht direkt ins Internet, sondern nutze ein VPN oder einen Reverse Proxy mit HTTPS. Trage die IP-Adresse des Proxys bei `YOMIBAKO_TRUSTED_PROXIES` ein, damit Cookies als sicher markiert werden und die Login-Bremse die echten Adressen sieht.

## Tastatur

| Taste | Aktion |
|---|---|
| Pfeiltasten | Blättern, passend zur Leserichtung |
| Leertaste, Bild ↓ / Bild ↑ | Weiter / zurück |
| Pos1 / Ende | Erste / letzte Seite |
| B | Seite merken |
| M | Menü |
| F | Vollbild |
| + / − / 0 | Zoom |
| Esc | Menü oder Reader schließen |

Auf dem Handy blätterst du durch Wischen oder Tippen am Rand. Tippen in die Mitte öffnet das Menü.

## Entwicklung

Backend mit FastAPI (Python ab 3.11), Frontend mit Svelte (Node ab 22.12). Für CBR braucht es die Pakete `libarchive-tools` und `unar`.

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

Der fertige Frontend-Build in `yomibako/static` ist eingecheckt, damit der LXC kein Node braucht. Nach Änderungen am Frontend `npm run build` ausführen und mit einchecken.

## Geplant

- PDF
- Zugriffsrechte und Altersfreigabe pro Bibliothek
- AniList: Metadaten und Lesefortschritt, standardmäßig aus
- OPDS und Mihon-Anbindung
- Offline-Lesen als installierbare Web-App
- Leselisten

## Lizenz

[MIT](LICENSE). Im Repository liegen keine Mangas; die Bilder in den Screenshots erzeugt `scripts/demo_library.py`.
