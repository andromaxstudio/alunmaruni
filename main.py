import asyncio
import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

def get_container_ship_indicator(max_wave: float) -> str:
    """Menentukan indikator keselamatan gelombang khusus operasional kapal kontainer."""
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

def parse_wave_values(text_list: list) -> list:
    """Mengekstrak seluruh nilai angka gelombang (format koma/titik) dari daftar teks."""
    waves = []
    for item in text_list:
        matches = re.findall(r"(\d+[.,]\d+|\d+)\s*m\b", item.lower())
        for m in matches:
            val = float(m.replace(",", "."))
            if 0.05 <= val <= 15.0:
                waves.append(val)
    return waves

async def scrape_bmkg_p_aj_01():
    target_code = "P.AJ.01"
    target_name = "Perairan Utara Manokwari"

    # Menggunakan portal resmi BMKG yang bebas blokir Cloudflare
    bmkg_host = ".".join(["www", "bmkg", "go", "id"])
    url = f"https://{bmkg_host}/cuaca/maritim/{target_code}"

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

        print(f"Membuka halaman resmi BMKG: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(6000)

        body_text = await page.inner_text("body")
        lines = [line.strip() for line in body_text.splitlines() if line.strip()]

        # 1. Ekstrak Kondisi Saat Ini
        current_wave = "-"
        current_wind = "-"
        current_current = "-"
        pemutakhiran = "-"

        for i, line in enumerate(lines):
            if "Pemutakhiran:" in line and pemutakhiran == "-":
                pemutakhiran = line.replace("Pemutakhiran:", "").strip()
            elif line == "Gelombang:" and i + 1 < len(lines):
                current_wave = lines[i + 1]
            elif line == "Kecepatan Angin:" and i + 1 < len(lines):
                arah = lines[i + 3] if (i + 3 < len(lines) and "Arah Angin" in lines[i + 2]) else ""
                current_wind = f"{lines[i + 1]} ({arah})".strip(" ()")
            elif line == "Kecepatan Arus:" and i + 1 < len(lines):
                arah_arus = lines[i + 3] if (i + 3 < len(lines) and "Arah Arus" in lines[i + 2]) else ""
                current_current = f"{lines[i + 1]} ({arah_arus})".strip(" ()")

        # 2. Cari seluruh tab tanggal yang tersedia di halaman
        date_tabs = []
        for line in lines:
            if "\t" in line and re.search(r"\d{1,2}\s+[A-Za-z]{3}\s+\d{4}", line):
                date_tabs = [d.strip() for d in line.split("\t") if d.strip()]
                break
        if not date_tabs:
            date_tabs = [l for l in lines if re.fullmatch(r"\d{1,2}\s+[A-Za-z]{3}\s+\d{4}", l)]

        print("Tab tanggal ditemukan:", date_tabs)

        daily_forecasts = []
        for tgl in date_tabs:
            try:
                tab_el = page.get_by_text(tgl, exact=True).first
                if await tab_el.count() > 0:
                    await tab_el.click()
                    await page.wait_for_timeout(1500)
                    
                    updated_body = await page.inner_text("body")
                    updated_lines = [l.strip() for l in updated_body.splitlines() if l.strip()]
                    
                    start_pos = 0
                    for idx, l in enumerate(updated_lines):
                        if tgl in l and idx > 15:
                            start_pos = idx
                            break
                    
                    table_slice = updated_lines[start_pos:start_pos + 120]
                    wave_nums = parse_wave_values(table_slice)
                    
                    if wave_nums:
                        min_w = min(wave_nums)
                        max_w = max(wave_nums)
                        range_str = f"{min_w:.1f} - {max_w:.1f} m".replace(".", ",") if min_w != max_w else f"{max_w:.1f} m".replace(".", ",")
                        indikator = get_container_ship_indicator(max_w)
                        daily_forecasts.append((tgl, range_str, indikator))
            except Exception as e:
                print(f"Gagal membaca tab {tgl}: {e}")

        await browser.close()

        report_lines = [
            f"*🌊 PRAKIRAAN GELOMBANG MARITIM BMKG*",
            f"*Wilayah:* {target_name} ({target_code})",
            f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
            f"*Update BMKG:* {pemutakhiran}",
            "----------------------------------------",
            f"*📌 KONDISI SAAT INI*",
            f"• Tinggi Gelombang: *{current_wave}*",
            f"• Angin: {current_wind}",
            f"• Arus Laut: {current_current}",
            "----------------------------------------",
            f"*📅 PRAKIRAAN GELOMBANG PER HARI*"
        ]

        if daily_forecasts:
            for tgl, rng, ind in daily_forecasts:
                report_lines.append(f"🗓️ *{tgl}*")
                report_lines.append(f"   • Range Gelombang: *{rng}*")
                report_lines.append(f"   • Indikator: {ind}\n")
        else:
            nums = parse_wave_values([current_wave])
            max_w = max(nums) if nums else 0.0
            ind = get_container_ship_indicator(max_w) if nums else "⚪ Data Tidak Tersedia"
            report_lines.append(f"🗓️ *Hari Ini*")
            report_lines.append(f"   • Gelombang: *{current_wave}*")
            report_lines.append(f"   • Indikator: {ind}\n")

        report_lines.append(f"_Sumber: {bmkg_host}/cuaca/maritim/{target_code}_")
        return "\n".join(report_lines)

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

async def main():
    report = await scrape_bmkg_p_aj_01()
    print("\n--- PREVIEW PESAN WA ---\n" + report)
    send_whatsapp_fonnte(report)

if __name__ == "__main__":
    asyncio.run(main())
