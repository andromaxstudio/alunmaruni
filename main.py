import asyncio
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

try:
    from playwright_stealth import Stealth
    async def apply_stealth(page):
        await Stealth().apply_stealth_async(page)
except ImportError:
    try:
        from playwright_stealth import stealth_async
        async def apply_stealth(page):
            await stealth_async(page)
    except ImportError:
        async def apply_stealth(page):
            pass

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

async def scrape_bmkg_mingguan_p_aj_01():
    target_code = "P.AJ.01"
    target_name = "Perairan Utara Manokwari"

    maritim_host = ".".join(["maritim", "bmkg", "go", "id"])
    url = f"https://{maritim_host}/cuaca/mingguan"

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
                "--window-size=1366,768"
            ]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768},
            locale="id-ID",
            timezone_id="Asia/Jayapura"
        )
        page = await context.new_page()
        await apply_stealth(page)

        print(f"Membuka halaman mingguan: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)

        # Tunggu hingga verifikasi Cloudflare selesai (maksimal 25 detik)
        for attempt in range(5):
            await page.wait_for_timeout(5000)
            title = await page.title()
            body_preview = await page.inner_text("body")
            print(f"Cek ke-{attempt+1} | Judul: {title}")
            if "verifikasi keamanan" not in body_preview.lower() and "just a moment" not in title.lower():
                break

        # Cari P.AJ.01 atau Manokwari di kotak pencarian jika ada
        try:
            search_box = page.locator("input[type='text'], input[type='search']").first
            if await search_box.count() > 0 and await search_box.is_visible():
                await search_box.fill("Manokwari")
                await page.wait_for_timeout(2000)
        except Exception:
            pass

        # Ekstrak seluruh kolom tabel 7 hari untuk P.AJ.01
        table_data = await page.evaluate("""(targetCode) => {
            const tables = Array.from(document.querySelectorAll('table'));
            for (const tbl of tables) {
                const headers = Array.from(tbl.querySelectorAll('thead th, tr:first-child th'))
                    .map(th => th.innerText.trim());
                const rows = Array.from(tbl.querySelectorAll('tbody tr, tr'));
                for (const tr of rows) {
                    if ((tr.innerText || '').toLowerCase().includes(targetCode.toLowerCase()) || 
                        (tr.innerText || '').toLowerCase().includes('utara manokwari')) {
                        const cells = Array.from(tr.querySelectorAll('td, th')).map(td => td.innerText.trim());
                        return { headers, cells };
                    }
                }
            }
            return { headers: [], cells: [], bodyText: document.body.innerText.slice(0, 800) };
        }""", target_code)

        await browser.close()

        headers = table_data.get("headers", [])
        cells = table_data.get("cells", [])
        print("Headers:", headers)
        print("Cells:", cells)

        if not cells:
            print("Diagnosa isi halaman:", table_data.get("bodyText", ""))
            return None

        wit_tz = timezone(timedelta(hours=9))
        waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")

        wave_values = [c.replace("\n", " ") for c in cells if re.search(r"\d+[.,]?\d*", c) and target_code.lower() not in c.lower()]
        date_headers = [h for h in headers if re.search(r"\d", h)]

        lines = [
            f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
            f"*Wilayah:* {target_name} ({target_code})",
            f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
            f"*Update:* {waktu_update}",
            "----------------------------------------"
        ]

        for i in range(min(7, len(wave_values))):
            if i < len(date_headers):
                tgl_str = date_headers[i]
            else:
                tgl_str = (datetime.now(wit_tz) + timedelta(days=i)).strftime("%d %B %Y")
            
            rng = wave_values[i]
            ind = get_container_ship_indicator(rng)
            lines.append(f"📅 *{tgl_str}*")
            lines.append(f"   • Tinggi Gelombang: *{rng} m*")
            lines.append(f"   • Indikator: {ind}\n")

        lines.append(f"_Sumber: {maritim_host}/cuaca/mingguan_")
        return "\n".join(lines)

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
    report = await scrape_bmkg_mingguan_p_aj_01()
    if report:
        print("\n--- PREVIEW PESAN 7 HARI ---\n" + report)
        send_whatsapp_fonnte(report)
    else:
        send_whatsapp_fonnte("⚠️ Cloudflare di maritim.bmkg.go.id masih memblokir akses IP GitHub Actions.")

if __name__ == "__main__":
    asyncio.run(main())
