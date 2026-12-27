![Hydra: lacak jaringan situs judol](docs/banner.png)

# Hydra

**Project untuk Hackathon 303: Berantas Web Ilegal di Indonesia, yang diselenggarakan oleh IMPHNEN.**

Hydra membantu melacak jaringan situs judi online (judol). Masukkan satu domain, lalu Hydra mencari situs lain yang memakai rekening, keyword, dan antarmuka yang sama, dan menyusun temuannya menjadi dossier. Hydra dijalankan secara lokal dengan Python dan Chrome.

## Tentang Hackathon 303

[Hackathon 303](https://imphnen.dev/hackaton-anti-judol) adalah kompetisi online dari IMPHNEN untuk menemukan, memverifikasi, dan mendokumentasikan web ilegal di Indonesia. Yang dinilai adalah kualitas bukti, bukan jumlah URL.

## Cara pakai di Windows

Siapkan Git, Python 3.11 atau lebih baru, dan Google Chrome atau Microsoft Edge.

```powershell
git clone https://github.com/jayyidj1/hydra.git
cd hydra
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8303
```

1. Buka [Hydra lokal](http://127.0.0.1:8303/).
2. Masukkan satu domain publik yang ingin diperiksa, lalu klik **Periksa**.
3. Buka hasilnya dari **Riwayat pemeriksaan** untuk meninjau temuan dan mengunduh berkas. Salinan hasil ada di `data/runs/`.

Jika Chrome atau Edge terpasang di lokasi khusus, isi `CHROME_PATH` dengan path executable browser sebelum menyalakan server. Tekan `Ctrl+C` untuk menghentikan server.

### Exa opsional

Hydra bisa berjalan tanpa API key. Untuk menambahkan pencarian Exa, buat file `.env` di folder Hydra dan isi dengan kunci Exa milikmu sendiri.

```dotenv
EXA_API_KEY=kunci_exa_milikmu
```

File `.env` diabaikan oleh Git. Untuk menjalankan tes offline, gunakan `.\.venv\Scripts\python.exe test_hydra.py --offline`.

## Cara kerja

1. **Recon:** membaca situs target, DNS, dan data registrasi domain.
2. **Enum:** mencari domain kandidat lewat tautan, urlscan.io, sertifikat TLS, pencarian web, dan pola nama.
3. **Fingerprint:** mencatat ciri situs, seperti rekening, ID pelacak, favicon, dan berkas aset.
4. **Fetch:** membuka halaman publik milik situs kandidat.
5. **Cluster:** membandingkan ciri yang sama dan memberi tingkat keterkaitan: Kuat, Sedang, atau Tidak yakin.
6. **Report:** menyusun hasilnya menjadi berkas yang bisa diunduh.

## Hasil

- **Dossier PDF** berisi temuan dan bukti
- **claims.json** sesuai format Hackathon 303
- **Daftar domain** dengan keterkaitan kuat

## Teknologi

Python, FastAPI, Jinja2, SQLite, httpx, selectolax, scikit-learn, dan Chromium headless.

## Batasan

- Hydra hanya membaca halaman publik.
- Keterkaitan antarsitus adalah kandidat untuk diperiksa manual, bukan bukti otomatis bahwa pemiliknya sama.
- Hydra dijalankan di komputer sendiri; setiap pemeriksaan membuka halaman situs kandidat, jadi butuh koneksi internet dan Chrome/Edge.
