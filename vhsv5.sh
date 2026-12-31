#!/bin/bash
FRAME_DIR="frames"
PREFIX="vhs_frame_"
AUDIO="hifi_parity.wav"
OUTPUT="vhs_export.mkv"

echo "=== 1. Képkockák sorszámozásának ellenőrzése ==="
shopt -s nullglob
frames=("$FRAME_DIR"/"$PREFIX"*.png)

if [ ${#frames[@]} -eq 0 ]; then
    echo "HIBA: Nem találhatók képkockák a $FRAME_DIR könyvtárban!"
    exit 1
fi

first_frame_str=$(basename "${frames[0]}" | sed -E 's/.*_([0-9]+)\.png/\1/')
last_frame_str=$(basename "${frames[-1]}" | sed -E 's/.*_([0-9]+)\.png/\1/')

first_frame=$((10#$first_frame_str))
last_frame=$((10#$last_frame_str))

expected_count=$((last_frame - first_frame + 1))
actual_count=${#frames[@]}

if [ "$expected_count" -ne "$actual_count" ]; then
    echo "HIBA: Hiányzó képkockák! Várt: $expected_count, Talált: $actual_count"
    exit 1
else
    echo "[OK] Minden képkocka hiánytalanul megvan ($actual_count db)."
    echo "Első: $first_frame_str, Utolsó: $last_frame_str"
fi

if [ ! -f "$AUDIO" ]; then
    echo "HIBA: A hangfájl ($AUDIO) nem található!"
    exit 1
fi

echo -e "\n=== 2. FFmpeg összefűzés stabil 25 fps profillal ==="
ffmpeg -y \
    -framerate 25 \
    -start_number "$first_frame" \
    -i "$FRAME_DIR/$PREFIX%05d.png" \
    -i "$AUDIO" \
    -c:v libx264 \
    -crf 1 \
    -preset veryfast \
    -pix_fmt yuv420p \
    -c:a pcm_s16le \
    -r 25 \
    "$OUTPUT"

if [ $? -eq 0 ]; then
    echo -e "\n[SIKER] A videó elkészült: $OUTPUT"
fi
