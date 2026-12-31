#!/usr/bin/env bash
# Installiert oder aktualisiert Yomibako in einem Debian- oder Ubuntu-LXC.
# Aufruf als root aus dem geklonten Repository: ./deploy/install.sh
set -euo pipefail

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/yomibako
DATA=/var/lib/yomibako
ENV_FILE=/etc/yomibako.env

if [ "$(id -u)" -ne 0 ]; then
  echo "Bitte als root ausführen." >&2
  exit 1
fi
if ! command -v apt-get >/dev/null; then
  echo "Dieses Skript unterstützt nur Debian und Ubuntu." >&2
  exit 1
fi

echo "==> Systempakete"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv >/dev/null
if ! /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  echo "Python 3.11 oder neuer wird benötigt (ab Debian 12 oder Ubuntu 24.04)." >&2
  exit 1
fi

echo "==> Benutzer und Ordner"
if ! id yomibako >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "$DATA" --shell /usr/sbin/nologin yomibako
fi
install -d -o yomibako -g yomibako -m 750 "$DATA"
install -d "$APP"
if [ ! -e "$ENV_FILE" ]; then
  install -m 644 "$SOURCE/deploy/yomibako.env.example" "$ENV_FILE"
fi

echo "==> Programm"
[ -x "$APP/venv/bin/python" ] || /usr/bin/python3 -m venv "$APP/venv"
rm -rf "$SOURCE/build" # Reste früherer Builds nicht mit einpacken
"$APP/venv/bin/pip" install --quiet --disable-pip-version-check --upgrade "$SOURCE"

# Befehl für die Verwaltung, läuft immer als Dienstbenutzer
cat >/usr/local/bin/yomibako <<'WRAPPER'
#!/bin/sh
if [ "$(id -u)" -ne 0 ]; then echo "Bitte als root ausführen." >&2; exit 1; fi
set -a
. /etc/yomibako.env
set +a
cd /
exec runuser -u yomibako -- /opt/yomibako/venv/bin/yomibako "$@"
WRAPPER
chmod 755 /usr/local/bin/yomibako

if [ -z "$(/usr/local/bin/yomibako user-list)" ]; then
  echo "==> Erstes Admin-Konto"
  /usr/local/bin/yomibako user-add admin --admin --generate
  echo "Bitte notieren und nach der ersten Anmeldung in den Kontoeinstellungen ändern."
fi

install -m 644 "$SOURCE/deploy/yomibako.service" /etc/systemd/system/yomibako.service
if [ -d /run/systemd/system ]; then
  echo "==> Dienst"
  systemctl daemon-reload
  systemctl enable --quiet yomibako
  systemctl restart yomibako
else
  echo "Hinweis: systemd läuft hier nicht, der Dienst wurde nicht gestartet."
fi

# shellcheck disable=SC1090
. "$ENV_FILE"
if ! runuser -u yomibako -- test -r "$YOMIBAKO_MEDIA_DIR"; then
  echo "Achtung: $YOMIBAKO_MEDIA_DIR fehlt oder ist für den Benutzer yomibako nicht lesbar." >&2
fi
echo "Fertig: http://$(hostname -I | awk '{print $1}'):$YOMIBAKO_PORT"
