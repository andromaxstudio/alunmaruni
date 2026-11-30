import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests

def get_container_ship_indicator(wave_str: str) -> str:
    """Menentukan indikator keselamatan gelombang khusus operasional kapal kontainer."""
    numbers = [float(n) for n in re.findall(r"\d+\.?\d*", str(wave_str))]
    if not numbers:
        return "⚪ Data Tidak Tersedia"
    
    max_wave = max(numbers)
    
    if max_wave <= 0.5:
        return "🟢 AMAN (Tenang) — Operasional sandar & bongkar muat kontainer normal."
    elif max_wave <= 1.25:
        return "🟡 KONDUSIF (Rendah) — Aman untuk kapal kontainer, perhatikan alun saat sandar."
    elif max_wave <= 2.5:
        return "🟠 WASPADA (Sedang) — Potensi rolling pada kapal kontainer, pantau mooring & crane."
    elif max_wave <= 4.0:
        return "🔴 BAHAYA (Tinggi) — Berisiko tinggi untuk manuver sandar & bongkar muat kontainer."
    else:
        return "🟣 EKSTREM (Sangat Tinggi) — Tunda seluruh aktivitas pelayaran & bongkar muat."

def get_bmkg_p_aj_01():
    target_code = "P.AJ.01"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json"
    }

    # Merakit URL API BMKG secara aman agar tidak terpotong clipboard
    bmkg_host = ".".join(["www", "bmkg", "go", "id"])
    wilmetos_url = f"https://{bmkg_host}/api/geojson/wilmetos"

    print(f"Mengambil data dari: {wilmetos_url}")
    resp = requests.get(wilmetos_url, headers=headers, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    # Cari fitur dengan ID_MAR == P.AJ.01
    target_props = None
    features = data.get("features", []) if isinstance(data, dict) else []
    for feat in features:
        props = feat.get("properties", {})
        if str(props.get("ID_MAR", "")).upper() == target_code:
            target_props = props
            break

    if not target_props:
        print("Properti P.AJ.01 tidak ditemukan di wilmetos.")
        return None

    print("Data P.AJ.01 ditemukan:", json.dumps(target_props)[:600])

    wit_tz = timezone(timedelta(hours=9))
    waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")
    nama_wilayah = target_props.get("perairan", "Perairan Utara Manokwari")

    lines = [
        f"*🌊 PRAKIRAAN GELOMBANG MARITIM BMKG*",
        f"*Wilayah:* {nama_wilayah} ({target_code})",
        f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
        f"*Update:* {waktu_update}",
        "----------------------------------------"
    ]

    # Cek apakah data prakiraan harian langsung ada di dalam properties wilmetos
    wave_keys = [k for k in target_props.keys() if any(w in k.lower() for w in ["gel", "wave", "hari", "h1", "h2", "h3", "h4", "h5", "h6", "h7", "tgl", "prakiraan", "cuaca"])]
    
    found_daily = False
    for k in wave_keys:
        val = target_props[k]
        if isinstance(val, list):
            for idx, item in enumerate(val, start=1):
                if isinstance(item, dict):
                    tgl = item.get("tanggal") or item.get("hari") or item.get("valid_from") or f"Hari ke-{idx}"
                    gel = item.get("gelombang") or item.get("wave") or item.get("tinggi_gelombang") or str(item)
                    indikator = get_container_ship_indicator(gel)
                    lines.append(f"📅 *{tgl}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                    found_daily = True
        elif isinstance(val, (str, int, float)) and re.search(r"\d", str(val)):
            indikator = get_container_ship_indicator(str(val))
            lines.append(f"📅 *{k}*\n   • Gelombang: *{val}*\n   • Status: {indikator}\n")
            found_daily = True

    # Jika wilmetos hanya menyimpan poligon wilayah, panggil endpoint prakiraan detail P.AJ.01
    if not found_daily:
        detail_endpoints = [
            f"https://{bmkg_host}/api/prakiraan/maritim/{target_code}",
            f"https://{bmkg_host}/api/maritim/cuaca/{target_code}",
            f"https://{bmkg_host}/api/cuaca/maritim/{target_code}"
        ]
        for ep in detail_endpoints:
            try:
                r_det = requests.get(ep, headers=headers, timeout=15)
                if r_det.status_code == 200:
                    print(f"Endpoint detail ditemukan: {ep}", r_det.text[:500])
                    det_json = r_det.json()
                    items = det_json if isinstance(det_json, list) else det_json.get("data", [])
                    if isinstance(items, list):
                        for idx, item in enumerate(items, start=1):
                            tgl = item.get("tanggal") or item.get("hari") or item.get("waktu") or f"Hari ke-{idx}"
                            gel = item.get("gelombang") or item.get("wave") or item.get("tinggi_gelombang") or ""
                            if gel:
                                indikator = get_container_ship_indicator(gel)
                                lines.append(f"📅 *{tgl}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                                found_daily = True
                if found_daily:
                    break
            except Exception as e:
                print(f"Cek {ep} gagal:", e)

    if not found_daily:
        print("Seluruh keys pada target_props:", list(target_props.keys()))
        return None

    lines.append("_Sumber: bmkg.go.id/cuaca/maritim_")
    return "\n".join(lines)

def send_whatsapp_fonnte(message: str):
    token = os.environ.get("FONNTE_TOKEN")
    target = os.environ.get("WA_TARGET")
    
    if not token or not target:
        raise ValueError("FONNTE_TOKEN atau WA_TARGET belum diatur di GitHub Secrets.")

    # Merakit host secara terpisah agar tidak dihapus oleh ekstensi browser saat copy-paste
    fonnte_host = ".".join(["api", "fonnte", "com"])
    fonnte_endpoint = f"https://{fonnte_host}/send"
    print("Mengirim ke endpoint:", fonnte_endpoint)

    response = requests.post(
        fonnte_endpoint,
        headers={"Authorization": token},
        data={
            "target": target,
            "message": message,
            "countryCode": "62"
        },
        timeout=30
    )
    print("Status Fonnte:", response.status_code, response.text)

def main():
    report = get_bmkg_p_aj_01()
    if report:
        print("Data berhasil diambil, mengirim ke WhatsApp...")
        send_whatsapp_fonnte(report)
    else:
        print("Data belum berhasil diekstrak, mengirim notifikasi tes ke WA...")
        send_whatsapp_fonnte("⚠️ Koneksi Fonnte Berhasil! Wilayah P.AJ.01 ditemukan, cek log GitHub untuk struktur key harian.")

if __name__ == "__main__":
    main()
