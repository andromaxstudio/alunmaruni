import datetime
import json
import fitz  # PyMuPDF
import numpy as np
import requests

URL_PDF = (
    "https://bmkg.go.id"
)

# Daftar titik koordinat piksel (x, y) pada gambar hasil render (DPI 150)
# Catatan: Sesuaikan angka (x, y) ini setelah mengecek posisi perairan yang Anda inginkan
TITIK_PERAIRAN = {
    "Perairan_Manokwari": (1365, 580),
    "Laut_Natuna_Utara": (460, 440),
    "Selat_Sunda": (475, 760),
}

# Referensi warna RGB legenda BMKG (estimasi standar peta gelombang BMKG)
LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": np.array([152, 230, 0]),  # Hijau muda
    "Rendah (0.5 - 1.25 m)": np.array([0, 197, 255]),  # Biru muda
    "Sedang (1.25 - 2.5 m)": np.array([255, 255, 0]),  # Kuning
    "Tinggi (2.5 - 4.0 m)": np.array([255, 170, 0]),  # Oranye
    "Sangat Tinggi (4.0 - 6.0 m)": np.array([255, 0, 0]),  # Merah
    "Ekstrem (> 6.0 m)": np.array([255, 0, 197]),  # Ungu/Magenta
}


def klasifikasi_warna(rgb_piksel):
  jarak_terdekat = float("inf")
  kategori_terpilih = "Tidak Diketahui"
  for kategori, rgb_ref in LEGENDA_WARNA.items():
    jarak = np.linalg.norm(rgb_piksel - rgb_ref)
    if jarak < jarak_terdekat:
      jarak_terdekat = jarak
      kategori_terpilih = kategori
  return kategori_terpilih


def main():
  response = requests.get(URL_PDF, timeout=30)
  response.raise_for_status()

  doc = fitz.open(stream=response.content, filetype="pdf")
  hasil_prakiraan = []

  # Halaman 2 s/d 8 (indeks 1 s/d 7) adalah peta harian 7 hari ke depan
  for page_num in range(1, len(doc)):
    page = doc[page_num]
    pix = page.get_pixmap(dpi=150)
    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.h, pix.w, pix.n
    )
    img_rgb = img_array[:, :, :3] if pix.n == 4 else img_array

    data_hari = {
        "halaman": page_num + 1,
        "hari_ke": page_num,
        "lokasi": {},
    }

    for nama_lokasi, (x, y) in TITIK_PERAIRAN.items():
      rgb = img_rgb[y, x]
      kategori = klasifikasi_warna(rgb)
      data_hari["lokasi"][nama_lokasi] = {
          "rgb": rgb.tolist(),
          "prakiraan_gelombang": kategori,
      }

    hasil_prakiraan.append(data_hari)

  output = {
      "updated_at_utc": datetime.datetime.utcnow().isoformat() + "Z",
      "sumber": URL_PDF,
      "data": hasil_prakiraan,
  }

  with open("hasil_gelombang.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)
  print("Berhasil menyimpan hasil_gelombang.json")


if __name__ == "__main__":
  main()
