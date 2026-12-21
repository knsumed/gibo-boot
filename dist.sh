#!/bin/sh
# Fabrique les archives à publier : dist/gibo-boot-windows.zip et dist/gibo-boot-linux.tar.xz
set -eu
cd "$(dirname "$0")"
rm -rf dist && mkdir -p dist/gibo-boot
cp -r gibo README.md dist/gibo-boot/
rm -rf dist/gibo-boot/gibo/__pycache__ dist/gibo-boot/gibo/*.log
cd dist
cp ../install.sh gibo-boot/ && tar -cJf gibo-boot-linux.tar.xz gibo-boot && rm gibo-boot/install.sh
cp ../install.bat ../install.ps1 gibo-boot/ && zip -qr gibo-boot-windows.zip gibo-boot
rm -rf gibo-boot
ls -l
