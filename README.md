![Hydra: lacak jaringan situs judol](docs/banner.png)

# Hydra

**Project untuk Hackathon 303: Berantas Web Ilegal di Indonesia, yang diselenggarakan oleh IMPHNEN.**

Hydra membantu melacak jaringan situs judi online (judol). Masukkan satu domain, lalu Hydra mencari situs lain yang memakai rekening, keyword, dan antarmuka yang sama, dan menyusun temuannya menjadi dossier.

**[Coba Hydra](https://hydra-production-bcc6b133.up.railway.app/)**

## Tentang Hackathon 303

[Hackathon 303](https://imphnen.dev/hackaton-anti-judol) adalah kompetisi online dari IMPHNEN untuk menemukan, memverifikasi, dan mendokumentasikan web ilegal di Indonesia. Yang dinilai adalah kualitas bukti, bukan jumlah URL.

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
- Versi online dibatasi 5 pemeriksaan per hari untuk semua pengunjung dan belum menyertakan screenshot langsung.

## Source code

Repositori ini hanya berisi penjelasan project. Source code tidak dipublikasikan.
