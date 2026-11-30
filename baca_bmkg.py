import datetime
import glob
import io
import json
import os
import numpy as np
from PIL import Image
import pymupdf
import requests

URL_PDF = (
    "https://bmkg.go.id"
)

# Koordinat relatif Kepala Burung Papua Barat di DALAM gambar peta gelombang asli
# Format: (xmin, ymin, xmax, ymax) dalam rentang 0.0 s/d 1.0
CROP_PAPUA_BARAT = (0.76, 0.35, 0.91, 0.55)

# Titik koordinat relatif di DALAM gambar hasil crop Papua Barat (rx, ry)
TITIK_PERAIRAN = {
    "Perairan_Utara_Manokwari": (0.75, 0.25),
    "Teluk_Cenderawasih_Manokwari": (0.88, 0.55),
    "Perairan_Sorong_RajaAmpat": (0.18, 0.35),
    "Perairan_Fakfak_Kaimana": (0.35, 0.85),
}

# Referensi warna RGB legenda BMKG
LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": (30, 110, 235),
    "Rendah (0.5 - 1.25 m)": (45, 225, 175),
    "Sedang (1.25 - 2.5 m)": (245, 235, 45),
    "Tinggi (2.5 - 4.0 m)": (245, 145, 35),
    "Sangat Tinggi (4.0 - 6.0 m)": (235, 45, 45),
    "Ekstrem (> 6.0 m)": (185, 45, 215),
}


def klasifikasi_warna_area(img_crop, rx, ry):
  h, w, _ = img_crop.shape
  cx = min(max(int(rx * w), 2), w - 3)
  cy = min(max(int(ry * h), 2), h - 3)

  area = img_crop[cy - 2 : cy + 3, cx - 2 : cx + 3].reshape(-1, 3)

  piksel_laut = []
  for r, g, b in area:
    rata = (int(r) + int(g) + int(b)) / 3
    # Abaikan piksel gelap (garis pantai/panah hitam) dan abu-abu daratan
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


def ekstrak_semua_peta_dari_pdf(doc):
  peta_ditemukan = []
  xref_sudah_diproses = set()

  for page in doc:
    for img_info in page.get_images(full=True):
      xref = img_info
      if xref in xref_sudah_diproses:
        continue
      xref_sudah_diproses.add(xref)

      base_image = doc.extract_image(xref)
      w, h = base_image["width"], base_image["height"]

      # Filter hanya gambar berukuran besar & melebar (landscape) seperti peta Indonesia
      if w >= 500 and h >= 250 and w > h:
        pil_img = Image.open(io.BytesIO(base_image["image"])).convert("RGB")
        arr = np.array(pil_img)

        # Pastikan gambar memiliki banyak piksel berwarna biru/hijau laut
        biru_atau_hijau = np.sum(
            (arr[:, :, 1] > 100) | (arr[:, :, 2] > 120)
        ) / (w * h)
        if biru_atau_hijau > 0.25:
          peta_ditemukan.append(arr)

  return peta_ditemukan


def main():
  # Siapkan folder & bersihkan file PNG lama agar tidak menumpuk
  os.makedirs("peta_papua_barat", exist_ok=True)
  for file_lama in glob.glob("peta_papua_barat/*.png"):
    os.remove(file_lama)

  response = requests.get(URL_PDF, timeout=30)
  response.raise_for_status()

  doc = pymupdf.open(stream=response.content, filetype="pdf")
  daftar_peta = ekstrak_semua_peta_dari_pdf(doc)

  print(f"Ditemukan {len(daftar_peta)} gambar peta gelombang di dalam PDF.")
  hasil_prakiraan = []
  xmin_rel, ymin_rel, xmax_rel, ymax_rel = CROP_PAPUA_BARAT

  for idx, peta_utama in enumerate(daftar_peta, start=1):
    ph, pw, _ = peta_utama.shape
    x1 = int(xmin_rel * pw)
    y1 = int(ymin_rel * ph)
    x2 = int(xmax_rel * pw)
    y2 = int(ymax_rel * ph)

    img_crop = peta_utama[y1:y2, x1:x2]
    nama_file_gambar = f"peta_papua_barat/hari_{idx}.png"
    Image.fromarray(img_crop).save(nama_file_gambar)

    data_hari = {
        "hari_ke": idx,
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
      "total_hari": len(daftar_peta),
      "data": hasil_prakiraan,
  }

  with open("hasil_gelombang.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)
  print("Selesai! Gambar crop bersih dan hasil_gelombang.json diperbarui.")


if __name__ == "__main__":
  main()
