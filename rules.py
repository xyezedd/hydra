"""Detektor judol berbasis aturan. Antarmuka: score(text, title) -> (skor_relevan, label, alasan).
ml.py memakai antarmuka yang sama."""
import re
from functools import lru_cache
from pathlib import Path

import yaml

import thresholds as T


@lru_cache
def words():
    return yaml.safe_load((Path(__file__).parent / 'words.yaml').read_text(encoding='utf-8'))


def _hits(lst, text):
    return sorted({w for w in lst if re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', text)})


def score(text, title=''):
    w = words()
    low = f'{title} {title} {text}'.lower()[:200_000]  # judul dihitung dua kali
    kuat, trans, neg = _hits(w['kuat'], low), _hits(w['transaksi'], low), _hits(w['negatif'], low)
    s = len(kuat) * 1.0 + min(len(trans), 4) * 0.75 - len(neg) * 1.0
    if re.search(r'\brtp\b[^\n]{0,20}\d{2,3}(?:[.,]\d+)?\s*%', low):
        s += 1.5
        kuat.append('RTP %')
    reasons = [f'kata kuat: {", ".join(kuat[:8])}' if kuat else 'tanpa kata kuat',
               f'elemen transaksi: {", ".join(trans[:6])}' if trans else 'tanpa elemen transaksi']
    if neg:
        reasons.append(f'kata negatif (berita/edukasi): {", ".join(neg[:6])}')
    if not trans:
        label = 'lemah'
    elif s >= T.RELEVAN_MIN:
        label = 'judol'
    elif s >= T.RELEVAN_MIN / 2:
        label = 'tidak_yakin'
    else:
        label = 'bukan'
    return round(s, 2), label, reasons


def keywords(text):
    """Elemen judol untuk dossier (EVID_KEYWORD)."""
    low = text.lower()
    w = words()
    rtp = sorted(set(re.findall(r'rtp[^\n%]{0,30}?\d{2,3}(?:[.,]\d+)?\s*%', low)))[:8]
    pasaran = sorted(set(re.findall(r'\b(hongkong|hk|singapore|sgp|sydney|sdy|macau|cambodia|taiwan|china|japan)\s*(?:pools|lotto)?\b', low)))[:10]
    return {'kata': _hits(w['kuat'], low), 'transaksi': _hits(w['transaksi'], low), 'rtp': rtp,
            'pasaran': pasaran if 'togel' in low or 'toto' in low or 'pasaran' in low else []}
