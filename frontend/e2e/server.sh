#!/usr/bin/env bash
# Startet Yomibako mit frischen Beispielbüchern für die Browser-Tests.
# Läuft im Python, das PYTHON nennt (Vorgabe: python3 mit installiertem Yomibako).
set -euo pipefail
cd "$(dirname "$0")/../.."
python=${PYTHON:-python3}
dir=$(mktemp -d)
trap 'kill "${server:-}" "${anilist:-}" "${vine:-}" "${gcd:-}" "${nas:-}" "${nfs:-}" 2>/dev/null || true; wait; rm -rf "$dir"' EXIT
trap 'exit 0' TERM INT
export YOMIBAKO_MEDIA_DIR=$dir/media YOMIBAKO_DATA_DIR=$dir/data
export YOMIBAKO_HOST=127.0.0.1 YOMIBAKO_PORT=$1
"$python" scripts/demo_library.py "$dir/media"
mkdir -p "$dir/data/uploads/Papierkraniche"
# Dieselbe Serie lokal: ein Band doppelt, einer nur hier.
cp "$dir/media/Papierkraniche/Papierkraniche v01.cbz" "$dir/data/uploads/Papierkraniche/"
mv "$dir/media/Papierkraniche/Papierkraniche v04.cbz" "$dir/data/uploads/Papierkraniche/"
cp "$dir/media/Webtoon/Kapitel 1.cbz" "$dir/data/uploads/Solo.cbz"
# Serie mit Lücken; unterschiedlich lang, damit sie nicht als doppelte Dateien gelten
mkdir "$dir/media/Lücke"
for n in 1 3 6; do
  { cat "$dir/media/Webtoon/Kapitel 2.cbz"; head -c "$n" /dev/zero; } > "$dir/media/Lücke/Lücke v0$n.cbz"
done
# Ein Comic, dessen Cover der Ersatz für Comic Vine kennt; Heft 2 hat ein anderes
"$python" scripts/fake_comicvine.py --comic "$dir/data/uploads/Comics/Nachtfalke"
echo "geheim-123" | "$python" -m yomibako user-add --admin --stdin chef
# Ein „NAS“ für SMB und NFS, wo es die Server gibt
nas=
nfs=
mkdir -p "$dir/nas/Comics"
cp -r "$dir/media/Zwei Inseln" "$dir/nas/Comics/Vom NAS"
if [ -x /usr/bin/ganesha.nfsd ]; then
  "$python" tests/ganesha.py "$dir/nas" &
  nfs=$!
fi
if [ -x /usr/sbin/smbd ]; then
  "$python" tests/samba.py "$dir/nas" $(($1 + 2)) &
  nas=$!
fi
"$python" scripts/fake_anilist.py $(($1 + 1)) &
anilist=$!
export YOMIBAKO_ANILIST_URL=http://127.0.0.1:$(($1 + 1))
"$python" scripts/fake_comicvine.py $(($1 + 3)) &
vine=$!
"$python" scripts/fake_gcd.py $(($1 + 4)) &
gcd=$!
export YOMIBAKO_GCD_URL=http://127.0.0.1:$(($1 + 4))
export YOMIBAKO_COMICVINE_URL=http://127.0.0.1:$(($1 + 3))
"$python" -m yomibako serve &
server=$!
wait "$server"
