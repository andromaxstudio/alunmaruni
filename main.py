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

async def scrape_bmkg_p_aj_01():
    target_code = "P.AJ.01"
    target_name = "Perairan Utara Manokwari"
    captured_api_data = []

    bmkg_host = ".".join(["www", "bmkg", "go", "id"])
    url = f"https://{bmkg_host}/cuaca/maritim"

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

        # Tangkap semua respons API dari bmkg.go.id (selain wilmetos & time)
        async def handle_response(response):
            try:
                if bmkg_host in response.url and "/api/" in response.url:
                    if not any(skip in response.url for skip in ["wilmetos", "api/time"]):
                        body = await response.json()
                        captured_api_data.append({"url": response.url, "data": body})
            except Exception:
                pass

        page.on("response", handle_response)

        print(f"Membuka halaman: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(6000)

        # Cari dan klik wilayah "Perairan Utara Manokwari" pada daftar di halaman
        try:
            wilayah_locator = page.get_by_text(target_name, exact=False).first
            if await wilayah_locator.count() > 0:
                print(f"Mengklik {target_name}...")
                await wilayah_locator.click()
                await page.wait_for_timeout(6000)
        except Exception as e:
            print("Info klik wilayah:", e)

        body_text = await page.inner_text("body")
        await browser.close()

        wit_tz = timezone(timedelta(hours=9))
        waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")

        # 1. Coba olah dari API JSON yang tertangkap setelah klik wilayah
        for item in captured_api_data:
            print("API BMKG tertangkap:", item["url"], json.dumps(item["data"])[:400])
            raw_str = json.dumps(item["data"])
            if target_code.lower() in raw_str.lower() or "manokwari" in raw_str.lower() or "gelombang" in raw_str.lower():
                data_obj = item["data"]
                records = data_obj if isinstance(data_obj, list) else data_obj.get("data", [])
                if isinstance(records, list) and len(records) > 0:
                    lines = [
                        f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
                        f"*Wilayah:* {target_name} ({target_code})",
                        f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
                        f"*Update:* {waktu_update}",
                        "----------------------------------------"
                    ]
                    for idx, rec in enumerate(records[:7], start=1):
                        if isinstance(rec, dict):
                            tgl = rec.get("tanggal") or rec.get("valid_from") or rec.get("hari") or f"Hari ke-{idx}"
                            gel = rec.get("gelombang") or rec.get("wave") or rec.get("tinggi_gelombang") or rec.get("wave_desc") or ""
                            if gel:
                                indikator = get_container_ship_indicator(gel)
                                lines.append(f"📅 *{tgl}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                    if len(lines) > 6:
                        lines.append("_Sumber: bmkg.go.id/cuaca/maritim_")
                        return "\n".join(lines)

        # 2. Fallback: ambil langsung dari teks halaman setelah Perairan Utara Manokwari diklik
        dom_lines = [line.strip() for line in body_text.splitlines() if line.strip()]
        for idx, line in enumerate(dom_lines):
            if target_name.lower() in line.lower() or target_code.lower() in line.lower():
                snippet = dom_lines[idx:idx+35]
                print("Cuplikan teks setelah klik:", snippet)
                
                # Cari pola rentang gelombang (misal: "0.5 - 1.25 m" atau "1.25 - 2.50")
                wave_entries = [s for s in snippet if re.search(r"\d+\.?\d*\s*-\s*\d+\.?\d*", s)]
                if wave_entries:
                    lines = [
                        f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
                        f"*Wilayah:* {target_name} ({target_code})",
                        f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
                        f"*Update:* {waktu_update}",
                        "----------------------------------------"
                    ]
                    for h_idx, gel in enumerate(wave_entries[:7], start=1):
                        indikator = get_container_ship_indicator(gel)
                        lines.append(f"📅 *Hari ke-{h_idx}*\n   • Gelombang: *{gel}*\n   • Status: {indikator}\n")
                    lines.append("_Sumber: bmkg.go.id/cuaca/maritim_")
                    return "\n".join(lines)

        print("Semua API yang tertangkap:", [x["url"] for x in captured_api_data])
        return None

def send_whatsapp_fonnte(message: str):
    token = os.environ.get("FONNTE_TOKEN")
    target = os.environ.get("WA_TARGET")
    
    if not token or not target:
        raise ValueError("FONNTE_TOKEN atau WA_TARGET belum diatur di GitHub Secrets.")

    # Merakit URL Fonnte secara terpisah agar aman dari ekstensi browser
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

async def main():
    report = await scrape_bmkg_p_aj_01()
    if report:
        print("Data berhasil diambil, mengirim ke WhatsApp...")
        send_whatsapp_fonnte(report)
    else:
        print("Data belum berhasil diekstrak, mengirim notifikasi tes ke WA...")
        send_whatsapp_fonnte("⚠️ Koneksi Fonnte Berhasil! Cek log GitHub Actions untuk detail struktur API gelombang P.AJ.01.")

if __name__ == "__main__":
    asyncio.run(main())
