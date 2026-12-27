"""HTML -> ciri. Hanya membaca isi halaman publik; tidak mengeksekusi apa pun."""
import hashlib
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from norm import reg_of

BANKS = r'BCA|BRI|BNI|MANDIRI|CIMB(?:\s*NIAGA)?|DANAMON|PERMATA|BSI|BTN|PANIN|MAYBANK|OCBC(?:\s*NISP)?|JAGO|SEABANK|BTPN|JENIUS|BJB|MEGA|SINARMAS|NEOBANK|BANK\s*NEO|ALLO\s*BANK|BLU'
EWALLETS = r'DANA|OVO|GO-?PAY|LINK\s*AJA|SHOPEE\s*PAY|SAKUKU|ISAKU|DOKU'
_NUM = r'(\d[\d .-]{6,22}\d)'
_NAME = r'(?:[ \t]*[,(]?[ \t]*(?:a\.?[ \t]*n\.?|atas[ \t]+nama|an)[ \t]*[:.]?[ \t]*([A-Za-z][A-Za-z .\']{2,40}))?'
RX_BANK = re.compile(rf'\b({BANKS})\b[^\d\n]{{0,40}}?{_NUM}{_NAME}', re.I)
RX_BANK_REV = re.compile(rf'{_NUM}{_NAME}[^\n]{{0,40}}?\b({BANKS})\b', re.I)  # urutan "angka dulu, bank belakangan"
RX_EWALLET = re.compile(rf'\b({EWALLETS})\b[^\d\n]{{0,40}}?((?:\+?62|0)8[\d .-]{{7,14}}\d){_NAME}', re.I)
RX_NMID = re.compile(r'\b(ID\d{13,15})\b')
RX_VA = re.compile(r'(?:virtual\s*account|\bva\b)[^\d\n]{0,40}?(\d{10,20})', re.I)
RX_MINDEPO = re.compile(r'min(?:imal|\.)?\s*(?:depo(?:sit)?|dp|wd|withdraw)\s*[:=]?\s*(?:rp\.?\s*|idr\s*)?(\d[\d.,]*\s*(?:rb|ribu|k|000)?)', re.I)
RX_JAM = re.compile(r'((?:online|buka|layanan|cs)\s+24\s*jam|jam\s+(?:offline|gangguan|maintenance)[^.\n]{0,60})', re.I)
RX_WA = re.compile(r'(?:wa\.me/|whatsapp\.com/send\?phone=|wa\.link/)\+?(\d{9,15})', re.I)
RX_TG = re.compile(r'(?:t\.me|telegram\.me)/(?:\+|joinchat/)?([A-Za-z0-9_]{5,40})', re.I)

TRACKERS = {
    'GA': re.compile(r'(?:gtag/js\?id=|gtag\(\s*[\'"]config[\'"]\s*,\s*[\'"])((?:G|AW|UA)-[A-Z0-9-]{4,14})'),
    'GTM': re.compile(r'\b(GTM-[A-Z0-9]{4,9})\b'),
    'UA': re.compile(r'\b(UA-\d{4,10}-\d{1,3})\b'),
    'ADSENSE': re.compile(r'\b(ca-pub-\d{10,20})\b'),
    'FBPIXEL': re.compile(r'fbq\(\s*[\'"]init[\'"]\s*,\s*[\'"](\d{10,20})'),
    'TIKTOK': re.compile(r'ttq\.load\(\s*[\'"]([A-Z0-9]{15,25})'),
    'HISTATS': re.compile(r'Histats\.start[\'"]?\s*,\s*[\'"]?1\s*,\s*(\d{5,9})'),
    'YANDEX': re.compile(r'(?:mc\.yandex\.ru/watch/|ym\(\s*)(\d{6,10})'),
    'LIVECHAT': re.compile(r'__lc\.license\s*=\s*(\d{6,10})'),
    'TAWK': re.compile(r'embed\.tawk\.to/([0-9a-f]{24})'),
    'CLARITY': re.compile(r'clarity\.ms/tag/([a-z0-9]{8,12})'),
    'GSV': re.compile(r'google-site-verification["\']\s+content=["\']([\w-]{20,60})'),
}
ADNETS = {
    'Google AdSense': 'googlesyndication', 'Meta Pixel': "fbq('init'", 'TikTok Pixel': 'analytics.tiktok.com',
    'PopAds': 'popads.net', 'PropellerAds': 'propellerads', 'Adsterra': 'adsterra', 'ExoClick': 'exoclick',
    'JuicyAds': 'juicyads', 'HilltopAds': 'hilltopads', 'A-Ads': 'a-ads.com', 'MGID': 'mgid.com',
    'Taboola': 'taboola', 'Outbrain': 'outbrain', 'PopCash': 'popcash', 'Clickadu': 'clickadu', 'Monetag': 'monetag',
    'Google Ads': 'googleadservices', 'DoubleClick': 'doubleclick.net',
}
ANALYTICS = {'GA': 'Google Analytics', 'GTM': 'Google Tag Manager', 'UA': 'Google Analytics (UA)', 'ADSENSE': 'AdSense',
             'FBPIXEL': 'Meta Pixel', 'TIKTOK': 'TikTok Pixel', 'HISTATS': 'Histats', 'YANDEX': 'Yandex Metrica',
             'LIVECHAT': 'LiveChat', 'TAWK': 'Tawk.to', 'CLARITY': 'MS Clarity', 'GSV': 'Google Site Verification'}
LEGAL = re.compile(r'(pagcor|cura[cç]ao(?:\s*e-?gaming)?|malta\s+gaming|\bmga\b|first\s+cagayan|isle\s+of\s+man|gaming\s+lab(?:s)?|bmm\s*testlabs|itech\s*labs|'
                   r'lisensi\s+resmi|licen[sc]ed?\s+by|\b18\s*\+|responsible\s+gaming|syarat\s*(?:&|dan)\s*ketentuan|terms\s*(?:&|and)\s*conditions|'
                   r'kebijakan\s+privasi|privacy\s+policy|pt\.?\s+[a-z][a-z ]{3,40})', re.I)
AFF_KEYS = ('ref', 'reff', 'referral', 'aff', 'affiliate', 'kode', 'code', 'invite', 'upline')
ASSET_EXT = ('.js', '.css', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.ico')


def _digits(s):
    return re.sub(r'\D', '', s)


def _phone(s):
    d = _digits(s)
    return '0' + d[2:] if d.startswith('62') else d


def simhash(tokens, n):
    shingles = [' '.join(tokens[i:i + n]) for i in range(max(1, len(tokens) - n + 1))] if tokens else []
    v = [0] * 64
    for s in shingles:
        h = int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), 'big')
        for i in range(64):
            v[i] += 1 if h >> i & 1 else -1
    return f'{sum(1 << i for i in range(64) if v[i] > 0):016x}'


def hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count('1')


def payments(text):
    """Instrumen pembayaran yang terpampang di teks halaman."""
    out = []
    vas = set(RX_VA.findall(text))
    for m in RX_BANK.finditer(text):
        num = _digits(m.group(2))
        if 10 <= len(num) <= 16 and num not in vas and not num.startswith(('08', '628')) and ':' not in m.group(2):
            out.append({'type': 'bank', 'provider': re.sub(r'\s+', ' ', m.group(1).upper()), 'number': num,
                        'name': (m.group(3) or '').strip().upper() or None})
    for m in RX_BANK_REV.finditer(text):
        num = _digits(m.group(1))
        if 10 <= len(num) <= 16 and num not in vas and not num.startswith(('08', '628')) and ':' not in m.group(1):
            out.append({'type': 'bank', 'provider': re.sub(r'\s+', ' ', m.group(3).upper()), 'number': num,
                        'name': (m.group(2) or '').strip().upper() or None})
    for m in RX_EWALLET.finditer(text):
        out.append({'type': 'ewallet', 'provider': re.sub(r'[\s-]+', '', m.group(1).upper()), 'number': _phone(m.group(2)),
                    'name': (m.group(3) or '').strip().upper() or None})
    if re.search(r'qris|nmid', text, re.I):
        out += [{'type': 'qris', 'provider': 'QRIS', 'number': n, 'name': None} for n in RX_NMID.findall(text)]
    out += [{'type': 'va', 'provider': 'VA', 'number': n, 'name': None, 'prefix': n[:5]} for n in vas]
    seen, uniq = set(), []
    for p in out:
        k = (p['type'], p['provider'], p['number'])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def extract(html, url, headers=None):
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    host = urlsplit(url).hostname or ''
    reg = reg_of(host)
    tree = LexborHTMLParser(html or '<html></html>')
    title = (tree.css_first('title').text(strip=True) if tree.css_first('title') else '')[:300]
    vis = LexborHTMLParser(html or '<html></html>')  # salinan untuk teks terlihat (tanpa script/style)
    for n in vis.css('script, style, noscript, template'):
        n.decompose()
    # baris dipertahankan agar nama pemilik rekening tidak menyambung ke baris berikutnya
    vtext = re.sub(r'\s*\n\s*', '\n', re.sub(r'[^\S\n]+', ' ', vis.body.text(separator='\n') if vis.body else '')).strip()[:200_000]
    low = vtext.lower()

    def meta(name):
        n = tree.css_first(f'meta[name="{name}"]') or tree.css_first(f'meta[property="{name}"]')
        return (n.attributes.get('content') or '').strip() if n else ''

    links, outbound, internal, apks, affs, apk_urls = [], set(), [], set(), set(), []
    for a in tree.css('a[href]'):
        href = (a.attributes.get('href') or '').strip()
        if not href or href.startswith(('javascript:', 'mailto:', 'tel:', '#')):
            continue
        absu = urljoin(url, href)
        u = urlsplit(absu)
        if u.scheme not in ('http', 'https') or not u.hostname:
            continue
        label = re.sub(r'\s+', ' ', a.text(strip=True))[:80]
        links.append({'url': absu[:500], 'text': label})
        h = u.hostname.lower()
        if reg_of(h) == reg:
            internal.append({'url': absu[:500], 'text': label})
        else:
            outbound.add(h[4:] if h.startswith('www.') else h)
        if u.path.lower().endswith('.apk'):
            apks.add('apk:' + u.path.rsplit('/', 1)[-1].lower())
            apk_urls.append(absu)
        if 'play.google.com' in h and 'id=' in u.query:
            apks.add('play:' + parse_qs(u.query).get('id', [''])[0])
        for k, v in parse_qs(u.query).items():
            if k.lower() in AFF_KEYS and v and v[0] and reg_of(h) != reg:
                affs.add(f'{reg_of(h)}?{k}={v[0][:40]}')

    assets, assethosts = [], set()
    for sel, attr in (('script[src]', 'src'), ('link[rel*="stylesheet"]', 'href'), ('link[rel*="icon"]', 'href'),
                      ('img[src]', 'src'), ('img[data-src]', 'data-src'), ('link[rel="preload"]', 'href')):
        for n in tree.css(sel):
            v = (n.attributes.get(attr) or '').strip()
            if not v or v.startswith('data:'):
                continue
            absu = urljoin(url, v)
            u = urlsplit(absu)
            if u.scheme not in ('http', 'https') or not u.hostname:
                continue
            assets.append(absu[:500])
            if reg_of(u.hostname) != reg:
                assethosts.add(u.hostname.lower())
    og = meta('og:image')
    if og:
        ogu = urljoin(url, og)
        assets.append(ogu[:500])
        h = urlsplit(ogu).hostname or ''
        if h and reg_of(h) != reg:
            assethosts.add(h.lower())
    icon = next((a for a in assets if a.lower().split('?')[0].endswith(('.ico', '.png', '.svg', '.webp')) and
                 any(n.attributes.get('href') == a or urljoin(url, n.attributes.get('href') or '') == a
                     for n in tree.css('link[rel*="icon"]'))), urljoin(url, '/favicon.ico'))

    trackers = {}
    for k, rx in TRACKERS.items():
        for v in set(rx.findall(html or '')):
            trackers.setdefault(k, set()).add(v)
    if 'GA' in trackers:
        trackers['GA'] = {v for v in trackers['GA'] if not v.startswith('UA-')} | trackers.get('UA', set())
    hl = (html or '').lower()
    adnets = sorted(n for n, s in ADNETS.items() if s in hl)

    fp = {}
    gen = meta('generator')
    if gen:
        fp['generator'] = gen[:80]
    m = re.search(r'wp-content/themes/([\w-]+)', html or '')
    if m:
        fp['tema'] = 'WordPress: ' + m.group(1)
    for sig, name in (('/_next/', 'Next.js'), ('__nuxt', 'Nuxt'), ('ng-version', 'Angular'), ('data-reactroot', 'React'),
                      ('wp-content', 'WordPress'), ('laravel', 'Laravel'), ('livewire', 'Laravel Livewire'),
                      ('vue.', 'Vue'), ('jquery', 'jQuery'), ('bootstrap', 'Bootstrap'), ('amp-', 'AMP'),
                      ('swiper', 'Swiper'), ('owl.carousel', 'Owl Carousel'), ('tailwind', 'Tailwind')):
        if sig in hl:
            fp.setdefault('framework', [])
            if name not in fp['framework']:
                fp['framework'].append(name)
    for k in ('server', 'x-powered-by', 'via', 'x-cache'):
        if headers.get(k):
            fp[k] = headers[k][:80]
    cdn = ('Cloudflare' if 'cf-ray' in headers or headers.get('server', '').lower() == 'cloudflare' else
           'Akamai' if 'akamai' in str(headers).lower() else 'Fastly' if 'x-fastly' in str(headers).lower() or 'fastly' in headers.get('via', '').lower() else
           'Vercel' if 'x-vercel-id' in headers else 'Netlify' if 'x-nf-request-id' in headers else
           'CloudFront' if 'x-amz-cf-id' in headers else None)
    if cdn:
        fp['cdn'] = cdn

    brand = re.split(r'[\s:|\-–—]+', title.strip())[0].lower() if title else ''
    desc = meta('description') or meta('og:description')
    phrase = re.sub(r'\s+', ' ', desc.lower())
    for t in {brand, reg.split('.')[0]} - {''}:
        phrase = phrase.replace(t, '#')
    phrase = phrase.strip()

    pays = payments(vtext)
    feats = set()
    for p in pays:
        feats.add((p['type'] if p['type'] != 'va' else 'va', f"{p['provider']}:{p['number']}"))
        if p.get('name'):
            feats.add(('payname', p['name']))
    feats |= {('wa', _phone(n)) for n in RX_WA.findall(html or '')}
    feats |= {('tg', n.lower()) for n in RX_TG.findall(html or '') if n.lower() not in ('share', 'joinchat', 'iv', 's')}
    for k, vs in trackers.items():
        feats |= {('tracker', f'{k}:{v}') for v in vs}
    feats |= {('apk', a) for a in apks}
    feats |= {('assethost', h) for h in assethosts}
    if fp.get('generator'):
        feats.add(('generator', fp['generator'][:60]))
    if fp.get('tema'):
        feats.add(('theme', fp['tema'][:60]))
    if len(phrase) >= 40:
        feats.add(('phrase', phrase[:200]))
    tokens = re.findall(r'\w+', low)
    feats.add(('simtext', simhash(tokens, 3)))
    tags = [n.tag for n in tree.root.traverse() if n.tag and not n.tag.startswith('-')] if tree.root else []
    feats.add(('simdom', simhash(tags, 4)))

    return {
        'host': host, 'reg': reg, 'title': title, 'description': desc[:300], 'text': vtext, 'brand': brand,
        'links': links[:500], 'internal': internal[:300], 'outbound': sorted(outbound), 'assets': list(dict.fromkeys(assets)),
        'favicon_url': icon, 'trackers': {k: sorted(v) for k, v in trackers.items()}, 'adnets': adnets,
        'affiliates': sorted(affs), 'apks': sorted(apks), 'apk_urls': list(dict.fromkeys(apk_urls)),
        'legal': sorted({re.sub(r'\s+', ' ', x.lower()) for x in LEGAL.findall(vtext)})[:30],
        'payments': pays, 'min_depo': sorted(set(RX_MINDEPO.findall(vtext)))[:10], 'jam': sorted(set(RX_JAM.findall(vtext)))[:5],
        'fingerprint': fp, 'features': sorted(feats),
    }


if __name__ == '__main__':
    import json
    from pathlib import Path
    for f in sorted((Path(__file__).parent / 'fixtures').glob('*.html')):
        e = extract(f.read_text(encoding='utf-8'), f'https://{f.stem}/')
        print(f.name, json.dumps({k: e[k] for k in ('title', 'payments', 'trackers', 'apks', 'outbound')}, ensure_ascii=False))
