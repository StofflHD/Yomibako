#!/usr/bin/env bash
# YOMIBAKO_SELF_UPDATE - liegt im Yomibako-Container als /usr/bin/update.
#
#   update            auf die neueste Version von GitHub aktualisieren
#   update --check    nur nachsehen, ob es eine neue Version gibt
#   update --force    auch bei gleicher Version neu installieren
#
# Einstellungen, Konten, Fortschritt und Lesezeichen bleiben erhalten.
set -euo pipefail

REPO="${YB_REPO:-StofflHD/Yomibako}"
REF="${YB_REF:-main}"

RD=$'\e[31m' GN=$'\e[32m' BL=$'\e[36m' BD=$'\e[1m' CL=$'\e[0m'
info() { echo -e "${BL}➜${CL} $*"; }
ok()   { echo -e "${GN}✔${CL} $*"; }
die()  { echo -e "${RD}✘ $*${CL}" >&2; exit 1; }

CHECK=0
FORCE=0
for a in "$@"; do
  case "$a" in
    --check) CHECK=1 ;;
    --force) FORCE=1 ;;
    -h | --help) sed -n '4,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "Unbekannte Option: $a (siehe --help)" ;;
  esac
done

[[ $EUID -eq 0 ]] || die "Bitte als root ausführen"
[[ -x /opt/yomibako/venv/bin/yomibako ]] || die "Yomibako ist hier nicht installiert"

installed=$(/opt/yomibako/venv/bin/yomibako --version)
latest=$(curl -fsSL --max-time 20 "https://raw.githubusercontent.com/$REPO/$REF/yomibako/__init__.py" |
  sed -n 's/^__version__ = "\(.*\)"$/\1/p') || die "GitHub ist nicht erreichbar ($REPO)"
[[ $latest =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Unerwartete Versionsangabe von GitHub: '$latest'"
info "Installiert: ${BD}$installed${CL}, aktuell: ${BD}$latest${CL}"

if [[ $installed == "$latest" && $FORCE == 0 ]]; then
  ok "Yomibako ist aktuell"
  exit 0
fi
if [[ $CHECK == 1 ]]; then
  info "Neue Version verfügbar. Zum Aktualisieren: update"
  exit 0
fi

tmp=$(mktemp -d /tmp/yomibako-update.XXXXXX)
trap 'rm -rf "$tmp"' EXIT

info "Lade $REPO ($REF) …"
curl -fsSL --max-time 120 "https://codeload.github.com/$REPO/tar.gz/$REF" |
  tar -xz -C "$tmp" --strip-components=1 || die "Download fehlgeschlagen"
[[ -f $tmp/deploy/install.sh && -f $tmp/yomibako/app.py ]] || die "Der Download ist unvollständig"

info "Installiere, das dauert etwa eine Minute …"
log=/var/log/yomibako-update.log
if ! bash "$tmp/deploy/install.sh" --quiet >"$log" 2>&1; then
  tail -n 25 "$log" >&2
  die "Installation fehlgeschlagen (Protokoll: $log)"
fi

port=$(sed -n 's/^YOMIBAKO_PORT=//p' /etc/yomibako.env | tail -n1)
for _ in $(seq 1 30); do
  if curl -fs --max-time 2 "http://127.0.0.1:${port:-8080}/api/health" >/dev/null; then
    ok "Yomibako ${BD}$(/opt/yomibako/venv/bin/yomibako --version)${CL} läuft"
    exit 0
  fi
  sleep 2
done
journalctl -u yomibako -n 30 --no-pager >&2 || true
die "Yomibako antwortet nach dem Update nicht (siehe Protokoll oben)"
