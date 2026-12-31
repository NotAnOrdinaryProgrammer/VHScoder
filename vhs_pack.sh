#!/bin/bash
set -e

if [ -z "$1" ]; then
    echo "Használat: $0 <menteni_kívánt_fájl>"
    echo "Példa: $0 source.jpg"
    echo "Példa: $0 archivum.zip"
    exit 1
fi

INPUT_FILE="$1"
OUTPUT="vhs_export.mkv"
AUDIO="hifi_parity.wav"
FRAME_DIR="frames"

if [ ! -f "$INPUT_FILE" ]; then
    echo "HIBA: A forrásfájl ($INPUT_FILE) nem található!"
    exit 1
fi

echo "=== 1. Előző munkamenet takarítása ==="
rm -rf "$FRAME_DIR"/*
mkdir -p "$FRAME_DIR"

echo "=== 2. Kódolás PCM képkockákba és HiFi WAV generálás ==="
# frames/vhs_frame előtaggal hívjuk, így tiszta vhs_frame_00000.png nevek jönnek létre
python3 pcm_vhs_v5.py enc "$INPUT_FILE" "$FRAME_DIR/vhs_frame" "$AUDIO"

echo "=== 3. Képkockák ellenőrzése ==="
shopt -s nullglob
frames=("$FRAME_DIR"/*.png)

if [ ${#frames[@]} -eq 0 ]; then
    echo "HIBA: Nem generálódtak képkockák!"
    exit 1
fi

echo "[OK] ${#frames[@]} db képkocka készen áll az összefűzésre."

echo "=== 4. FFmpeg összefűzés stabil 25 fps profillal ==="
ffmpeg -y \
    -framerate 25 \
    -pattern_type glob \
    -i "$FRAME_DIR/*.png" \
    -i "$AUDIO" \
    -c:v libx264 \
    -crf 1 \
    -preset veryfast \
    -pix_fmt yuv420p \
    -c:a pcm_s16le \
    -r 25 \
    "$OUTPUT"

echo "=========================================="
echo "[SIKER] A videó elkészült: $OUTPUT"
echo "Kiküldheted a szalagra!"
echo "Eredeti MD5: $(md5sum "$INPUT_FILE" | awk '{print $1}')"
echo "=========================================="
