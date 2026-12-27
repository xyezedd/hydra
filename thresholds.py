import os

PUBLIC_MODE = os.environ.get('HYDRA_PUBLIC') == '1'

# Angka awal = tebakan (plan.md §6). Setel ulang dari 20-30 situs berlabel.
KUAT, SEDANG = 7, 3          # skor_tautan
RELEVAN_MIN = 4.0            # skor_relevan minimal untuk lolos gerbang
PHASH_MAX = 7                # jarak pHash screenshot = tampilan sama
SIMHASH_MAX = 6              # jarak SimHash 64-bit teks/struktur = template sama

# kind fitur: (bobot, kelas sinyal). Kelas "infra" = lemah, tidak boleh berdiri sendiri.
WEIGHTS = {
    'bank': (7, 'payment'), 'ewallet': (7, 'payment'), 'qris': (7, 'payment'), 'payname': (4, 'payname'),
    'wa': (7, 'contact'), 'tg': (7, 'contact'),
    'tracker': (7, 'tracker'),
    'asset': (7, 'asset'),
    'favicon': (4, 'favicon'),
    'apk': (4, 'apk'),
    'assethost': (4, 'assethost'),
    'name': (3, 'pola'), 'dork': (3, 'pola'),
    'link': (4, 'link'),          # seed menautkan host ini (link alternatif / mirror)
    'redirect': (7, 'redirect'),  # host ini meneruskan ke anggota klaster
    'certsan': (4, 'cert'),       # satu sertifikat TLS memuat kedua domain
    'phrase': (3, 'text'),
    'simdom': (3, 'template'), 'simtext': (3, 'template'), 'phash': (3, 'visual'),
    'generator': (3, 'template'), 'theme': (4, 'template'),
    'ip': (1, 'infra'), 'ns': (1, 'infra'), 'asn': (0.5, 'infra'),
}
WEAK_CLASSES = {'infra', 'assethost'}  # host aset/favikon sering menunjuk CDN yang sama

# Batas kerja per run (sopan ke sumber publik, aman untuk RAM 6 GB)
TIMEOUT = 10
MAX_BYTES = 1_000_000
MAX_REDIRECTS = 3
MAX_DEPTH = 2
MAX_FETCH = 12 if PUBLIC_MODE else 60
MAX_URLSCAN = 12 if PUBLIC_MODE else 40
PATTERN_MAX = 24 if PUBLIC_MODE else 140
EXA_MAX = 2                  # panggilan API Exa per run (findSimilar + satu search merek/nama pemilik)
EXA_MONTH = 200              # panggilan API Exa per bulan, semua run
DORK_MAX = 4 if PUBLIC_MODE else 12
ASSET_MAX = 12               # aset (js/css/img) yang di-hash per halaman
HASH_COMMON = 300            # hash aset dengan > N scan di urlscan = library umum, abaikan
SITE_PAGES = 5               # halaman internal seed (deposit, link alternatif, dll)
WORKERS = 2 if PUBLIC_MODE else 6
