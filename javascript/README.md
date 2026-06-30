# Browser Fingerprinting JS Library

Pustaka JavaScript mandiri (standalone) untuk menghasilkan sidik jari perangkat (device fingerprint) yang stabil dan unik di sisi browser. Sidik jari ini kemudian dapat dikirim ke backend Anda untuk diverifikasi dengan daftar putih (whitelist).

Pustaka ini didesain menggunakan pola **UMD (Universal Module Definition)** sehingga mendukung:
- Tag `<script>` langsung di HTML (`window.BrowserFingerprint`)
- ES Modules (`import`)
- CommonJS (`require()`) untuk bundler modern seperti Webpack, Rollup, atau Vite.

---

## 1. Sumber Entropi yang Dikumpulkan
Pustaka ini mengumpulkan parameter lingkungan browser untuk menyusun keunikan perangkat tanpa memerlukan cookie atau penyimpanan lokal (local storage), meliputi:
- **User Agent & OS:** Platform, navigator detail.
- **Bahasa & Lokalisasi:** Kode bahasa, daftar bahasa pilihan, zona waktu (timezone) dan offset-nya.
- **Kemampuan Perangkat:** Jumlah core CPU (`hardwareConcurrency`), estimasi RAM (`deviceMemory`), dukungan sentuh (`maxTouchPoints`).
- **Dimensi Layar:** Resolusi layar aktif dan resolusi layar yang tersedia (`screenResolution` & `availableResolution`).
- **Penyimpanan Lokal:** Dukungan Cookies, LocalStorage, SessionStorage, dan IndexedDB.
- **Canvas Fingerprinting:** Merender teks dan gambar di elemen `<canvas>` tersembunyi untuk membaca keunikan mesin rendering grafis 2D dan antialiasing font OS.
- **WebGL Fingerprinting:** Mengambil informasi GPU/driver grafis (`UNMASKED_VENDOR_WEBGL` & `UNMASKED_RENDERER_WEBGL`).
- **Audio Context:** Deteksi rate sampel audio yang didukung sistem operasi dan kartu suara.

---

## 2. Cara Integrasi di Website (Frontend)

### Metode A: Menggunakan `<script>` tag biasa (Direct Browser HTML)

Salin file `fingerprint.js` ke folder aset web Anda, lalu panggil di file HTML Anda:

```html
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <title>Uji Coba Fingerprint</title>
    <!-- Import Library -->
    <script src="fingerprint.js"></script>
</head>
<body>
    <h1>Browser Fingerprint Test</h1>
    <p>Fingerprint Hash Anda:</p>
    <code id="fp-hash">Sedang menghitung...</code>

    <script>
        async function initFingerprint() {
            try {
                // Menghitung SHA-256 hash dari fingerprint secara asinkron
                const fpHash = await BrowserFingerprint.get();
                document.getElementById('fp-hash').innerText = fpHash;
                console.log("Fingerprint Hash:", fpHash);
                
                // Jika ingin melihat komponen detailnya:
                const components = BrowserFingerprint.getComponents();
                console.log("Entropy Components:", components);
            } catch (error) {
                console.error("Gagal mendapatkan fingerprint:", error);
            }
        }
        initFingerprint();
    </script>
</body>
</html>
```

### Metode B: Menggunakan ES6 Import (Vite / React / Next.js)

```javascript
import BrowserFingerprint from './fingerprint.js';

async function sendRequestToBackend() {
    const fingerprint = await BrowserFingerprint.get();
    
    const response = await fetch('http://localhost:5174/api/checkout', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            // Kirim fingerprint lewat header kustom ke Python server Anda
            'X-Client-Fingerprint': fingerprint
        },
        body: JSON.stringify({
            accessToken: "YOUR_ACCESS_TOKEN",
            payload: {}
        })
    });
    
    const data = await response.json();
    console.log(data);
}
```

---

## 3. Integrasi dengan Backend Python Server Anda

Backend Python projek ini ([server.py](file:///root/upi/server.py)) menggunakan middleware pencocokan fingerprint di file [chatgpt_checkout.py](file:///root/upi/chatgpt_checkout.py):

```python
def is_fingerprint_allowed(fingerprint: str) -> bool:
    allowed = get_allowed_fingerprints()
    if not allowed:
        return True # Jika ALLOWED_FINGERPRINTS kosong, perbolehkan semua request
    fp = (fingerprint or "").strip().lower()
    return bool(fp) and fp in allowed
```

### Cara mendaftarkan fingerprint browser Anda ke Server:
1. Buka halaman web Anda yang sudah terpasang `fingerprint.js`.
2. Salin hash SHA-256 yang dihasilkan (panjang 64 karakter hex, contoh: `a1b2c3d4e5...`).
3. Set variabel lingkungan sebelum menjalankan server Python:
   ```bash
   export ALLOWED_FINGERPRINTS="hash_fingerprint_anda_di_sini"
   python3 server.py
   ```
4. Jika server menerima request dari website tanpa header `X-Client-Fingerprint` yang cocok, server akan merespon dengan status `403 Forbidden` ("device fingerprint not whitelisted").
