"""evidence.json -> dossier.html -> dossier.pdf (Chrome print, text layer asli). Nomor halaman tiap bagian dibaca
dari text layer PDF lewat penanda [S:nama], jadi evidence_page selalu cocok dengan PDF yang dikirim."""
import json
import math
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from pypdf import PdfReader

import thresholds as T
from fetch import print_pdf

env = Environment(loader=FileSystemLoader(Path(__file__).parent / 'templates'), autoescape=select_autoescape(['html']))
env.filters['tojson_pretty'] = lambda v: json.dumps(v, ensure_ascii=False, indent=2)
POINTS = {'EVID_BASIC': 1, 'EVID_ACTIVE': 1, 'EVID_KEYWORD': 1, 'EVID_FINGERPRINT': 1, 'LINK_ALT': 2, 'KLASTER_SIG1': 1, 'KLASTER_SIG2': 2,
          'KLASTER_3': 3, 'KLASTER_10': 3, 'KLASTER_DOSSIER': 3, 'LEGAL_CLAIM': 2, 'LEGAL_INCONSISTENT': 3, 'ADS_NETWORK': 3,
          'ADS_REDIRECT': 3, 'ADS_AUDIT': 3, 'ADS_STORE': 3, 'PAY_BANK': 8, 'PAY_EWALLET': 8, 'PAY_QRIS': 8, 'PAY_VA': 4, 'PAY_MAP': 4,
          'PAY_DOSSIER': 4, 'ACT_TICKET': 3, 'ACT_ADUAN': 3, 'ACT_ACK': 4, 'ACT_AD': 5, 'ACT_NXDOMAIN': 5, 'ACT_BLOCK': 5,
          'ACT_MULTIRAIL': 5, 'ACT_FULL': 5}


def graph(ev, w=760, h=420):
    """Peta jaringan sederhana: seed di tengah, anggota Kuat/Sedang melingkar, garis = sinyal."""
    ms = [m for m in ev['members'] if m['level'] in ('Kuat', 'Sedang')][:30]
    cx, cy, r = w / 2, h / 2, min(w, h) / 2 - 50
    pos = {ev['seed']: (cx, cy)}
    for i, m in enumerate(ms):
        a = 2 * math.pi * i / max(1, len(ms))
        pos[m['host']] = (cx + r * math.cos(a) * 1.5, cy + r * math.sin(a))
    edges = [(pos.get(m['to'], (cx, cy)), pos[m['host']], m['level'], ', '.join(m['classes'])) for m in ms]
    return {'w': w, 'h': h, 'nodes': [(hst, x, y, hst == ev['seed']) for hst, (x, y) in pos.items()], 'edges': edges}


def render(out, ev, claims, auto, manual):
    out = Path(out)
    html = env.get_template('dossier.html').render(ev=ev, claims=claims, auto=auto, manual=manual, points=POINTS, T=T, graph=graph(ev),
                                                    claims_json=json.dumps(claims, ensure_ascii=False, indent=2))
    (out / 'dossier.html').write_text(html, encoding='utf-8')
    print_pdf(out / 'dossier.html', out / 'dossier.pdf')
    reader = PdfReader(out / 'dossier.pdf')
    pages = {}
    for i, p in enumerate(reader.pages, 1):
        for m in re.findall(r'\[S:(\w+)\]', p.extract_text() or ''):
            pages.setdefault(m, i)
    size = (out / 'dossier.pdf').stat().st_size
    if size > 25 * 1024 * 1024:
        raise RuntimeError(f'dossier.pdf {size / 1e6:.1f} MB > 25 MB: kurangi SHOTS_MAX')
    return pages, len(reader.pages)
