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

# Area crop khusus wilayah Kepala Burung Papua Barat (xmin, ymin, xmax, ymax)
CROP_PAPUA_BARAT = (0.78, 0.36, 0.90, 0.49)

# Titik koordinat relatif di DALAM gambar hasil crop Papua Barat (0.0 s/d 1.0)
TITIK_PERAIRAN = {
    "Perairan_Utara_Manokwari": (0.75, 0.25),
    "Teluk_Cenderawasih_Manokwari": (0.88, 0.55),
    "Perairan_Sorong_RajaAmpat": (0.18, 0.35),
    "Perairan_Fakfak_Kaimana": (0.35, 0.85),
}

# Referensi warna RGB legenda BMKG
LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": np.array([20, 110, 230]),  # Biru
    "Rendah (0.5 - 1.25 m)": np.array([20, 235, 175]),  # Hijau toska
    "Sedang (1.25 - 2.5 m)": np.array([250, 230, 30]),  # Kuning
    "Tinggi (2.5 - 4.0 m)": np.array([250, 140, 20]),  # Oranye
    "Sangat Tinggi (4.0 - 6.0 m)": np.array([235, 35, 35]),  # Merah
    "Ekstrem (> 6.0 m)": np.array([180, 30, 200]),  # Ungu
}


def klasifikasi_warna_area(img_crop, rx, ry):
  h, w, _ = img_crop.shape
  cx = min(max(int(rx * w), 2), w - 3)
  cy = min(max(int(ry * h), 2), h - 3)

  # Ambil area kotak 5x5 piksel di sekitar titik agar tidak terkena garis panah hitam
  area = img_crop[cy - 2 : cy + 3, cx - 2 : cx + 3].reshape(-1, 3)

  # Abaikan piksel gelap (garis pantai/panah hitam) dan abu-abu daratan
  piksel_laut = [
      p
      for p in area
      if np.mean(p) > 60
      and not (abs(int(p[0]) - int(p[2])) < 15 and int(p[0]) < 160)
  ]
  rgb_rata = np.median(piksel_laut if piksel_laut else area, axis=0)

  jarak_terdekat = float("inf")
  kategori_terpilih = "Tidak Diketahui"
  for kategori, rgb_ref in LEGENDA_WARNA.items():
    jarak = np.linalg.norm(rgb_rata - rgb_ref)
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

  for page_num in range(1, len(doc)):
    page = doc[page_num]
    pix = page.get_pixmap(dpi=250)
    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.h, pix.w, pix.n
    )
    img_rgb = img_array[:, :, :3] if pix.n == 4 else img_array

    # Hitung batas piksel untuk crop wilayah Kepala Burung Papua Barat
    x1 = int(CROP_PAPUA_BARAT[0] * pix.w)
    y1 = int(CROP_PAPUA_BARAT[1] * pix.h)
    x2 = int(CROP_PAPUA_BARAT[2] * pix.w)
    y2 = int(CROP_PAPUA_BARAT[3] * pix.h)

    img_crop = img_rgb[y1:y2, x1:x2]

    # Simpan gambar potongan per hari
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
  print("Selesai! Gambar crop dan hasil_gelombang.json berhasil dibuat.")


if __name__ == "__main__":
  main()
