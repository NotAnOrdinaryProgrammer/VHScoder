#!/bin/bash
set -e

if [ -z "$1" ] || [ -z "$2" ]; then
    echo "Használat: $0 <rögzített_videó.mkv/avi> <visszaállítandó_fájlnév>"
    echo "Példa: $0 vhs_capture.mkv visszaallitott_zene.mp3"
    echo "Példa: $0 vhs_capture.mkv kitomoritheto.zip"
    exit 1
fi

VIDEO_IN="$1"
OUTPUT_FILE="$2"

if [ ! -f "$VIDEO_IN" ]; then
    echo "HIBA: A rögzített videó ($VIDEO_IN) nem található!"
    exit 1
fi

echo "=== 1. Képkockák könyvtár előkészítése ==="
rm -rf vhs_kockak/*
mkdir -p vhs_kockak

echo "=== 2. Képkockák kibontása a videóból ==="
ffmpeg -y -i "$VIDEO_IN" -vsync 0 vhs_kockak/frame_%05d.png

echo "=== 3. Dekódolás és fájl visszaállítása ==="
python3 pcm_vhs_v5.py dec "$OUTPUT_FILE" 'vhs_kockak/frame_*.png'

if [ -f "$OUTPUT_FILE" ]; then
    echo "=========================================="
    echo "[SIKER] Fájl visszaállítva: $OUTPUT_FILE"
    echo "Visszaállított MD5 hash: $(md5sum "$OUTPUT_FILE" | awk '{print $1}')"
    echo "=========================================="
fi