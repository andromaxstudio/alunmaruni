import asyncio
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

def get_container_ship_indicator(wave_str: str) -> str:
    """Menentukan indikator keselamatan gelombang khusus operasional kapal kontainer."""
    numbers = [float(n) for n in re.findall(r"\d+\.?\d*", wave_str)]
    if not numbers:
        return "⚪ Data Tidak Tersedia"
    
    max_wave = max(numbers)
    
    if max_wave <= 0.5:
        return "🟢 AMAN (Tenang)"
    elif max_wave <= 1.25:
        return "🟡 KONDUSIF (Rendah)"
    elif max_wave <= 2.5:
        return "🟠 WASPADA (Sedang)"
    elif max_wave <= 4.0:
        return "🔴 BAHAYA (Tinggi)"
    else:
        return "🟣 EKSTREM (Sangat Tinggi)"

async def scrape_bmkg_p_aj_01():
    url = "https://bmkg.go.id"
    target_code = "P.AJ.01"
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        
        print("Membuka halaman BMKG Maritim...")
        # Gunakan domcontentloaded agar tidak menunggu koneksi background yang terus berjalan
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        
        # Menunggu tabel data muncul di halaman
        await page.wait_for_selector("table", timeout=60000)
        await page.wait_for_timeout(3000)  # Beri jeda 3 detik agar isi sel tabel terisi penuh
        
        headers = await page.locator("table thead th").all_inner_texts()
        headers = [h.strip() for h in headers if h.strip()]
        
        rows = await page.locator("table tbody tr").all()
        target_row = None
        
        for row in rows:
            cells = await row.locator("td").all_inner_texts()
            cells = [c.strip() for c in cells]
            if any(target_code.lower() in cell.lower() for cell in cells):
                target_row = cells
                break
                
        await browser.close()
        
        if not target_row:
            print(f"Kode {target_code} tidak ditemukan.")
            return None

        kode_wilayah = target_row[0]
        nama_wilayah = target_row[1] if len(target_row) > 1 else "Perairan Utara Manokwari"
        start_idx = 2 if len(target_row) > 7 else 1

        wit_tz = timezone(timedelta(hours=9))
        waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")

        lines = [
            f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
            f"*Wilayah:* {nama_wilayah} ({kode_wilayah})",
            f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
            f"*Update:* {waktu_update}",
            "----------------------------------------"
        ]

        for i in range(start_idx, len(target_row)):
            hari_label = headers[i] if i < len(headers) else f"Hari ke-{i - start_idx + 1}"
            range_gelombang = target_row[i]
            indikator = get_container_ship_indicator(range_gelombang)
            
            lines.append(f"📅 *{hari_label}*")
            lines.append(f"   • Gelombang: *{range_gelombang}*")
            lines.append(f"   • Status: {indikator}\n")

        lines.append("_Sumber: maritim.bmkg.go.id_")
        return "\n".join(lines)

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
        send_whatsapp_fonnte("⚠️ Gagal mengambil data gelombang P.AJ.01 dari BMKG Maritim hari ini.")

if __name__ == "__main__":
    asyncio.run(main())
