import datetime
import glob
import json
import os
import numpy as np
from PIL import Image
import pymupdf
import requests

URL_PDF = (
    "https://bmkg.go.id"
)

# Koordinat relatif Kepala Burung Papua Barat di DALAM kotak peta gelombang
CROP_PAPUA_BARAT = (0.76, 0.35, 0.91, 0.56)

# Titik koordinat relatif di DALAM gambar hasil crop Papua Barat (rx, ry)
TITIK_PERAIRAN = {
    "Perairan_Utara_Manokwari": (0.75, 0.25),
    "Teluk_Cenderawasih_Manokwari": (0.88, 0.55),
    "Perairan_Sorong_RajaAmpat": (0.18, 0.35),
    "Perairan_Fakfak_Kaimana": (0.35, 0.85),
}

LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": (30, 110, 235),
    "Rendah (0.5 - 1.25 m)": (45, 225, 175),
    "Sedang (1.25 - 2.5 m)": (245, 235, 45),
    "Tinggi (2.5 - 4.0 m)": (245, 145, 35),
    "Sangat Tinggi (4.0 - 6.0 m)": (235, 45, 45),
    "Ekstrem (> 6.0 m)": (185, 45, 215),
}


def potong_kotak_peta_berwarna(img_rgb):
  h_full, w_full, _ = img_rgb.shape

  batas_atas = int(h_full * 0.15)
  area_pencarian = img_rgb[batas_atas:, :, :]

  r = area_pencarian[:, :, 0].astype(int)
  g = area_pencarian[:, :, 1].astype(int)
  b = area_pencarian[:, :, 2].astype(int)

  # Deteksi piksel berwarna laut
  warna_laut = ((b - r > 30) | (g - r > 30) | (r - b > 40)) & (
      (r + g + b) > 130
  )

  kepadatan_baris = np.mean(warna_laut, axis=1)
  baris_valid = kepadatan_baris > 0.35

  # Cari blok vertikal kontinu terpanjang (yaitu kotak peta, mengabaikan footer di bawah)
  indeks_y = np.flatnonzero(baris_valid)
  if len(indeks_y) < 80:
    return None

  # Pisahkan blok jika ada jeda baris putih lebih dari 15 piksel
  jeda = np.flatnonzero(np.diff(indeks_y) > 15)
  awal_blok = 0
  blok_terbesar = (0, 0)

  for idx_jeda in list(jeda) + [len(indeks_y) - 1]:
    y_mulai = indeks_y[awal_blok]
    y_selesai = indeks_y[idx_jeda]
    if (y_selesai - y_mulai) > (blok_terbesar[1] - blok_terbesar[0]):
      blok_terbesar = (y_mulai, y_selesai)
    awal_blok = idx_jeda + 1

  y1_rel, y2_rel = blok_terbesar
  if (y2_rel - y1_rel) < 80:
    return None

  y1 = int(y1_rel) + batas_atas
  y2 = int(y2_rel) + batas_atas

  kepadatan_kolom = np.mean(warna_laut[y1_rel:y2_rel, :], axis=0)
  kolom_peta = np.flatnonzero(kepadatan_kolom > 0.15)

  if len(kolom_peta) < 100:
    return None

  x1, x2 = int(kolom_peta.min()), int(kolom_peta.max())
  return img_rgb[y1:y2, x1:x2]

def klasifikasi_warna_area(img_crop, rx, ry):
  h, w, _ = img_crop.shape
  cx = min(max(int(rx * w), 2), w - 3)
  cy = min(max(int(ry * h), 2), h - 3)

  area = img_crop[cy - 2 : cy + 3, cx - 2 : cx + 3].reshape(-1, 3)

  piksel_laut = []
  for r, g, b in area:
    rata = (int(r) + int(g) + int(b)) / 3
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
  for file_lama in glob.glob("peta_papua_barat/*.png"):
    os.remove(file_lama)

  response = requests.get(URL_PDF, timeout=30)
  response.raise_for_status()

  doc = pymupdf.open(stream=response.content, filetype="pdf")
  hasil_prakiraan = []
  xmin_rel, ymin_rel, xmax_rel, ymax_rel = CROP_PAPUA_BARAT
  hari_ke = 0

  # Mulai dari indeks 1 (halaman 2) untuk melewati halaman sampul berlogo BMKG
  for page_num in range(1, len(doc)):
    page = doc[page_num]
    pix = page.get_pixmap(dpi=200)
    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.h, pix.w, pix.n
    )
    img_rgb = img_array[:, :, :3] if pix.n == 4 else img_array

    peta_utama = potong_kotak_peta_berwarna(img_rgb)
    if peta_utama is None:
      continue

    hari_ke += 1
    ph, pw, _ = peta_utama.shape
    x1 = int(xmin_rel * pw)
    y1 = int(ymin_rel * ph)
    x2 = int(xmax_rel * pw)
    y2 = int(ymax_rel * ph)

    img_crop = peta_utama[y1:y2, x1:x2]
    nama_file_gambar = f"peta_papua_barat/hari_{hari_ke}.png"
    Image.fromarray(img_crop).save(nama_file_gambar)

    data_hari = {
        "hari_ke": hari_ke,
        "halaman_pdf": page_num + 1,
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
      "total_hari": hari_ke,
      "data": hasil_prakiraan,
  }

  with open("hasil_gelombang.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)
  print(f"Selesai! Berhasil memproses {hari_ke} peta harian.")


if __name__ == "__main__":
  main()
