import asyncio
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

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

async def scrape_bmkg_mingguan_7_hari():
    target_code = "P.AJ.01"
    target_name = "Perairan Utara Manokwari"

    # Merakit URL secara aman agar tidak terpotong ekstensi browser
    maritim_host = ".".join(["maritim", "bmkg", "go", "id"])
    url = f"https://{maritim_host}/cuaca/mingguan"

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
            locale="id-ID",
            timezone_id="Asia/Jayapura"
        )
        page = await context.new_page()

        print(f"Membuka halaman mingguan: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(8000)

        # Coba ketik "Manokwari" atau "P.AJ.01" jika ada kolom input pencarian di halaman
        try:
            search_input = page.locator("input[type='text'], input[type='search']").first
            if await search_input.count() > 0 and await search_input.is_visible():
                print("Mengisi kolom pencarian dengan Manokwari...")
                await search_input.fill("Manokwari")
                await page.wait_for_timeout(3000)
        except Exception as e:
            print("Info pencarian:", e)

        # Ekstrak data melalui JavaScript langsung di dalam DOM halaman (mendukung <table> maupun grid/flex)
        extracted = await page.evaluate("""(targetCode) => {
            const results = { headers: [], rowCells: [], rawSnippet: "" };
            
            // 1. Cek jika menggunakan elemen HTML <table>
            const tables = Array.from(document.querySelectorAll('table'));
            for (const tbl of tables) {
                const ths = Array.from(tbl.querySelectorAll('thead th, tr:first-child th, tr:first-child td'))
                    .map(el => el.innerText.trim()).filter(Boolean);
                
                const trs = Array.from(tbl.querySelectorAll('tbody tr, tr'));
                for (const tr of trs) {
                    const text = tr.innerText || "";
                    if (text.toLowerCase().includes(targetCode.toLowerCase()) || text.toLowerCase().includes("utara manokwari")) {
                        const cells = Array.from(tr.querySelectorAll('td, th')).map(td => td.innerText.trim());
                        results.headers = ths;
                        results.rowCells = cells;
                        return results;
                    }
                }
            }

            // 2. Cek jika menggunakan elemen non-tabel (div/grid/list)
            const bodyText = document.body.innerText || "";
            const lines = bodyText.split('\\n').map(l => l.trim()).filter(Boolean);
            const idx = lines.findIndex(l => l.toLowerCase().includes(targetCode.toLowerCase()) || l.toLowerCase().includes("utara manokwari"));
            if (idx !== -1) {
                results.rawSnippet = lines.slice(Math.max(0, idx - 10), idx + 25).join(' | ');
            } else {
                results.rawSnippet = lines.slice(0, 40).join(' | ');
            }
            return results;
        }""", target_code)

        await browser.close()

        wit_tz = timezone(timedelta(hours=9))
        waktu_update = datetime.now(wit_tz).strftime("%d %b %Y, %H:%M WIT")

        headers = extracted.get("headers", [])
        row_cells = extracted.get("rowCells", [])
        raw_snippet = extracted.get("rawSnippet", "")

        print("Headers terbaca:", headers)
        print("Row cells terbaca:", row_cells)

        daily_items = []

        # Jika data ditemukan dalam bentuk baris tabel
        if row_cells:
            # Pisahkan kolom teks wilayah dengan kolom nilai gelombang (mengandung angka)
            wave_cells = []
            wave_headers = []
            
            for idx, cell in enumerate(row_cells):
                if re.search(r"\d+[.,]?\d*", cell) and target_code.lower() not in cell.lower():
                    wave_cells.append(cell.replace("\n", " "))
                    if idx < len(headers):
                        wave_headers.append(headers[idx])
                    else:
                        wave_headers.append(f"Hari ke-{len(wave_cells)}")

            # Jika jumlah header tanggal cocok dari belakang
            date_headers = [h for h in headers if re.search(r"\d", h) or any(b in h.lower() for b in ["sen", "sel", "rab", "kam", "jum", "sab", "min", "hari", "day", "jan", "feb", "mar", "apr", "mei", "jun", "jul", "agu", "sep", "okt", "nov", "des"])]
            
            for i in range(min(7, len(wave_cells))):
                if len(date_headers) >= len(wave_cells):
                    tgl_label = date_headers[i]
                elif i < len(wave_headers):
                    tgl_label = wave_headers[i]
                else:
                    tgl_obj = datetime.now(wit_tz) + timedelta(days=i)
                    tgl_label = tgl_obj.strftime("%d %b %Y")
                
                rng = wave_cells[i]
                ind = get_container_ship_indicator(rng)
                daily_items.append((tgl_label, rng, ind))

        # Fallback jika berbentuk teks non-tabel
        if not daily_items and raw_snippet:
            print("Cuplikan DOM non-tabel:", raw_snippet)
            parts = [p.strip() for p in raw_snippet.split("|")]
            start_i = next((i for i, p in enumerate(parts) if target_code.lower() in p.lower() or "utara manokwari" in p.lower()), -1)
            if start_i != -1:
                after_parts = parts[start_i + 1:start_i + 15]
                waves = [p for p in after_parts if re.search(r"\d+[.,]?\d*\s*-\s*\d+[.,]?\d*", p)]
                for i, rng in enumerate(waves[:7]):
                    tgl_obj = datetime.now(wit_tz) + timedelta(days=i)
                    tgl_label = tgl_obj.strftime("%d %b %Y")
                    ind = get_container_ship_indicator(rng)
                    daily_items.append((tgl_label, rng, ind))

        if not daily_items:
            print("DIAGNOSA HALAMAN MINGGUAN:", raw_snippet[:700])
            return None

        lines = [
            f"*🌊 PRAKIRAAN GELOMBANG 7 HARI BMKG*",
            f"*Wilayah:* {target_name} ({target_code})",
            f"*Area Pantau:* Pelabuhan Manokwari / Maruni",
            f"*Update:* {waktu_update}",
            "----------------------------------------"
        ]

        for tgl, rng, ind in daily_items:
            lines.append(f"📅 *{tgl}*")
            lines.append(f"   • Range Gelombang: *{rng}*")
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
    report = await scrape_bmkg_mingguan_7_hari()
    if report:
        print("\n--- PREVIEW PESAN 7 HARI ---\n" + report)
        send_whatsapp_fonnte(report)
    else:
        print("Data 7 hari belum berhasil diekstrak, cek log diagnosa.")
        send_whatsapp_fonnte("⚠️ Halaman mingguan BMKG terbuka, namun struktur tabel P.AJ.01 membutuhkan penyesuaian selector. Cek log GitHub Actions.")

if __name__ == "__main__":
    asyncio.run(main())
