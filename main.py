import asyncio
import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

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

def parse_from_json_payloads(payloads: list, target_code: str):
    """Mencari objek data P.AJ.01 dari paket API JSON yang ditangkap browser."""
    def search_obj(obj):
        if isinstance(obj, dict):
            # Cek apakah dictionary ini mewakili wilayah P.AJ.01
            vals_str = " ".join(str(v) for v in obj.values() if isinstance(v, (str, int, float)))
            if target_code.lower() in vals_str.lower():
                return obj
            for v in obj.values():
                found = search_obj(v)
                if found:
                    return found
        elif isinstance(obj, list):
            for item in obj:
                found = search_obj(item)
                if found:
                    return found
        return None

    for data in payloads:
        match = search_obj(data)
        if match:
            return match
    return None

async def scrape_bmkg_p_aj_01():
    url = "https://bmkg.go.id"
    target_code = "P.AJ.01"
    captured_json = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768},
            locale="id-ID",
            timezone_id="Asia/Jayapura"
        )
        page = await context.new_page()

        # Menyadap seluruh respons JSON dari API internal BMKG Maritim
        async def handle_response(response):
            try:
                content_type = response.headers.get("content-type", "")
                if "application/json" in content_type or "json" in response.url.lower():
                    body = await response.json()
                    captured_json.append(body)
            except Exception:
                pass

        page.on("response", handle_response)

        print("Membuka halaman BMKG Maritim...")
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(12000)  # Tunggu 12 detik agar XHR/Fetch API & komponen selesai dimuat

        title = await page.title()
        body_text = await page.inner_text("body")
        print(f"Judul Halaman: {title}")

        # 1. Coba ekstrak dari data API JSON yang tertangkap
        json_match = parse_from_json_payloads(captured_json, target_code)
        
        # 2. Coba ekstrak dari elemen DOM (baik <table> maupun teks baris) jika JSON tidak berbentuk standar
        dom_lines = [line.strip() for line in body_text.splitlines() if line.strip()]
        
        await browser.close()

        wit_tz = timezone(timedelta(hours=9))
        waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")

        # Proses jika ketemu di JSON API
        if json_match:
            print("Data P.AJ.01 ditemukan melalui API JSON:", json.dumps(json_match)[:500])
            nama_wilayah = json_match.get("wilayah") or json_match.get("nama") or "Perairan Utara Manokwari"
            lines = [
                f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
                f"*Wilayah:* {nama_wilayah} ({target_code})",
                f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
                f"*Update:* {waktu_update}",
                "----------------------------------------"
            ]
            
            # Cari key yang menyimpan daftar harian atau nilai gelombang
            hari_ke = 1
            for k, v in json_match.items():
                if any(word in k.lower() for word in ["hari", "day", "tgl", "tanggal", "gelombang", "wave", "h_"]):
                    if isinstance(v, list):
                        for item in v:
                            tgl = item.get("tanggal") or item.get("hari") or f"Hari ke-{hari_ke}"
                            gel = item.get("gelombang") or item.get("wave") or str(item)
                            indikator = get_container_ship_indicator(gel)
                            lines.append(f"📅 *{tgl}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                            hari_ke += 1
                    elif isinstance(v, str) and re.search(r"\d", v):
                        indikator = get_container_ship_indicator(v)
                        lines.append(f"📅 *{k}*\n   • Gelombang: *{v}*\n   • Status: {indikator}\n")

            if len(lines) > 6:
                lines.append("_Sumber: maritim.bmkg.go.id_")
                return "\n".join(lines)

        # Proses fallback: cari kemunculan P.AJ.01 langsung dari teks halaman yang dirender
        for idx, line in enumerate(dom_lines):
            if target_code.lower() in line.lower():
                snippet = dom_lines[idx:idx+15]
                print("Teks P.AJ.01 ditemukan di halaman:", snippet)
                
                lines = [
                    f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
                    f"*Wilayah:* Perairan Utara Manokwari ({target_code})",
                    f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
                    f"*Update:* {waktu_update}",
                    "----------------------------------------"
                ]
                
                wave_entries = [s for s in snippet if re.search(r"\d+\.?\d*\s*-\s*\d+\.?\d*", s)]
                if wave_entries:
                    for h_idx, gel in enumerate(wave_entries, start=1):
                        indikator = get_container_ship_indicator(gel)
                        lines.append(f"📅 *Hari ke-{h_idx}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                    lines.append("_Sumber: maritim.bmkg.go.id_")
                    return "\n".join(lines)

        # Cetak diagnosa ke log GitHub Actions jika masih kosong
        print("DIAGNOSA ISI HALAMAN (500 karakter pertama):", body_text[:500])
        print("JUMLAH PAYLOAD JSON TERTANGKAP:", len(captured_json))
        return None

def send_whatsapp_fonnte(message: str):
    token = os.environ.get("FONNTE_TOKEN")
    target = os.environ.get("WA_TARGET")
    
    if not token or not target:
        raise ValueError("FONNTE_TOKEN atau WA_TARGET belum diatur di GitHub Secrets.")

    response = requests.post(
        "https://fonnte.com",
        headers={"Authorization": token},
        data={
            "target": target,
            "message": message,
            "countryCode": "62"
        },
        timeout=30
    )
    print("Status Fonnte:", response.status_code, response.text)

async def main():
    report = await scrape_bmkg_p_aj_01()
    if report:
        print("Data berhasil diambil, mengirim ke WhatsApp...")
        send_whatsapp_fonnte(report)
    else:
        print("Data belum berhasil diekstrak, cek log diagnosa di atas.")

if __name__ == "__main__":
    asyncio.run(main())
