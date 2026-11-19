#!/bin/sh
# Baut libwsianon-plan.so: die Quellen von WSI-Anon (fremd/wsi-anon/src, unverändert) mit den dokumentierten
# Korrekturen aus fremd/wsi-anon/korrekturen/ und plan-file.c als Dateischicht, die Änderungen aufzeichnet statt sie
# zu schreiben.
set -eu
hier=$(cd "$(dirname "$0")" && pwd)
aus="${1:-$hier/libwsianon-plan.so}"
bau=$(mktemp -d)
trap 'rm -rf "$bau"' EXIT
cp "$hier"/../fremd/wsi-anon/src/* "$bau"/
# Dokumentierte Korrekturen (fremd/wsi-anon/HERKUNFT.md), gefunden am 18.11.2026 mit AddressSanitizer und der
# Gegenprobe
python3 "$hier/../fremd/wsi-anon/korrekturen/anwenden.py" "$bau" >&2
quellen=$(ls "$bau"/*.c | grep -v -E '/(native-file|js-file|console-app|wsi-anonymizer-wasm)\.c$')
# shellcheck disable=SC2086
${CC:-gcc} -O2 -fPIC -shared -D_FILE_OFFSET_BITS=64 -w -I"$bau" $quellen "$hier/plan-file.c" -o "$aus"
echo "$aus"
