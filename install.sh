#!/usr/bin/env bash
# Yomibako - einfaches Setup, läuft auf dem Proxmox-Host.
#
#   bash <(curl -fsSL https://raw.githubusercontent.com/StofflHD/Yomibako/main/install.sh)
#
#   (ohne Option)   Container anlegen und Yomibako einrichten
#   --update        Yomibako aktualisieren, Einstellungen und Daten bleiben
#   --uninstall     Container löschen, der Manga-Ordner bleibt unberührt
#   -y / --yes      keine Fragen, Vorgaben oder gesetzte Variablen benutzen
#
# Jede Antwort lässt sich vorgeben, z. B.:
#   YB_CTID=150 YB_MEDIA=/tank/manga bash install.sh -y
#
# Variablen: YB_CTID YB_HOSTNAME YB_ROOTFS_STORAGE YB_TEMPLATE_STORAGE YB_BRIDGE
#            YB_DISK (Festplatte in GB, ab 4) YB_RAM (Arbeitsspeicher in MB, ab 512)
#            YB_NET (dhcp | 192.168.1.50/24) YB_GW
#            YB_MEDIA (Manga-Ordner auf dem Host)
#            YB_USER YB_PASSWORD (Anmeldung; mit -y ohne Passwort wird eins erzeugt)
#            YB_ROOT_PASSWORD (root im Container; leer = keins, Zugang mit pct enter)
#            YB_REPO YB_REF (GitHub-Repository und Branch oder Tag)
set -euo pipefail

MARK=yomibako
PORT=8080
LOG=/var/log/yomibako-install.log
REPO="${YB_REPO:-StofflHD/Yomibako}"
REF="${YB_REF:-main}"
ONELINER="bash <(curl -fsSL https://raw.githubusercontent.com/$REPO/$REF/install.sh)"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORIG_ARGS=("$@")

RD=$'\e[31m' GN=$'\e[32m' YW=$'\e[33m' BL=$'\e[36m' BD=$'\e[1m' CL=$'\e[0m'
info() { echo -e "${BL}➜${CL} $*"; }
ok()   { echo -e "${GN}✔${CL} $*"; }
warn() { echo -e "${YW}⚠${CL} $*"; }
die()  { echo -e "${RD}✘ $*${CL}" >&2; exit 1; }

usage() {
  cat <<EOF
Yomibako-Setup für den Proxmox-Host

  $ONELINER [Option]

  (ohne Option)   Container anlegen und Yomibako einrichten
  --update        Yomibako aktualisieren, Einstellungen und Daten bleiben
  --uninstall     Container löschen, der Manga-Ordner bleibt unberührt
  -y, --yes       keine Fragen, Vorgaben oder gesetzte YB_*-Variablen benutzen
EOF
}

YES=0
ACTION=install
for a in "$@"; do
  case "$a" in
    -y | --yes) YES=1 ;;
    --update) ACTION=update ;;
    --uninstall) ACTION=uninstall ;;
    -h | --help) usage; exit 0 ;;
    *) die "Unbekannte Option: $a (siehe --help)" ;;
  esac
done

# ask VARIABLE "Frage" Vorgabe - ein schon gesetzter Wert wird nicht abgefragt
ask() {
  local var=$1 question=$2 def=$3 answer
  [[ -n "${!var:-}" ]] && return 0
  if [[ $YES == 1 ]]; then
    printf -v "$var" '%s' "$def"
    return 0
  fi
  read -r -p "${YW}?${CL} $question${def:+ [${BD}${def}${CL}]}: " answer </dev/tty
  printf -v "$var" '%s' "${answer:-$def}"
}

# Fragt immer nach, auch mit -y: für alles, was sich nicht zurücknehmen lässt.
# Ohne Terminal ist die Antwort Nein.
confirm_always() {
  local a=n
  if { : </dev/tty; } 2>/dev/null; then
    read -r -p "${YW}?${CL} $1 [j/N]: " a </dev/tty || a=n
  fi
  [[ "$a" =~ ^[jJyY]$ ]]
}
confirm() { [[ $YES == 1 ]] || confirm_always "$1"; }

# Führt einen Schritt aus; die Ausgabe landet im Protokoll.
step() {
  local msg=$1
  shift
  info "$msg …"
  if ! "$@" >>"$LOG" 2>&1; then
    echo
    tail -n 25 "$LOG" >&2
    die "$msg: fehlgeschlagen (Protokoll: $LOG)"
  fi
  ok "$msg"
}

# C.UTF-8: Die Sprache des Hosts gibt es in der Debian-Vorlage meist nicht.
ct_exec() { pct exec "$CTID" -- env LANG=C.UTF-8 LC_ALL=C.UTF-8 bash -c "$1"; }

# new_password VARIABLE "Frage" - zweimal eingeben, leer lassen ist erlaubt
new_password() {
  local p1 p2
  while true; do
    read -r -s -p "${YW}?${CL} $2: " p1 </dev/tty
    echo
    if [[ -z $p1 ]]; then
      return 0
    fi
    if ((${#p1} < 8)); then
      warn "Mindestens 8 Zeichen"
      continue
    fi
    read -r -s -p "${YW}?${CL} Passwort wiederholen: " p2 </dev/tty
    echo
    if [[ $p1 == "$p2" ]]; then
      printf -v "$1" '%s' "$p1"
      return 0
    fi
    warn "Die Passwörter stimmen nicht überein"
  done
}

GENERATED_PW=0
ask_passwords() {
  if [[ -z ${YB_PASSWORD:-} && $YES == 0 ]]; then
    new_password YB_PASSWORD "Passwort für Yomibako (leer = zufälliges erzeugen)"
  fi
  if [[ -z ${YB_PASSWORD:-} ]]; then
    YB_PASSWORD=$(openssl rand -hex 8)
    GENERATED_PW=1
  fi
  ((${#YB_PASSWORD} >= 8)) || die "YB_PASSWORD braucht mindestens 8 Zeichen"
  if [[ -z ${YB_ROOT_PASSWORD:-} && $YES == 0 ]]; then
    new_password YB_ROOT_PASSWORD "Root-Passwort für den Container (leer = keins, Zugang mit pct enter)"
  fi
  [[ -z ${YB_ROOT_PASSWORD:-} ]] || ((${#YB_ROOT_PASSWORD} >= 8)) ||
    die "YB_ROOT_PASSWORD braucht mindestens 8 Zeichen"
}

# Passwörter gehen über stdin, sonst wären sie in der Prozessliste sichtbar.
set_root_password() { printf 'root:%s\n' "$YB_ROOT_PASSWORD" | pct exec "$CTID" -- chpasswd; }
set_login() {
  printf '%s\n' "$YB_PASSWORD" |
    pct exec "$CTID" -- env LANG=C.UTF-8 LC_ALL=C.UTF-8 \
      /usr/local/bin/yomibako user-add "$YB_USER" --admin --stdin
}

# --- Proxmox ----------------------------------------------------------------

storages() { pvesm status --content "$1" 2>/dev/null | awk 'NR>1 && $3=="active" {print $1, $2}'; }

# Erster Speicher für Inhalt $1, bevorzugt mit Name $2 oder Typ $3
pick_storage() {
  local list
  list=$(storages "$1")
  { echo "$list" | awk -v n="${2:-}" '$1==n {print $1}'
    echo "$list" | awk -v t="${3:-}" '$2==t {print $1}'
    echo "$list" | awk '{print $1}'
  } | awk 'NF && !found {print; found=1}'
}

require_storage() {
  pvesm status --storage "$1" >/dev/null 2>&1 || die "Den Speicher '$1' gibt es nicht"
}

pick_template() {
  pveam update >>"$LOG" 2>&1 || warn "pveam update fehlgeschlagen, benutze die vorhandene Liste" >&2
  local v t
  for v in 13 12; do
    t=$(pveam available --section system | awk '{print $2}' |
      grep -E "^debian-$v-standard_.*_amd64" | sort -V | tail -n1 || true)
    if [[ -n $t ]]; then
      echo "$t"
      return 0
    fi
  done
  die "Keine Debian-Vorlage gefunden (pveam available --section system)"
}

# to_number VARIABLE Mindestwert Einheit "Bezeichnung" - „2 GB“ wird beim RAM zu 2048
to_number() {
  local value=${!1//[[:space:]]/} number
  value=${value^^}
  [[ $value =~ ^0*([1-9][0-9]{0,6})(M|MB|G|GB)?$ ]] ||
    die "$4: bitte eine ganze Zahl in $3 angeben, z. B. $2"
  number=${BASH_REMATCH[1]}
  case "$3:${BASH_REMATCH[2]}" in
    MB:G*) number=$((number * 1024)) ;;
    GB:M*) die "$4: bitte in GB angeben, z. B. $2" ;;
  esac
  ((number >= $2)) || die "$4: mindestens $2 $3"
  printf -v "$1" '%s' "$number"
}

ask_media() {
  echo -e "\n  Ordner mit deinen Mangas auf diesem Proxmox-Host. Yomibako darf ihn nur lesen."
  echo "  NAS-Freigaben aus Proxmox liegen meist unter /mnt/pve/<Name>."
  ask YB_MEDIA "Manga-Ordner (leer = später im Browser einrichten)" ""
  [[ -n $YB_MEDIA ]] || return 0
  [[ $YB_MEDIA == /* ]] || die "Bitte den vollständigen Pfad angeben, z. B. /tank/manga"
  [[ $YB_MEDIA != *,* ]] || die "Der Pfad darf kein Komma enthalten (Einschränkung von Proxmox)"
  if [[ ! -d $YB_MEDIA ]]; then
    confirm "$YB_MEDIA gibt es noch nicht. Anlegen?" || die "Abgebrochen"
    mkdir -p "$YB_MEDIA"
  fi
  YB_MEDIA=$(realpath "$YB_MEDIA")
  [[ $YB_MEDIA != / ]] || die "Das Hauptverzeichnis des Hosts lässt sich nicht einbinden"
}

create_ct() {
  local net="name=eth0,bridge=$YB_BRIDGE,ip=$YB_NET" mount=()
  [[ $YB_NET != dhcp && -n ${YB_GW:-} ]] && net+=",gw=$YB_GW"
  [[ -n $YB_MEDIA ]] && mount=(--mp0 "$YB_MEDIA,mp=/mnt/manga,ro=1")
  pct create "$CTID" "$YB_TEMPLATE_STORAGE:vztmpl/$TEMPLATE" \
    --hostname "$YB_HOSTNAME" --cores 1 --memory "$YB_RAM" --swap 512 \
    --rootfs "$YB_ROOTFS_STORAGE:$YB_DISK" --net0 "$net" ${mount[@]+"${mount[@]}"} \
    --unprivileged 1 --features nesting=1 --onboot 1 \
    --tags "$MARK" --description "Yomibako Manga-Reader (Port $PORT)" || return 1
  pct start "$CTID"
}

wait_for_network() {
  local _
  for _ in $(seq 1 60); do
    ct_exec "getent hosts deb.debian.org" >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "Container $CTID hat nach 2 Minuten kein Netzwerk oder kein DNS" >&2
  return 1
}

# Projekt in den Container kopieren und dort installieren
push_app() {
  local tgz
  tgz=$(mktemp --suffix=.tar.gz)
  tar -czf "$tgz" -C "$SRC" --exclude=./.git --exclude=./.venv --exclude=./data \
    --exclude=./media --exclude=./frontend/node_modules --exclude=__pycache__ . || return 1
  pct push "$CTID" "$tgz" /tmp/yomibako-src.tar.gz || return 1
  rm -f "$tgz"
  ct_exec "rm -rf /tmp/yomibako-src && mkdir /tmp/yomibako-src \
    && tar -xzf /tmp/yomibako-src.tar.gz -C /tmp/yomibako-src \
    && bash /tmp/yomibako-src/deploy/install.sh --quiet; rc=\$?; \
    rm -rf /tmp/yomibako-src /tmp/yomibako-src.tar.gz; exit \$rc"
}

wait_for_web() {
  local _
  for _ in $(seq 1 30); do
    ct_exec "curl -fs --max-time 2 http://\$(/usr/local/bin/yomibako address)/api/health" \
      >/dev/null 2>&1 && return 0
    sleep 2
  done
  ct_exec "journalctl -u yomibako -n 30 --no-pager" >&2 || true
  return 1
}

ct_url() {
  local ip port
  ip=$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}')
  port=$(ct_exec "/usr/local/bin/yomibako address" | sed 's/.*://')
  echo "http://$ip:${port:-$PORT}"
}

# Liefert die ersten Pfade, die der Dienst nicht lesen darf (nur obere Ebenen,
# damit es auch bei großen Sammlungen schnell geht).
media_unreadable() {
  ct_exec "timeout 30 runuser -u yomibako -- find /mnt/manga/ -maxdepth 3 \( ! -readable -o -type d ! -executable \) 2>/dev/null | head -n 3" || true
}

check_media() {
  [[ -n $YB_MEDIA ]] || return 0
  local bad
  bad=$(media_unreadable)
  if [[ -z $bad ]]; then
    ok "Manga-Ordner ist lesbar"
    return 0
  fi
  warn "Yomibako darf nicht alles im Manga-Ordner lesen, zum Beispiel:"
  while read -r line; do echo "    ${line/#\/mnt\/manga/$YB_MEDIA}"; done <<<"$bad"
  echo "  Lösung: allen Benutzern Leserechte geben, mit"
  echo "    chmod -R o+rX '$YB_MEDIA'"
  if confirm_always "Diesen Befehl jetzt ausführen?"; then
    if chmod -R o+rX "$YB_MEDIA" && [[ -z $(media_unreadable) ]]; then
      ok "Manga-Ordner ist lesbar"
      ct_exec "systemctl restart yomibako" # liest den Ordner sofort neu ein
    else
      warn "Das hat nicht gereicht. Bei NAS-Freigaben die Rechte am NAS setzen."
    fi
  fi
}

# --- Container finden -------------------------------------------------------

find_ct() {
  grep -lsE "^tags:.*\b$MARK\b" /etc/pve/lxc/*.conf 2>/dev/null |
    sed 's|.*/||; s|\.conf$||' | sort -n | head -n1 || true
}

# Fragt nach dem Container und stellt sicher, dass wirklich Yomibako darin ist.
choose_ct() {
  ask YB_CTID "ID des Yomibako-Containers" "$(find_ct)"
  CTID=$YB_CTID
  [[ $CTID =~ ^[0-9]+$ ]] || die "Ungültige Container-ID"
  pct config "$CTID" >/dev/null 2>&1 || die "Container $CTID gibt es auf diesem Host nicht"
  [[ $(pct status "$CTID") == *running* ]] || step "Container $CTID starten" pct start "$CTID"
  pct exec "$CTID" -- test -x /opt/yomibako/venv/bin/yomibako ||
    die "In Container $CTID ist Yomibako nicht installiert"
}

# --- Aktionen ---------------------------------------------------------------

banner() {
  echo -e "\n${BD}Yomibako${CL} – $1\n"
  echo "$(date) $1" >"$LOG"
}

do_install() {
  banner "Installation"
  ask YB_CTID "Container-ID" "$(pvesh get /cluster/nextid)"
  CTID=$YB_CTID
  [[ $CTID =~ ^[0-9]+$ ]] || die "Ungültige Container-ID"
  if pct status "$CTID" >/dev/null 2>&1 || qm status "$CTID" >/dev/null 2>&1; then
    die "Die ID $CTID ist schon vergeben. Zum Aktualisieren: $ONELINER --update"
  fi
  ask YB_HOSTNAME "Hostname" "yomibako"
  ask YB_ROOTFS_STORAGE "Speicher für den Container" "$(pick_storage rootdir local-lvm lvmthin)"
  require_storage "$YB_ROOTFS_STORAGE"
  ask YB_DISK "Festplatte in GB (mehr, wenn du Mangas in den Container hochlädst)" "4"
  to_number YB_DISK 4 GB "Festplatte"
  ask YB_RAM "Arbeitsspeicher in MB" "512"
  to_number YB_RAM 512 MB "Arbeitsspeicher"
  ask YB_TEMPLATE_STORAGE "Speicher für die Debian-Vorlage" "$(pick_storage vztmpl local)"
  require_storage "$YB_TEMPLATE_STORAGE"
  ask YB_BRIDGE "Netzwerk-Bridge" "vmbr0"
  ip link show "$YB_BRIDGE" >/dev/null 2>&1 || die "Die Bridge '$YB_BRIDGE' gibt es nicht"
  ask YB_NET "IP-Adresse (dhcp oder z. B. 192.168.1.50/24)" "dhcp"
  [[ $YB_NET == dhcp || $YB_NET == */* ]] || die "Die IP-Adresse braucht eine Netzmaske, z. B. $YB_NET/24"
  [[ $YB_NET == dhcp ]] || ask YB_GW "Gateway" "$(ip -4 route show default | awk '{print $3; exit}')"
  ask_media
  echo
  ask YB_USER "Benutzername für Yomibako" "admin"
  [[ $YB_USER =~ ^[A-Za-z0-9._][A-Za-z0-9._-]{0,31}$ ]] || die "Benutzername: nur Buchstaben, Ziffern, Punkt, _ und -"
  ask_passwords

  echo -e "\n${BD}Zusammenfassung${CL}
  Container     $CTID ($YB_HOSTNAME), 1 CPU, $YB_RAM MB RAM, $YB_DISK GB auf $YB_ROOTFS_STORAGE
  Netzwerk      $YB_BRIDGE, $YB_NET${YB_GW:+, Gateway $YB_GW}
  Manga-Ordner  ${YB_MEDIA:-später einrichten}
  Anmeldung     $YB_USER\n"
  confirm "Installation starten?" || die "Abgebrochen"
  echo

  TEMPLATE=$(pick_template)
  if [[ $(pveam list "$YB_TEMPLATE_STORAGE") != *"$TEMPLATE"* ]]; then
    step "Vorlage $TEMPLATE laden" pveam download "$YB_TEMPLATE_STORAGE" "$TEMPLATE"
  fi
  step "Container $CTID anlegen und starten" create_ct
  [[ -z ${YB_ROOT_PASSWORD:-} ]] || step "Root-Passwort setzen" set_root_password
  step "Auf das Netzwerk warten" wait_for_network
  step "Yomibako installieren (1 bis 3 Minuten)" push_app
  step "Anmeldung einrichten" set_login
  step "Weboberfläche prüfen" wait_for_web
  check_media

  echo -e "\n${GN}${BD}Fertig!${CL} Yomibako läuft auf ${BD}$(ct_url)${CL}"
  if [[ $GENERATED_PW == 1 ]]; then
    echo -e "  Admin-Anmeldung: ${BD}$YB_USER${CL} / ${BD}$YB_PASSWORD${CL}  ${YW}(jetzt notieren)${CL}"
  else
    echo -e "  Admin-Anmeldung: ${BD}$YB_USER${CL} mit deinem Passwort"
  fi
  if [[ -z $YB_MEDIA ]]; then
    echo "  NAS einrichten:   im Browser unter Verwaltung → NAS"
    echo "  Oder Host-Ordner: pct set $CTID -mp0 /pfad/auf/dem/host,mp=/mnt/manga,ro=1 && pct reboot $CTID"
  fi
  echo "  Aktualisieren:   pct exec $CTID -- update"
  echo "  Einstellungen:   im Browser unter Verwaltung → Server-Einstellungen"
  echo -e "  ${YW}Die Verbindung ist unverschlüsselt (HTTP). Nur im Heimnetz, per VPN oder hinter einem HTTPS-Proxy benutzen.${CL}"
}

do_update() {
  banner "Update"
  choose_ct
  step "Auf das Netzwerk warten" wait_for_network
  step "Yomibako aktualisieren (Einstellungen und Daten bleiben)" push_app
  step "Weboberfläche prüfen" wait_for_web
  echo -e "\n${GN}${BD}Fertig!${CL} Yomibako $(pct exec "$CTID" -- /opt/yomibako/venv/bin/yomibako --version) läuft auf $(ct_url)"
}

do_uninstall() {
  banner "Deinstallation"
  choose_ct
  warn "Container $CTID ($(pct config "$CTID" | sed -n 's/^hostname: //p')) wird gelöscht, mit allen Konten, Lesezeichen und Fortschritten."
  info "Dein Manga-Ordner auf dem Host bleibt unverändert."
  confirm_always "Container $CTID endgültig löschen?" || die "Abgebrochen, nichts gelöscht"
  step "Container $CTID stoppen" pct stop "$CTID"
  step "Container $CTID löschen" pct destroy "$CTID" --purge
}

# Per curl gestartet liegen die Projektdateien nicht daneben: herunterladen und
# von dort weitermachen.
fetch_source() {
  local dir
  info "Lade $REPO ($REF) von GitHub …"
  dir=$(mktemp -d /tmp/yomibako-src.XXXXXX)
  if ! curl -fsSL "https://codeload.github.com/$REPO/tar.gz/$REF" | tar -xz -C "$dir" --strip-components=1; then
    rm -rf "$dir"
    die "Download fehlgeschlagen. Internetverbindung, YB_REPO und YB_REF prüfen."
  fi
  [[ -f $dir/install.sh && -f $dir/yomibako/app.py ]] || die "Der Download ist unvollständig"
  YB_FETCHED_SRC="$dir" exec bash "$dir/install.sh" ${ORIG_ARGS[@]+"${ORIG_ARGS[@]}"}
}

[[ $EUID -eq 0 ]] || die "Bitte als root ausführen"
command -v pveversion >/dev/null 2>&1 || die "Dieses Skript läuft auf dem Proxmox-Host, nicht im Container"
if [[ -n ${YB_FETCHED_SRC:-} && $SRC == "$YB_FETCHED_SRC" ]]; then
  trap 'rm -rf "$YB_FETCHED_SRC"' EXIT
elif [[ $ACTION != uninstall && ! ( -f $SRC/yomibako/app.py && -f $SRC/deploy/install.sh ) ]]; then
  fetch_source
fi

case $ACTION in
  install) do_install ;;
  update) do_update ;;
  uninstall) do_uninstall ;;
esac
