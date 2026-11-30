import datetime
import json
import numpy as np
import pymupdf  # Pengganti import fitz agar bebas FutureWarning
import requests

URL_PDF = (
    "https://bmkg.go.id"
)

# Gunakan rasio koordinat (0.0 s/d 1.0) dari lebar (x) dan tinggi (y) gambar
# Angka di bawah sudah disesuaikan untuk ukuran peta BMKG
TITIK_PERAIRAN_RASIO = {
    "Perairan_Manokwari": (0.835, 0.440),
    "Laut_Natuna_Utara": (0.280, 0.340),
    "Selat_Sunda": (0.290, 0.580),
}

LEGENDA_WARNA = {
    "Tenang (0.1 - 0.5 m)": np.array([152, 230, 0]),
    "Rendah (0.5 - 1.25 m)": np.array([0, 197, 255]),
    "Sedang (1.25 - 2.5 m)": np.array([255, 255, 0]),
    "Tinggi (2.5 - 4.0 m)": np.array([255, 170, 0]),
    "Sangat Tinggi (4.0 - 6.0 m)": np.array([255, 0, 0]),
    "Ekstrem (> 6.0 m)": np.array([169, 0, 230]),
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

  doc = pymupdf.open(stream=response.content, filetype="pdf")
  hasil_prakiraan = []

  for page_num in range(1, len(doc)):
    page = doc[page_num]
    pix = page.get_pixmap(dpi=150)
    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.h, pix.w, pix.n
    )
    img_rgb = img_array[:, :, :3] if pix.n == 4 else img_array

    # Simpan gambar halaman 2 sekali saja untuk bahan pengecekan titik koordinat
    if page_num == 1:
      pix.save("cek_peta_halaman2.png")

    data_hari = {
        "halaman": page_num + 1,
        "hari_ke": page_num,
        "ukuran_gambar": f"{pix.w}x{pix.h}",
        "lokasi": {},
    }

    for nama_lokasi, (rx, ry) in TITIK_PERAIRAN_RASIO.items():
      # Konversi rasio menjadi indeks piksel yang aman di dalam batas gambar
      x = min(int(rx * pix.w), pix.w - 1)
      y = min(int(ry * pix.h), pix.h - 1)

      rgb = img_rgb[y, x]
      kategori = klasifikasi_warna(rgb)
      data_hari["lokasi"][nama_lokasi] = {
          "koordinat_piksel": [x, y],
          "rgb": rgb.tolist(),
          "prakiraan_gelombang": kategori,
      }

    hasil_prakiraan.append(data_hari)

  output = {
      "updated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
      "sumber": URL_PDF,
      "data": hasil_prakiraan,
  }

  with open("hasil_gelombang.json", "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2, ensure_ascii=False)
  print("Berhasil menyimpan hasil_gelombang.json")


if __name__ == "__main__":
  main()
