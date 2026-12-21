#!/bin/sh
# Gibo-boot : prépare la clé USB sous Linux (installe Ventoy, puis copie le dossier gibo).
# Usage : sh install.sh            (--force pour un support non USB, ex. carte SD)
set -eu
V=1.1.19
SHA=7eaa775fc5ecaef75ee81b5f0e98c976560db8e1d4032190ea8d70144da1e4a9
ICI=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || exec sudo sh "$0" "$@"

echo "Clés USB détectées :"
lsblk -d -n -o PATH,SIZE,TRAN,MODEL | awk '$3=="usb"'
printf "Clé à utiliser (ex. /dev/sdb) : "
read -r D
[ -b "$D" ] || { echo "$D n'est pas un disque."; exit 1; }
if [ "${1:-}" != --force ] && [ "$(lsblk -d -n -o TYPE,TRAN "$D" | tr -s ' ')" != "disk usb" ]; then
    echo "Refusé : $D n'est pas une clé USB entière (protection contre l'effacement d'un disque interne)."
    exit 1
fi

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
F=ventoy-$V-linux.tar.gz
PRET=
for U in "https://github.com/ventoy/Ventoy/releases/download/v$V/$F" \
         "https://downloads.sourceforge.net/project/ventoy/v$V/$F"; do
    echo "Téléchargement de Ventoy $V…"
    if curl -fL --progress-bar -o "$T/$F" "$U" && echo "$SHA  $T/$F" | sha256sum -c - >/dev/null 2>&1; then
        PRET=1
        break
    fi
done
[ -n "$PRET" ] || { echo "Téléchargement de Ventoy impossible ou fichier corrompu."; exit 1; }
tar -xzf "$T/$F" -C "$T"

for p in $(lsblk -n -o PATH "$D" | tail -n +2); do umount "$p" 2>/dev/null || true; done
cd "$T/ventoy-$V"
if sh ./Ventoy2Disk.sh -l "$D" 2>&1 | grep -q "Ventoy Version in Disk"; then   # -l rend 0 même sans Ventoy
    echo "Ventoy est déjà sur cette clé : mise à jour, les ISO sont conservées."
    sh ./Ventoy2Disk.sh -u -s "$D"
else
    sh ./Ventoy2Disk.sh -i -s "$D"   # Ventoy demande lui-même deux confirmations avant d'effacer
fi
cd /

sync
command -v partprobe >/dev/null && partprobe "$D" || true
sleep 2
P=$(lsblk -n -o PATH "$D" | sed -n 2p)
M=$(mktemp -d)
mount "$P" "$M" 2>/dev/null || mount -t exfat-fuse "$P" "$M" 2>/dev/null || {
    echo "Ventoy est installé, mais ce Linux ne sait pas lire l'exFAT : copier le dossier gibo sur la clé à la main."
    exit 1
}
cp -r "$ICI/gibo" "$M/"
sync
umount "$M"
rmdir "$M"
echo "Clé prête. Il reste à copier vos ISO dessus (Windows 11, SystemRescue…)."
