import sys
import os
import glob
import struct
import zlib
import numpy as np
from PIL import Image
import wave

# PAL 720x576 szabvány kompozit-biztos geometriával
WIDTH = 720
HEIGHT = 576

# Tágasabb margók az analóg overscan és torzítások elkerülésére
TOP_MARGIN = 48
LEFT_MARGIN = 40

# Kompozitbarát blokkméret (2.2 MHz sávszélesség)
BLOCK_W = 16
BLOCK_H = 6

COLS = 40                      # 40 oszlop = 5 bájt soronként
ROWS = 80                      # 80 sor

BYTES_PER_ROW = COLS // 8      # 5 bájt / sor
DATA_ROWS = ROWS               # 80 sor
RAW_FRAME_BYTES = BYTES_PER_ROW * DATA_ROWS    # 400 bájt / kép

HEADER_SIZE = 6                # Magic (2B) + ID (2B) + CRC16 (2B)
FRAME_PAYLOAD = RAW_FRAME_BYTES - HEADER_SIZE  # 394 bájt adat / kép
MAGIC = b'\xaa\x55'

# Broadcast szintek (megelőzi a szintvágást a konverterben)
LEVEL_BLACK = 16
LEVEL_WHITE = 235

def create_calibration_frame():
    img = np.full((HEIGHT, WIDTH), LEVEL_BLACK, dtype=np.uint8)
    img[16:HEIGHT-16, 16:24] = LEVEL_WHITE
    img[16:HEIGHT-16, WIDTH-24:WIDTH-16] = LEVEL_WHITE
    img[16:24, 16:WIDTH-16] = LEVEL_WHITE
    img[HEIGHT-24:HEIGHT-16, 16:WIDTH-16] = LEVEL_WHITE
    
    step_w = (WIDTH - 80) // 8
    for i in range(8):
        val = int(LEVEL_BLACK + i * ((LEVEL_WHITE - LEVEL_BLACK) / 7))
        img[32:90, 40 + i * step_w : 40 + (i + 1) * step_w] = val
        img[HEIGHT-90:HEIGHT-32, 40 + i * step_w : 40 + (i + 1) * step_w] = (LEVEL_WHITE + LEVEL_BLACK) - val
        
    cb = (np.indices((HEIGHT - 200, WIDTH - 80))[0] // 16 + np.indices((HEIGHT - 200, WIDTH - 80))[1] // 16) % 2
    img[100:HEIGHT-100, 40:WIDTH-40] = np.where(cb == 1, LEVEL_WHITE, LEVEL_BLACK)
    return Image.fromarray(img, mode='L')

def generate_hifi_audio(filename, total_frames, parity_stream):
    sample_rate = 48000
    duration_sec = (total_frames * 2 + 50) / 25.0
    num_samples = int(sample_rate * duration_sec)
    
    t = np.linspace(0, duration_sec, num_samples, endpoint=False)
    left_channel = (np.sin(2 * np.pi * 1000 * t) * 20000).astype(np.int16)
    
    right_channel = np.zeros(num_samples, dtype=np.int16)
    bytes_arr = np.frombuffer(parity_stream, dtype=np.uint8)
    if len(bytes_arr) > 0:
        for idx, b in enumerate(bytes_arr):
            pos = int((idx + 25 * BYTES_PER_ROW) * (sample_rate / (25 * BYTES_PER_ROW)))
            if pos < num_samples - 60:
                right_channel[pos:pos+30] = int((b / 255.0) * 28000)

    stereo_data = np.empty((num_samples, 2), dtype=np.int16)
    stereo_data[:, 0] = left_channel
    stereo_data[:, 1] = right_channel

    with wave.open(filename, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo_data.tobytes())

def encode(src_file, out_prefix, wav_out):
    with open(src_file, 'rb') as f:
        data = f.read()

    payload = struct.pack(">I", len(data)) + data
    total_frames = (len(payload) + FRAME_PAYLOAD - 1) // FRAME_PAYLOAD
    print(f"Kódolás (Kompozit mód): {len(data)} bájt -> {total_frames} adatképkocka.")

    os.makedirs(os.path.dirname(out_prefix) if os.path.dirname(out_prefix) else '.', exist_ok=True)

    calib = create_calibration_frame()
    frame_cnt = 0
    for _ in range(25):
        calib.save(f"{out_prefix}_{frame_cnt:05d}.png")
        frame_cnt += 1

    xor_parity_stream = bytearray()

    for i in range(total_frames):
        chunk = payload[i * FRAME_PAYLOAD : (i + 1) * FRAME_PAYLOAD]
        if len(chunk) < FRAME_PAYLOAD:
            chunk = chunk.ljust(FRAME_PAYLOAD, b'\x00')

        raw_payload_arr = np.frombuffer(chunk, dtype=np.uint8)
        padded_len = ((len(raw_payload_arr) + BYTES_PER_ROW - 1) // BYTES_PER_ROW) * BYTES_PER_ROW
        arr_to_xor = np.pad(raw_payload_arr, (0, padded_len - len(raw_payload_arr)), 'constant').reshape((-1, BYTES_PER_ROW))
        frame_parity = np.bitwise_xor.reduce(arr_to_xor, axis=0)
        xor_parity_stream.extend(frame_parity.tobytes())

        crc = zlib.crc32(chunk) & 0xFFFF
        frame_bytes = MAGIC + struct.pack(">HH", i, crc) + chunk

        bits = np.unpackbits(np.frombuffer(frame_bytes, dtype=np.uint8))
        grid = bits.reshape((DATA_ROWS, BYTES_PER_ROW * 8))

        canvas = np.full((HEIGHT, WIDTH), LEVEL_BLACK, dtype=np.uint8)
        pixel_grid = np.where(grid == 1, LEVEL_WHITE, LEVEL_BLACK).astype(np.uint8)
        scaled = np.repeat(np.repeat(pixel_grid, BLOCK_H, axis=0), BLOCK_W, axis=1)
        canvas[TOP_MARGIN:TOP_MARGIN + scaled.shape[0], LEFT_MARGIN:LEFT_MARGIN + scaled.shape[1]] = scaled

        # Vastagabb, 12 px széles analóg referenciavonal a bal szélen
        canvas[TOP_MARGIN:TOP_MARGIN + scaled.shape[0], 12:24] = LEVEL_WHITE

        # 2x redundancia
        for _ in range(2):
            Image.fromarray(canvas, mode='L').save(f"{out_prefix}_{frame_cnt:05d}.png")
            frame_cnt += 1

    for _ in range(25):
        calib.save(f"{out_prefix}_{frame_cnt:05d}.png")
        frame_cnt += 1

    generate_hifi_audio(wav_out, total_frames, xor_parity_stream)
    print(f"Kész! Generálva: {frame_cnt} képkocka és Hi-Fi hangsáv: {wav_out}")

def decode(dest_file, frames_glob, wav_in=None):
    files = sorted(glob.glob(frames_glob))
    if not files:
        print("Hiba: Nem találhatók képkockák!")
        return

    frames_dict = {}
    print(f"Feldolgozás: {len(files)} képkocka elemzése...")

    block_w, block_h = BLOCK_W, BLOCK_H
    cols, rows = COLS, ROWS

    for fpath in files:
        img = Image.open(fpath).convert('L')
        arr = np.array(img)

        # Kalibrációs ábrák kiszűrése
        if np.std(arr[HEIGHT//2, 200:400]) > 80 and np.mean(arr[32:60, 32:60]) < 30:
            continue

        # 1. Fehér referenciavonal dinamikus megkeresése
        mid_lines = arr[100:400, :]
        x_profile = np.mean(mid_lines, axis=0)
        ref_x = int(np.argmax(x_profile[:80]))

        best_chunk = None
        best_id = None
        found_valid = False

        # 2. Pásztázás a referenciavonalhoz képest
        for dy in range(-12, 13):
            for dx in range(-4, 5):
                y_start = TOP_MARGIN + dy
                x_start = ref_x + 24 + dx

                crop = arr[y_start : y_start + rows * block_h, x_start : x_start + cols * block_w]
                if crop.shape != (rows * block_h, cols * block_w):
                    continue

                min_v = int(np.min(crop))
                max_v = int(np.max(crop))
                if max_v - min_v < 40:
                    continue

                thresh = (min_v + max_v) // 2
                samples = crop[block_h//2::block_h, block_w//2::block_w] > thresh
                bits = samples[:rows, :cols].astype(np.uint8)
                raw_b = np.packbits(bits).tobytes()

                if raw_b[:2] == MAGIC:
                    frame_id, exp_crc = struct.unpack(">HH", raw_b[2:6])
                    chunk = raw_b[6:RAW_FRAME_BYTES]
                    act_crc = zlib.crc32(chunk) & 0xFFFF

                    best_id = frame_id
                    if exp_crc == act_crc:
                        best_chunk = chunk
                        found_valid = True
                        break
            if found_valid:
                break

        if found_valid:
            if best_id not in frames_dict:
                print(f"[+] Frame #{best_id:03d} CRC rendben.")
                frames_dict[best_id] = best_chunk
        elif best_id is not None:
            # Csak akkor jelezzük a sérülést, ha ezt a frame-et még nem mentettük el hibátlanul
            if best_id not in frames_dict:
                print(f"[!] Frame #{best_id:03d} sérült ezen a kockán (CRC eltérés).")

    if not frames_dict:
        print("Hiba: Nem sikerült érvényes képkockát találni.")
        return

    sorted_ids = sorted(frames_dict.keys())
    print(f"\nSikeresen kinyert tiszta képkockák száma: {len(sorted_ids)}")

    expected_ids = set(range(max(sorted_ids) + 1))
    missing = expected_ids - set(sorted_ids)
    if missing:
        print(f"[FIGYELEM] Hiányzó képkockák az adatláncból: {sorted(list(missing))}")
    else:
        print("[OK] Minden képkocka hiánytalanul megvan!")

    assembled = bytearray()
    for idx in sorted_ids:
        assembled.extend(frames_dict[idx])

    if len(assembled) < 4:
        print("Hiba: Túl kevés adat a visszaállításhoz.")
        return

    file_len = struct.unpack(">I", assembled[:4])[0]
    payload = assembled[4:4 + file_len]

    with open(dest_file, 'wb') as f:
        f.write(payload)

    print(f"\nKész! {len(payload)} bájt sikeresen visszaállítva -> {dest_file}")
if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Használat:")
        print("  python3 pcm_vhs_v4_2.py enc <forrásfájl> <frames_prefix> <hifi_audio.wav>")
        print("  python3 pcm_vhs_v4_2.py dec <kimeneti_fájl> '<frames_glob>' [hifi_audio.wav]")
        sys.exit(1)

    if sys.argv[1] == 'enc':
        wav = sys.argv[4] if len(sys.argv) > 4 else "hifi_parity.wav"
        encode(sys.argv[2], sys.argv[3], wav)
    elif sys.argv[1] == 'dec':
        wav = sys.argv[4] if len(sys.argv) > 4 else None
        decode(sys.argv[2], sys.argv[3], wav)
