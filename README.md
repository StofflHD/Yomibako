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
- **Robust:** Umbenannte oder kurzzeitig fehlende Dateien verlieren weder Fortschritt noch Lesezeichen.

Unterstützt werden CBZ, ZIP und Bildordner mit JPG, PNG, WebP, GIF oder AVIF. CBR und PDF gehen noch nicht.

## Ordnerstruktur

```text
/mnt/manga
├── Meine Serie/
│   ├── Band 01.cbz
│   ├── Band 02.cbz
│   └── Kapitel 12/        Ordner mit Bildern
│       ├── 001.jpg
│       └── 002.jpg
└── Einzelband.cbz         wird eine eigene Serie
```

Der Ordner über einem Buch ist die Serie. Weitere Ebenen darüber, etwa nach Genre, sind erlaubt. Symbolische Links werden übersprungen.

## Installation im LXC (Proxmox)

Voraussetzung ist ein Container mit Debian 12, Ubuntu 24.04 oder neuer. 1 Kern, 512 MB RAM und 4 GB Speicher reichen für den Anfang.

**1. Manga-Ordner einbinden.** Auf dem Proxmox-Host, hier für Container `120`:

```bash
pct set 120 -mp0 /pfad/auf/dem/host/manga,mp=/mnt/manga,ro=1
```

**2. Yomibako installieren.** Im Container als root:

```bash
apt update && apt install -y git
```

```bash
git clone https://github.com/StofflHD/Yomibako.git /opt/yomibako-src
```

```bash
/opt/yomibako-src/deploy/install.sh
```

Das Skript zeigt am Ende das Passwort für das Konto `admin` und die Adresse an, standardmäßig Port 8080.

**Der Ordner ist nicht lesbar?** In unprivilegierten Containern sind Benutzer-IDs verschoben. Am einfachsten gibst du auf dem Host allen Leserechte:

```bash
chmod -R o+rX /pfad/auf/dem/host/manga
```

### Einstellungen

Alle Einstellungen stehen kommentiert in `/etc/yomibako.env`. Danach neu starten:

```bash
systemctl restart yomibako
```

### Aktualisieren

```bash
cd /opt/yomibako-src && git pull && ./deploy/install.sh
```

### Sichern

Fortschritt, Lesezeichen und Konten liegen in `/var/lib/yomibako`:

```bash
systemctl stop yomibako && tar czf /root/yomibako-backup.tar.gz -C /var/lib yomibako; systemctl start yomibako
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

Backend mit FastAPI (Python ab 3.11), Frontend mit Svelte (Node ab 22.12).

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

- CBR und PDF
- Zugriffsrechte und Altersfreigabe pro Bibliothek
- AniList: Metadaten und Lesefortschritt, standardmäßig aus
- OPDS und Mihon-Anbindung
- Offline-Lesen als installierbare Web-App
- Leselisten

## Lizenz

[MIT](LICENSE). Im Repository liegen keine Mangas; die Bilder in den Screenshots erzeugt `scripts/demo_library.py`.
