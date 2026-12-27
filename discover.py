"""Cari domain kandidat dari ciri seed. Setiap kandidat membawa bukti asal (via) untuk tabel alasan."""
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path

import httpx

import db
import thresholds as T
from fetch import FetchError, api, doh, fetch
from norm import icann_reg, normalize, reg_of
from rules import words

PIVOT_PAGES = re.compile(r'alternatif|mirror|link|daftar|deposit|depo|bank|rekening|pembayaran|payment|promo|apk|download|aplikasi|kontak|contact|cara', re.I)
LIB_HOSTS = ('cdnjs.cloudflare.com', 'cdn.jsdelivr.net', 'fonts.googleapis.com', 'fonts.gstatic.com', 'cdn.ampproject.org',
             'unpkg.com', 'code.jquery.com', 'ajax.googleapis.com', 'maxcdn.bootstrapcdn.com', 'stackpath.bootstrapcdn.com',
             'use.fontawesome.com', 'kit.fontawesome.com', 'www.googletagmanager.com', 'www.google-analytics.com')
PATTERN_SUFFIX = ('', 'login', 'link', 'vip', 'slot', 'rtp', 'alternatif', 'resmi', 'daftar',
                  'gacor', 'jackpot', 'maxwin', 'hoki', 'win', 'game', 'play', '1', '2', '3', '77', '88', '777', '99')
PATTERN_TLD = ('com', 'net', 'org', 'xyz', 'site', 'online', 'store', 'info', 'vip', 'top', 'live', 'pro',
               'click', 'cc', 'me', 'ink', 'id', 'co', 'bet', 'casino', 'poker', 'lol', 'icu')
STRONG = ('bank', 'ewallet', 'qris', 'payname', 'wa', 'tg', 'tracker', 'asset', 'favicon', 'apk', 'phrase')
DORK_SKIP = ('mojeek.com', 'duckduckgo.com', 'google.com', 'bing.com', 'yahoo.com', 'wikipedia.org', 'facebook.com', 'instagram.com',
             'youtube.com', 'tiktok.com', 'twitter.com', 'x.com', 'linkedin.com', 'pinterest.com', 'archive.org',
             'microsoft.com', 'apple.com', 'amazon.com')


def ignored(host):
    r = reg_of(host)
    return host in LIB_HOSTS or any(r == d or host.endswith('.' + d) for d in words()['abaikan'])


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _norm_text(b):
    # ponytail: normalisasi best-effort (komentar + spasi + tanda baca); upgrade ke hash AST bila minifier beda masih meleset
    s = b.decode('utf-8', 'replace')
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    s = re.sub(r'(?m)^\s*//.*$', '', s)
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'\s*([{}();:,])\s*', r'\1', s)
    return s.strip().encode('utf-8')


def hash_assets(ext, limit):
    """[(kind, sha256, url)] favicon + aset non-library + APK. Hash dihitung sendiri: tidak butuh urlscan Pro (dom.hash)."""
    out, seen = [], set()
    for kind, u in ([('favicon', ext['favicon_url'])] + [('asset', a) for a in ext['assets']]
                    + [('apk', u) for u in ext.get('apk_urls', [])]):
        host = (re.match(r'https?://([^/:?#]+)', u) or [None, ''])[1].lower()
        if u in seen or not host or host in LIB_HOSTS or (kind == 'asset' and ignored(host)):
            continue
        seen.add(u)
        if len(out) >= limit:
            break
        try:
            b = fetch(u, raw=True, max_bytes=3_000_000)
        except (FetchError, ValueError):
            continue
        if len(b) >= 200:
            out.append((kind, sha(b), u))
            if kind == 'asset' and u.split('?')[0].lower().endswith(('.js', '.css', '.mjs')):
                nb = _norm_text(b)
                if nb != b and len(nb) >= 200:
                    out.append((kind, sha(nb), u))
    return out


class Urlscan:
    """Search API urlscan tanpa key (cukup untuk title/domain/hash). Jeda 1,2 dtk dan kuota per run."""

    def __init__(self, budget=T.MAX_URLSCAN):
        self.budget, self.last, self.key = budget, 0.0, os.environ.get('URLSCAN_API_KEY')

    def search(self, q, size=100):
        if self.budget <= 0:
            return None
        self.budget -= 1
        time.sleep(max(0, 1.2 - (time.time() - self.last)))
        self.last = time.time()
        for _ in range(3):
            try:
                r = api.get('https://urlscan.io/api/v1/search/', params={'q': q, 'size': size},
                            headers={'API-Key': self.key} if self.key else {})
            except httpx.HTTPError:
                return None
            if r.status_code == 429:
                time.sleep(min(int(r.headers.get('retry-after') or 10), 30))
                continue
            return r.json() if r.status_code == 200 else None
        return None


def rdap(reg):
    """WHOIS modern (RDAP): registrar, tanggal, NS, kontak abuse."""
    try:
        j = api.get(f'https://rdap.org/domain/{icann_reg(reg)}', timeout=20).json()
    except (httpx.HTTPError, ValueError):
        return {}
    ev = {e.get('eventAction'): e.get('eventDate') for e in j.get('events', [])}
    out = {'status': j.get('status'), 'created': ev.get('registration'), 'expires': ev.get('expiration'),
           'changed': ev.get('last changed'), 'ns': sorted(n.get('ldhName', '').lower() for n in j.get('nameservers', []))}
    for ent in j.get('entities', []):
        if 'registrar' in ent.get('roles', []):
            out['registrar'] = _vcard(ent, 'fn')
            for sub in ent.get('entities', []):
                if 'abuse' in sub.get('roles', []):
                    out['abuse'] = _vcard(sub, 'email')
    return out


def rdap_ip(ip):
    try:
        j = api.get(f'https://rdap.org/ip/{ip}', timeout=20).json()
    except (httpx.HTTPError, ValueError):
        return {}
    out = {'net': j.get('name'), 'country': j.get('country'), 'range': f"{j.get('startAddress')} - {j.get('endAddress')}"}
    stack = list(j.get('entities', []))
    while stack:
        ent = stack.pop()
        stack += ent.get('entities', [])
        if 'abuse' in ent.get('roles', []) and not out.get('abuse'):
            out['abuse'] = _vcard(ent, 'email')
        if 'registrant' in ent.get('roles', []) and not out.get('org'):
            out['org'] = _vcard(ent, 'fn')
    try:
        info = api.get(f'https://ipinfo.io/{ip}/json', timeout=15).json()
        out['asn'], out['ptr'] = info.get('org') or out.get('org') or out.get('net'), info.get('hostname')
        out['geo'] = ', '.join(str(x) for x in (info.get('city'), info.get('country')) if x)
    except (httpx.HTTPError, ValueError):
        pass
    out.setdefault('asn', out.get('org') or out.get('net'))
    return out


def _vcard(ent, field):
    for item in (ent.get('vcardArray') or [None, []])[1]:
        if item[0] == field:
            return item[3]
    return None


def wayback(url):
    """Minta arsip baru ke Wayback Machine; gagal -> snapshot terakhir yang ada."""
    if not T.PUBLIC_MODE:
        try:
            r = api.get(f'https://web.archive.org/save/{url}', timeout=90)
            if '/web/2' in str(r.url):
                return {'url': str(r.url), 'new': True}
        except httpx.HTTPError:
            pass
    try:
        s = api.get('https://archive.org/wayback/available', params={'url': url}, timeout=20).json()['archived_snapshots'].get('closest')
        if s:
            return {'url': s['url'], 'new': False, 'timestamp': s['timestamp']}
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    return None


def crtsh(reg):
    """Nama lain di sertifikat yang sama (SAN). Petunjuk, bukan bukti kepemilikan."""
    try:
        rows = api.get('https://crt.sh/', params={'q': reg, 'output': 'json', 'exclude': 'expired'}, timeout=60).json()
    except (httpx.HTTPError, ValueError):
        return []
    return [{'id': r.get('id'), 'issuer': r.get('issuer_name', '')[:80], 'not_before': r.get('not_before'),
             'names': sorted({n.strip().lstrip('*.').lower() for n in r.get('name_value', '').split('\n') if n.strip()})[:30]}
            for r in rows[:300]]


def brand_of(ext, reg):
    gen = set(words()['generik'])
    t = re.sub(r'[^a-z0-9-]', '', (ext.get('brand') or '').lower())
    if len(t) >= 4 and t not in gen and not t.isdigit():
        return t
    lab = reg.split('.')[0]
    return lab if len(lab) >= 4 and '-' not in lab and lab not in gen else None


DORK_ENGINES = (('https://www.bing.com/search', True), ('https://www.mojeek.com/search', False))  # (url, decode redirect u=a1)

EXA_FILE = Path(__file__).parent / 'data' / 'exa.json'  # pemakaian dan hasil bulan ini; ganti bulan = mulai baru


def exa_state():
    month = db.now()[:7]
    try:
        s = json.loads(EXA_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        s = {}
    return s if s.get('month') == month else {'month': month, 'used': 0, 'cache': {}}


def exa_key():
    """API key Exa: env EXA_API_KEY atau baris EXA_API_KEY= di .env (pola sama dengan ai.key); tanpa key sumber dilewati."""
    k = os.environ.get('EXA_API_KEY')
    f = Path(__file__).parent / '.env'
    if not k and f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            if line.strip().startswith('EXA_API_KEY='):
                k = line.split('=', 1)[1].strip().strip('"\'')
    return k or None


class Finder:
    def __init__(self, seed, log=print):
        self.seed, self.seed_reg, self.log = seed, reg_of(seed), log
        self.found, self.us = {}, Urlscan()
        self.info = {'hashes': [], 'scans': [], 'certs': [], 'brand': None}

    def add(self, host, via):
        try:
            h, r = normalize(host)
        except ValueError:
            return
        if r == self.seed_reg or ignored(h):
            return
        vs = self.found.setdefault(h, [])
        if not any(v['kind'] == via['kind'] and v.get('value') == via.get('value') and v.get('to') == via.get('to') for v in vs):
            vs.append(via)

    def links(self, exts, to=None, quiet=False):
        """Link keluar dan host aset milik operator (bukan CDN umum)."""
        n = len(self.found)
        for e in exts:
            for h in e['outbound']:
                self.add(h, {'kind': 'link', 'value': e.get('url', ''), 'src': 'halaman', 'to': to or self.seed})
            for h in {re.match(r'https?://([^/:?#]+)', a)[1].lower() for a in e['assets'] if re.match(r'https?://([^/:?#]+)', a)}:
                if reg_of(h) != reg_of(e['host']) and not ignored(h):
                    self.add(h, {'kind': 'assethost', 'value': h, 'src': 'halaman', 'to': to or self.seed})
        if not quiet:
            self.log(f'link keluar dan host aset: +{len(self.found) - n} kandidat')

    def dorks(self, ext):
        """Buka web lain dari nomor rekening, nama pemilik, dan merek: dork Bing + cadangan Mojeek (tanpa API key; DDG gagal TLS handshake dari mesin ini)."""
        n = len(self.found)
        qs = [f'"{p["number"]}" slot deposit' for p in ext.get('payments', [])[:4]]
        names = [self.info['brand']] if self.info['brand'] else []
        names += [p['name'] for p in ext.get('payments', []) if p.get('name')]
        for nm in list(dict.fromkeys(names))[:3]:
            qs += [f'"{nm}" slot deposit', f'"{nm}" link alternatif', f'site:t.me "{nm}"']
        for i, q in enumerate(list(dict.fromkeys(qs))[:T.DORK_MAX]):
            if i:
                time.sleep(1)  # sopan ke endpoint HTML publik
            for url, bing in DORK_ENGINES:
                try:
                    r = api.get(url, params={'q': q}, timeout=15)
                except httpx.HTTPError:
                    continue
                if r.status_code != 200:
                    continue
                got = 0
                for h in re.findall(r'href="(https?://[^"]+)"', r.text):
                    if bing:
                        m = re.search(r'u=a1([A-Za-z0-9_-]+)', h)  # link redirect Bing: u=a1<base64url>
                        if m:
                            try:
                                h = base64.urlsafe_b64decode(m.group(1) + '=' * (-len(m.group(1)) % 4)).decode('utf-8', 'replace')
                            except ValueError:
                                continue
                    host = (re.match(r'https?://([^/:?#]+)', h) or [None, ''])[1].lower()
                    if not host or host in DORK_SKIP or any(host.endswith('.' + s) for s in DORK_SKIP):
                        continue
                    self.add(host, {'kind': 'dork', 'value': q, 'src': 'pencarian web'})
                    got += 1
                if got:
                    break  # engine ini berhasil; cadangan tak perlu dicoba
        self.log(f'dork pencarian web: +{len(self.found) - n} kandidat')

    def exa(self, ext=None):
        """Penemuan semantik via Exa REST: situs serupa seed (findSimilar) + kueri merek/nama pemilik (search)."""
        k = exa_key()
        if not k:
            return
        n, state, sent = len(self.found), exa_state(), 0
        calls = [('findSimilar', {'url': f'https://{self.seed}', 'numResults': 10})]
        names = [self.info['brand']] if self.info['brand'] else []
        names += [p['name'] for p in (ext or {}).get('payments', []) if p.get('name')]
        for nm in list(dict.fromkeys(names))[:2]:
            calls.append(('search', {'query': f'online slot games site {nm}', 'numResults': 10}))
        for path, body in calls[:T.EXA_MAX]:
            what = f"{path} {body.get('query') or body['url']}"
            urls = state['cache'].get(what)
            if urls is None:
                if state['used'] >= T.EXA_MONTH:
                    self.log(f'Exa: jatah bulan ini habis ({T.EXA_MONTH} panggilan)')
                    break
                if sent:
                    time.sleep(1)  # sopan ke endpoint publik
                sent += 1
                state['used'] += 1  # dicatat sebelum dikirim: panggilan gagal pun ikut terhitung
                EXA_FILE.write_text(json.dumps(state), encoding='utf-8')
                try:
                    r = api.post(f'https://api.exa.ai/{path}', json=body, headers={'x-api-key': k}, timeout=20)
                except httpx.HTTPError:
                    continue
                if r.status_code != 200:
                    self.log(f'Exa {path}: HTTP {r.status_code} (dilewati)')
                    continue
                try:
                    urls = [x.get('url') or '' for x in r.json().get('results', [])]
                except ValueError:
                    continue
                state['cache'][what] = urls
                EXA_FILE.write_text(json.dumps(state), encoding='utf-8')
            for url in urls:
                host = (re.match(r'https?://([^/:?#]+)', url) or [None, ''])[1].lower()
                if not host or host in DORK_SKIP or any(host.endswith('.' + s) for s in DORK_SKIP):
                    continue
                self.add(host, {'kind': 'dork', 'value': body.get('query', self.seed), 'src': 'Exa'})
        self.log(f"Exa pencarian semantik: +{len(self.found) - n} kandidat ({sent} panggilan, bulan ini {state['used']}/{T.EXA_MONTH})")

    def urlscan(self, ext):
        """Riwayat scan domain seed (redirect ke domain lain) dan merek di judul halaman."""
        n = len(self.found)
        brand = self.info['brand'] = brand_of(ext, self.seed_reg)
        qs = [(f'page.domain:"{self.seed}" OR domain:"{self.seed}"', 'redirect')]
        if brand:
            qs.append((f'page.title:"{brand}"', 'name'))
        for q, kind in qs:
            for x in (self.us.search(q) or {}).get('results', []):
                d, ref = x['page'].get('domain', ''), f"https://urlscan.io/result/{x['_id']}/"
                self.info['scans'].append({'q': q, 'domain': d, 'url': x['page'].get('url'), 'title': x['page'].get('title'),
                                           'time': x['task'].get('time'), 'ref': ref, 'ip': x['page'].get('ip'), 'asn': x['page'].get('asnname')})
                if kind == 'name':
                    self.add(d, {'kind': 'name', 'value': brand, 'src': 'urlscan judul', 'ref': ref, 'time': x['task'].get('time')})
                elif d and reg_of(d) != self.seed_reg:
                    self.add(d, {'kind': 'redirect', 'value': f"{x['task'].get('domain')} -> {d}", 'src': 'urlscan', 'ref': ref, 'time': x['task'].get('time')})
        self.log(f'urlscan (domain, merek "{brand}"): +{len(self.found) - n} kandidat')

    def certs(self, live_san):
        n = len(self.found)
        self.info['certs'] = crtsh(self.seed_reg)
        names = {x for c in self.info['certs'] for x in c['names']} | {x.lstrip('*.') for x in live_san}
        for x in names:
            self.add(x, {'kind': 'certsan', 'value': f'sertifikat {self.seed_reg}', 'src': 'crt.sh / TLS'})
        self.log(f'crt.sh: {len(self.info["certs"])} sertifikat, +{len(self.found) - n} kandidat')

    def pool(self, con):
        """Cocokkan ciri kuat seed ke semua host yang sudah tersimpan (kolam + run sebelumnya)."""
        n = len(self.found)
        for h, kind, value in db.hosts_sharing(con, self.seed, STRONG):
            self.add(h, {'kind': kind, 'value': value, 'src': 'kolam'})
        self.log(f'kolam: +{len(self.found) - n} kandidat')

    def patterns(self, ext=None):
        """Tebak domain saudara dari merek + nama pemilik rekening (payname): cek DNS per kombinasi."""
        brands = [b for b in [self.info['brand']] if b]
        for p in (ext or {}).get('payments', []):
            n = re.sub(r'[^a-z0-9]', '', (p.get('name') or '').lower())
            if 5 <= len(n) <= 24 and n not in brands:
                brands.append(n)
        brands = brands[:3]  # merek + maks 2 nama pemilik rekening
        tried, hit = 0, 0
        for s in PATTERN_SUFFIX:
            for t in PATTERN_TLD:
                for brand in brands:
                    for name in ({f'{brand}{s}', f'{brand}-{s}'} if s else {brand}):
                        d = f'{name}.{t}'
                        if tried >= T.PATTERN_MAX or d in self.found or reg_of(d) == self.seed_reg:
                            continue
                        tried += 1
                        if doh(d):
                            hit += 1
                            self.add(d, {'kind': 'name', 'value': brand, 'src': 'pola nama'})
        self.log(f'pola nama {", ".join(brands) or "-"}: {tried} dicek, {hit} ada di DNS')

    def hashes(self, ext):
        """Hash favicon/aset seed -> urlscan hash: (siapa lagi memuat file yang sama). Mengembalikan fitur seed."""
        n, feats = len(self.found), []
        for kind, h, u in hash_assets(ext, T.ASSET_MAX):
            j = self.us.search(f'hash:{h}')
            total = (j or {}).get('total', 0)
            common = total > T.HASH_COMMON  # library/aset umum, bukan ciri operator
            self.info['hashes'].append({'kind': kind, 'sha256': h, 'url': u, 'urlscan_total': total, 'common': common})
            if common:
                continue
            feats.append((kind, h))
            for x in (j or {}).get('results', []):
                self.add(x['page']['domain'], {'kind': kind, 'value': h, 'src': 'urlscan hash', 'ref': f"https://urlscan.io/result/{x['_id']}/",
                                               'time': x['task'].get('time')})
        self.log(f'hash favicon/aset: {len(self.info["hashes"])} file, +{len(self.found) - n} kandidat')
        if not self.info['hashes']:
            self.log('hash aset kosong: sumber gambar gagal diambil atau diblokir; pivot favicon tidak tersedia pada run ini')
        return feats
