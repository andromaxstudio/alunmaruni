import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests

def get_container_ship_indicator(wave_str: str) -> str:
    """Menentukan indikator keselamatan gelombang khusus operasional kapal kontainer."""
    numbers = [float(n.replace(",", ".")) for n in re.findall(r"\d+[.,]?\d*", str(wave_str))]
    if not numbers:
        return "⚪ Data Tidak Tersedia"
    
    max_wave = max(numbers)
    
    if max_wave <= 0.5:
        return "🟢 AMAN (Tenang) — Operasional sandar & bongkar muat normal."
    elif max_wave <= 1.25:
        return "🟡 KONDUSIF (Rendah) — Aman untuk kontainer, perhatikan alun saat sandar."
    elif max_wave <= 2.5:
        return "🟠 WASPADA (Sedang) — Potensi rolling pada kapal, pantau mooring & crane."
    elif max_wave <= 4.0:
        return "🔴 BAHAYA (Tinggi) — Berisiko tinggi untuk manuver sandar & bongkar muat."
    else:
        return "🟣 EKSTREM (Sangat Tinggi) — Tunda seluruh aktivitas pelayaran & bongkar muat."

def fetch_open_bmkg_maritim():
    target_code = "P.AJ.01"
    target_name = "Perairan Utara Manokwari"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*"
    }

    # Daftar endpoint JSON terbuka BMKG Maritim yang sering bebas Cloudflare
    peta_host = ".".join(["peta-maritim", "bmkg", "go", "id"])
    api_host = ".".join(["api", "bmkg", "go", "id"])
    
    candidate_urls = [
        f"https://{peta_host}/public_api/perairan/{target_code}.json",
        f"https://{peta_host}/public_api/perairan/{target_code}%20-%20Perairan%20Utara%20Manokwari.json",
        f"https://{peta_host}/public_api/overview/gelombang.json",
        f"https://{api_host}/publik/prakiraan-cuaca?adm4=92.02.01.1001"
    ]

    for url in candidate_urls:
        try:
            print(f"Menguji endpoint: {url}")
            resp = requests.get(url, headers=headers, timeout=20)
            print(f"Status HTTP: {resp.status_code}")
            if resp.status_code == 200 and resp.text.strip().startswith("{"):
                data = resp.json()
                print("Respons JSON ditemukan:", json.dumps(data)[:600])
                
                # Cek struktur public_api/perairan BMKG
                if "data" in data and isinstance(data["data"], list):
                    wit_tz = timezone(timedelta(hours=9))
                    waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")
                    
                    lines = [
                        f"*🌊 PRAKIRAAN GELOMBANG MARITIM BMKG*",
                        f"*Wilayah:* {target_name} ({target_code})",
                        f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
                        f"*Update:* {waktu_update}",
                        "----------------------------------------"
                    ]
                    
                    for idx, item in enumerate(data["data"][:7], start=1):
                        tgl = item.get("valid_from") or item.get("time_desc") or f"Hari ke-{idx}"
                        gel = item.get("wave_desc") or item.get("wave_cat") or ""
                        angin = f"{item.get('wind_speed_min', '')}-{item.get('wind_speed_max', '')} kt ({item.get('wind_from', '')})"
                        if gel:
                            ind = get_container_ship_indicator(gel)
                            lines.append(f"📅 *{tgl}*")
                            lines.append(f"   • Gelombang: *{gel}*")
                            lines.append(f"   • Angin: {angin}")
                            lines.append(f"   • Indikator: {ind}\n")
                            
                    if len(lines) > 6:
                        lines.append(f"_Sumber: {peta_host}_")
                        return "\n".join(lines)
        except Exception as e:
            print(f"Error akses {url}: {e}")

    return None

def send_whatsapp_fonnte(message: str):
    token = os.environ.get("FONNTE_TOKEN")
    target = os.environ.get("WA_TARGET")
    
    if not token or not target:
        raise ValueError("FONNTE_TOKEN atau WA_TARGET belum diatur di GitHub Secrets.")

    fonnte_host = ".".join(["api", "fonnte", "com"])
    fonnte_endpoint = f"https://{fonnte_host}/send"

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
    report = fetch_open_bmkg_maritim()
    if report:
        print("\n--- PREVIEW PESAN ---\n" + report)
        send_whatsapp_fonnte(report)
    else:
        send_whatsapp_fonnte("⚠️ Endpoint publik BMKG belum merespons data 7 hari dari IP luar negeri. Disarankan menjalankan skrip dari PC/Server lokal Indonesia.")

if __name__ == "__main__":
    main()
