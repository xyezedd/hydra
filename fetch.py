"""Fetcher aman: GET publik saja. DNS lewat DoH (melewati blokir DNS ISP), koneksi dipin ke IP hasil DoH,
IP non-publik ditolak di setiap hop, batas waktu/ukuran/redirect dari thresholds."""
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

import thresholds as T
from db import now
from norm import normalize

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
HDR = {'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'id-ID,id;q=0.9,en;q=0.5'}
DOH = ('https://dns.google/resolve', 'https://cloudflare-dns.com/dns-query')
RTYPE = {'A': 1, 'NS': 2, 'CNAME': 5}
BLOCK_HINTS = ('block', 'internetpositif', 'internet-positif', 'trustpositif', 'nawala', 'aduankonten')

api = httpx.Client(timeout=30, follow_redirects=True, headers={'User-Agent': UA})
_web = httpx.Client(follow_redirects=False, verify=True)
_web_insecure = httpx.Client(follow_redirects=False, verify=False)


class FetchError(Exception):
    pass


def doh(name, rtype='A'):
    """Jawaban DNS publik. Mengembalikan None bila NXDOMAIN, [] bila tidak ada record."""
    for url in DOH:
        try:
            j = api.get(url, params={'name': name, 'type': rtype}, headers={'accept': 'application/dns-json'}, timeout=10).json()
        except (httpx.HTTPError, ValueError):
            continue
        if j.get('Status') == 3:
            return None
        return [a['data'].rstrip('.') for a in j.get('Answer', []) if a.get('type') == RTYPE[rtype]]
    return []


def is_public(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_global and not a.is_multicast


def block_check(host):
    """Bandingkan resolver sistem (jaringan ISP Indonesia) dengan DoH. PTR berisi 'block' dll = halaman blokir ISP."""
    try:
        sys_ips = sorted({i[4][0] for i in socket.getaddrinfo(host, 443, socket.AF_INET)})
    except OSError:
        sys_ips = []
    doh_ips = doh(host) or []
    ptr = {}
    for ip in sys_ips[:3]:
        try:
            ptr[ip] = socket.gethostbyaddr(ip)[0]
        except OSError:
            ptr[ip] = ''
    hint = any(h in p.lower() for p in ptr.values() for h in BLOCK_HINTS)
    return {'host': host, 'system_ips': sys_ips, 'doh_ips': doh_ips, 'ptr': ptr, 'checked_at': now(),
            'blocked': hint, 'mismatch': bool(sys_ips and doh_ips and not set(sys_ips) & set(doh_ips)),
            'system_nx': not sys_ips and bool(doh_ips)}


_META_REFRESH = re.compile(r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]*content=["\']?\s*\d+\s*;\s*url=([^"\'>\s]+)', re.I)


def _get_once(url, max_bytes):
    u = urlsplit(url)
    if u.scheme not in ('http', 'https'):
        raise FetchError(f'skema {u.scheme} ditolak')
    if u.username is not None or u.password is not None:
        raise FetchError('URL berkredensial ditolak')
    if u.port not in (None, 80, 443):
        raise FetchError('port selain 80/443 ditolak')
    normalize(u.hostname or '')  # tolak IP, localhost, kredensial
    ips = doh(u.hostname)
    if not ips:
        raise FetchError('DNS: NXDOMAIN' if ips is None else 'DNS: tidak ada record A')
    bad = [i for i in ips if not is_public(i)]
    if bad:
        raise FetchError(f'IP non-publik ditolak: {bad[0]}')
    ip = ips[0]
    port = u.port or (443 if u.scheme == 'https' else 80)
    target = f'{u.scheme}://{ip}:{port}{u.path or "/"}' + (f'?{u.query}' if u.query else '')
    headers = {**HDR, 'Host': u.hostname + (f':{u.port}' if u.port else '')}
    ext = {'sni_hostname': u.hostname} if u.scheme == 'https' else {}
    tls_error = None
    for client in (_web, _web_insecure):
        try:
            with client.stream('GET', target, headers=headers, extensions=ext, timeout=T.TIMEOUT) as r:
                cert = {}
                ns = r.extensions.get('network_stream')
                so = ns.get_extra_info('ssl_object') if ns and u.scheme == 'https' else None
                if so:
                    cert = so.getpeercert() or {}
                buf, truncated = bytearray(), False
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) >= max_bytes:
                        buf, truncated = buf[:max_bytes], True
                        break
                return r, bytes(buf), truncated, ip, ips, cert, tls_error
        except httpx.ConnectError as e:
            # sertifikat rusak/kedaluwarsa umum di situs judol: catat, lalu ambil ulang tanpa verifikasi
            if client is _web and any(k in str(e).upper() for k in ('CERTIFICATE', 'SSL')):
                tls_error = str(e)[:200]
                continue
            raise FetchError(f'koneksi gagal: {e}'[:200])
        except httpx.HTTPError as e:
            raise FetchError(f'{type(e).__name__}: {e}'[:200])
    raise FetchError(f'TLS: {tls_error}')


def fetch(url, raw=False, max_bytes=T.MAX_BYTES, max_redirects=T.MAX_REDIRECTS):
    """GET satu URL dengan redirect manual (cek ulang IP tiap hop). raw=True: kembalikan bytes saja."""
    chain, t0 = [], time.time()
    for _ in range(max_redirects + 1):
        r, body, truncated, ip, ips, cert, tls_error = _get_once(url, max_bytes)
        loc = r.headers.get('location') if r.status_code in (301, 302, 303, 307, 308) else None
        html = ''
        if not raw and not loc:
            html = body.decode(r.charset_encoding or 'utf-8', 'replace')
            m = _META_REFRESH.search(html[:20000])
            if m and urljoin(url, m.group(1)) != url:
                loc = m.group(1)
        if loc:
            chain.append({'url': url, 'status': r.status_code, 'ip': ip, 'to': urljoin(url, loc)})
            url = urljoin(url, loc)
            continue
        if raw:
            if r.status_code != 200 or body.lstrip()[:15].lower().startswith((b'<!doctype', b'<html')):
                raise FetchError(f'aset tidak valid (HTTP {r.status_code})')
            return body
        san = [v for k, v in cert.get('subjectAltName', ()) if k == 'DNS']
        issuer = dict(x[0] for x in cert.get('issuer', ())) if cert else {}
        return {'url': chain[0]['url'] if chain else url, 'final_url': url, 'host': urlsplit(url).hostname,
                'status': r.status_code, 'ip': ip, 'ips': ips, 'headers': dict(r.headers), 'html': html,
                'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body), 'truncated': truncated,
                'tls_error': tls_error, 'cert_san': san, 'cert_issuer': issuer.get('organizationName') or issuer.get('commonName'),
                'cert_not_before': cert.get('notBefore'), 'chain': chain, 'fetched_at': now(),
                'elapsed': round(time.time() - t0, 2)}
    raise FetchError(f'redirect lebih dari {max_redirects} kali')


def fetch_site(host):
    """Coba https, http, lalu www. Mengembalikan hasil fetch atau melempar error terakhir."""
    err = None
    for url in (f'https://{host}/', f'http://{host}/', f'https://www.{host}/'):
        try:
            return fetch(url)
        except (FetchError, ValueError) as e:
            err = e
    raise FetchError(str(err))


# --- Chrome headless (screenshot dan cetak PDF), tanpa Playwright ---

_container = os.environ.get('HYDRA_REQUIRE_AUTH') == '1'
_slots = threading.BoundedSemaphore(1 if _container else 4)


def chrome_path():
    for p in (os.environ.get('CHROME_PATH'), r'C:\Program Files\Google\Chrome\Application\chrome.exe',
              r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
              shutil.which('chrome'), shutil.which('google-chrome'), shutil.which('chromium'), shutil.which('msedge')):
        if p and os.path.exists(p):
            return p
    raise FetchError('Chrome/Edge tidak ditemukan, set CHROME_PATH')


def chrome(args, timeout=90):
    # Maks 2 sekaligus dan prioritas rendah, supaya UI dan komputer tetap lancar selama pemeriksaan.
    with _slots:
        profile = tempfile.mkdtemp(prefix='hydra-chrome-')
        try:
            container_flags = ['--disable-dev-shm-usage'] if _container else []
            if T.PUBLIC_MODE:
                if not args[-1].startswith('file:///') or not any(a.startswith('--print-to-pdf=') for a in args):
                    raise FetchError('Chromium publik hanya mencetak HTML dossier lokal')
                # Railway menolak sandbox Chromium. Mode ini hanya membaca dossier lokal yang di-escape.
                container_flags += (['--no-sandbox'] if _container and os.name == 'posix' else [])
                container_flags += ['--proxy-server=http://127.0.0.1:1', '--proxy-bypass-list=<-loopback>',
                                    '--disable-quic', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp']
            return subprocess.run([chrome_path(), '--headless=new', '--disable-gpu', '--no-first-run', '--disable-extensions',
                            '--disable-background-networking', '--mute-audio', f'--user-data-dir={profile}', *container_flags, *args],
                           capture_output=True, timeout=timeout, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        except subprocess.TimeoutExpired:
            pass
        finally:
            shutil.rmtree(profile, ignore_errors=True)


def screenshot(url, ip, out_png):
    """Screenshot halaman publik; host dipetakan ke IP hasil DoH agar halaman asli (bukan halaman blokir) yang tampil."""
    u = urlsplit(url)
    if u.scheme not in ('http', 'https') or u.username is not None or u.password is not None or u.port not in (None, 80, 443):
        raise FetchError('URL screenshot ditolak')
    host = u.hostname
    normalize(host)
    if not is_public(ip):
        raise FetchError('IP non-publik')
    if os.path.exists(out_png):
        os.remove(out_png)
    # Situs penuh animasi kadang tak selesai dengan virtual time; --timeout dipotret apa adanya setelah batas waktu nyata.
    for wait in ('--timeout=15000', '--virtual-time-budget=8000'):
        chrome(['--hide-scrollbars', '--window-size=1280,1000', f'--screenshot={out_png}', wait,
                f'--host-resolver-rules=MAP {host} {ip}', url], timeout=60)
        if os.path.exists(out_png) and os.path.getsize(out_png) > 0:
            return True
    return False


def render(url, ip, timeout=90):
    """DOM setelah render JavaScript (Chrome headless --dump-dom); host dipin ke IP DoH seperti screenshot()."""
    u = urlsplit(url)
    if u.scheme not in ('http', 'https') or u.username is not None or u.password is not None or u.port not in (None, 80, 443):
        raise FetchError('URL render ditolak')
    normalize(u.hostname or '')
    if not is_public(ip):
        raise FetchError('IP non-publik')
    dom = ''
    for wait in ('--virtual-time-budget=8000', '--timeout=15000'):  # situs JS berat bisa macet di satu mode tunggu
        r = chrome(['--dump-dom', wait, f'--host-resolver-rules=MAP {u.hostname} {ip}', url], timeout=timeout)
        dom = (r.stdout or b'').decode('utf-8', 'replace') if r is not None and r.returncode == 0 else ''
        if dom.strip():
            return dom
    raise FetchError('render DOM kosong (Chrome gagal atau halaman kosong)')


def print_pdf(html_path, out_pdf):
    # Jangan hapus dossier lama sebelum hasil baru siap; Chrome kadang gagal memulai.
    tmp = os.path.abspath(str(out_pdf) + '.new.pdf')
    if os.path.exists(tmp):
        os.remove(tmp)
    result = chrome(['--no-pdf-header-footer', f'--print-to-pdf={tmp}', '--virtual-time-budget=3000',
                     Path(html_path).resolve().as_uri()], timeout=120)
    if not os.path.exists(tmp):
        detail = result.stderr.decode(errors='replace')[-450:] if result and result.stderr else ''
        raise FetchError(f'Chrome gagal mencetak PDF{": " + detail if detail else ""}')
    os.replace(tmp, out_pdf)


def check_public_browser():
    """Pastikan Railway bisa mencetak PDF lokal sebelum menerima pemeriksaan."""
    with tempfile.TemporaryDirectory() as tmp:
        page, pdf = os.path.join(tmp, 'check.html'), os.path.join(tmp, 'check.pdf')
        with open(page, 'w', encoding='utf-8') as file:
            file.write('<!doctype html><title>Hydra</title><p>PDF startup check</p>')
        print_pdf(page, pdf)
        with open(pdf, 'rb') as file:
            if file.read(4) != b'%PDF':
                raise FetchError('Chromium tidak menghasilkan PDF yang valid')
