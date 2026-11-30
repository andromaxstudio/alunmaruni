import datetime
import json
import os
import numpy as np
from PIL import Image
import pymupdf
import requests

URL_PDF = (
    "https://bmkg.go.id"
)

# Koordinat relatif di DALAM kotak peta Indonesia (xmin, ymin, xmax, ymax)
CROP_PAPUA_BARAT = (0.76, 0.38, 0.91, 0.58)

# Titik koordinat relatif di DALAM gambar hasil crop Papua Barat (rx, ry)
TITIK_PERAIRAN = {
    "Perairan_Utara_Manokwari": (0.75, 0.25),
    "Teluk_Cenderawasih_Manokwari": (0.88, 0.55),
    "Perairan_Sorong_RajaAmpat": (0.18, 0.35),
    "Perairan_Fakfak_Kaimana": (0.35, 0.85),
}

# Referensi warna RGB legenda BMKG menggunakan tuple biasa agar aman saat disalin
LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": (30, 110, 235),
    "Rendah (0.5 - 1.25 m)": (45, 225, 175),
    "Sedang (1.25 - 2.5 m)": (245, 235, 45),
    "Tinggi (2.5 - 4.0 m)": (245, 145, 35),
    "Sangat Tinggi (4.0 - 6.0 m)": (235, 45, 45),
    "Ekstrem (> 6.0 m)": (185, 45, 215),
}


def deteksi_kotak_peta(img_rgb):
  # Cari piksel yang bukan putih bersih (RGB < 245) untuk membuang margin kertas
  non_putih = np.any(img_rgb < 245, axis=2)

  # Fokus ke bagian tengah halaman (antara 18% s/d 65% tinggi halaman) tempat peta berada
  h, w = non_putih.shape
  mask_tengah = np.zeros_like(non_putih)
  mask_tengah[int(h * 0.18) : int(h * 0.65), :] = non_putih[
      int(h * 0.18) : int(h * 0.65), :
  ]

  baris, kolom = np.where(mask_tengah)
  if len(baris) == 0:
    return 0, 0, w, h

  return int(kolom.min()), int(baris.min()), int(kolom.max()), int(baris.max())


def klasifikasi_warna_area(img_crop, rx, ry):
  h, w, _ = img_crop.shape
  cx = min(max(int(rx * w), 2), w - 3)
  cy = min(max(int(ry * h), 2), h - 3)

  area = img_crop[cy - 2 : cy + 3, cx - 2 : cx + 3].reshape(-1, 3)

  piksel_laut = []
  for r, g, b in area:
    rata = (int(r) + int(g) + int(b)) / 3
    # Abaikan garis hitam (< 60) dan warna abu-abu daratan (selisih R,G,B kecil)
    if rata > 60 and not (
        abs(int(r) - int(g)) < 15 and abs(int(g) - int(b)) < 15 and rata < 170
    ):
      piksel_laut.append((r, g, b))

  rgb_rata = np.median(piksel_laut if piksel_laut else area, axis=0)

  jarak_terdekat = float("inf")
  kategori_terpilih = "Tidak Diketahui"
  for kategori, rgb_ref in LEGENDA_WARNA.items():
    jarak = np.linalg.norm(rgb_rata - np.array(rgb_ref))
    if jarak < jarak_terdekat:
      jarak_terdekat = jarak
      kategori_terpilih = kategori

  return rgb_rata.astype(int).tolist(), kategori_terpilih


def main():
  os.makedirs("peta_papua_barat", exist_ok=True)
  response = requests.get(URL_PDF, timeout=30)
  response.raise_for_status()

  doc = pymupdf.open(stream=response.content, filetype="pdf")
  hasil_prakiraan = []

  xmin_rel, ymin_rel, xmax_rel, ymax_rel = CROP_PAPUA_BARAT

  for page_num in range(1, len(doc)):
    page = doc[page_num]
    pix = page.get_pixmap(dpi=250)
    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.h, pix.w, pix.n
    )
    img_rgb = img_array[:, :, :3] if pix.n == 4 else img_array

    # 1. Potong dulu area kotak peta utamanya agar bebas margin putih
    px1, py1, px2, py2 = deteksi_kotak_peta(img_rgb)
    peta_utama = img_rgb[py1:py2, px1:px2]

    # Simpan peta penuh halaman 2 sekali saja sebagai referensi visual
    if page_num == 1:
      Image.fromarray(peta_utama).save("peta_papua_barat/referensi_penuh.png")

    # 2. Potong bagian Kepala Burung Papua Barat dari dalam peta utama
    ph, pw, _ = peta_utama.shape
    x1 = int(xmin_rel * pw)
    y1 = int(ymin_rel * ph)
    x2 = int(xmax_rel * pw)
    y2 = int(ymax_rel * ph)

    img_crop = peta_utama[y1:y2, x1:x2]

    nama_file_gambar = f"peta_papua_barat/hari_{page_num}.png"
    Image.fromarray(img_crop).save(nama_file_gambar)

    data_hari = {
        "hari_ke": page_num,
        "gambar_crop": nama_file_gambar,
        "perairan": {},
    }

    for nama_lokasi, (rx, ry) in TITIK_PERAIRAN.items():
      rgb_val, kategori = klasifikasi_warna_area(img_crop, rx, ry)
      data_hari["perairan"][nama_lokasi] = {
          "rgb": rgb_val,
          "prakiraan_gelombang": kategori,
      }

    hasil_prakiraan.append(data_hari)

  output = {
      "updated_at_wit": datetime.datetime.now(
          datetime.timezone(datetime.timedelta(hours=9))
      ).isoformat(),
      "sumber": URL_PDF,
      "data": hasil_prakiraan,
  }

  with open("hasil_gelombang.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)
  print("Selesai! Peta penuh, crop Papua Barat, dan JSON berhasil diperbarui.")


if __name__ == "__main__":
  main()
