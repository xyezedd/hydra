import ipaddress
import re
from urllib.parse import urlsplit

import tldextract

# Daftar PSL bawaan paket (offline); domain privat seperti pages.dev dihitung sebagai suffix.
_ext = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)
_LABEL = re.compile(r'^(?!-)[a-z0-9-]{1,63}(?<!-)$')
_LOCAL = ('localhost', '.local', '.localhost', '.internal', '.lan', '.home', '.arpa')


def normalize(text):
    """Teks URL -> (host, reg). host: huruf kecil tanpa www/path/port; reg: eTLD+1. Gagal = ValueError(alasan)."""
    s = (text or '').strip()
    if not s:
        raise ValueError('kosong')
    if len(s) > 300:
        raise ValueError('lebih dari 300 karakter')
    if '://' not in s:
        s = 'http://' + s
    try:
        u = urlsplit(s)
        u.port  # port di luar 0-65535 -> ValueError
    except ValueError:
        raise ValueError('URL tidak valid')
    if u.username is not None or u.password is not None:
        raise ValueError('mengandung kredensial')
    host = (u.hostname or '').rstrip('.')
    try:
        host = host.encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise ValueError('nama domain tidak valid')
    try:
        ipaddress.ip_address(host)
        raise ValueError('alamat IP, bukan domain')
    except ValueError as e:
        if str(e).startswith('alamat IP'):
            raise
    if host == 'localhost' or host.endswith(_LOCAL):
        raise ValueError('host lokal')
    if host.startswith('www.'):
        host = host[4:]
    labels = host.split('.')
    if len(labels) < 2 or not all(_LABEL.match(x) for x in labels):
        raise ValueError('nama domain tidak valid')
    reg = _ext(host).top_domain_under_public_suffix
    if not reg:
        raise ValueError('bukan domain publik')
    return host, reg


def reg_of(host):
    return _ext(host).top_domain_under_public_suffix or host


_icann = tldextract.TLDExtract(suffix_list_urls=())


def icann_reg(host):
    """Domain terdaftar di registrar (abc.pages.dev -> pages.dev), untuk RDAP/WHOIS."""
    return _icann(host).top_domain_under_public_suffix or host
