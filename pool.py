"""Kolam: kumpulkan domain judol (+ciri) ke DB, terpisah dari alur seed. Juga mengumpulkan data negatif untuk ml.py.
Positif: urlscan task.tags:judol + judul khas judol (label dari pemindai lain = noisy, cek manual sebagian).
Negatif: berita/edukasi tentang judi online (Bing News RSS) = sumber salah-deteksi terbesar, plus situs umum .go.id/.ac.id.
CLI: python pool.py [--pos 200] [--neg 120]"""
import html
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import db
import thresholds as T
from discover import Urlscan, hash_assets, ignored
from extract import extract
from fetch import FetchError, api, fetch
from norm import normalize, reg_of
from rules import score

POS_Q = ['task.tags:judol', 'page.title:"slot gacor"', 'page.title:"link alternatif"', 'page.title:togel', 'page.title:"bandar togel"',
         'page.title:"situs slot"', 'page.title:maxwin', 'page.title:"rtp live"']
NEG_NEWS = ['judi online', 'judol', 'situs judi diblokir', 'satgas judi online', 'bahaya judi online', 'slot online ditangkap',
            'rekening judi online diblokir', 'komdigi judi online']
NEG_Q = ['page.language:id AND page.domain:(go.id OR ac.id OR sch.id)', 'page.domain:(kompas.com OR detik.com OR tempo.co OR antaranews.com)']


def urlscan_domains(us, queries, limit):
    """Satu domain unik per hasil; berhenti di limit. Satu halaman (100) per query sudah cukup luas lewat banyak query."""
    seen = {}
    for q in queries:
        for x in (us.search(q) or {}).get('results', []):
            d = x['page'].get('domain')
            if d and d not in seen:
                seen[d] = x['page'].get('url')
        if len(seen) >= limit:
            break
    return list(seen.items())[:limit]


def news_urls(limit):
    out = []
    for q in NEG_NEWS:
        try:
            r = api.get('https://www.bing.com/news/search', params={'q': q, 'format': 'rss', 'cc': 'id', 'setlang': 'id'})
        except Exception:
            continue
        for l in re.findall(r'<link>([^<]+)</link>', r.text):
            u = parse_qs(urlsplit(html.unescape(l)).query).get('url', [None])[0]
            if u and u not in out:
                out.append(u)
    return out[:limit]


def ingest(con, url, label_src, host=None):
    """Ambil satu halaman, simpan teks + ciri + label kebenaran. Tidak melempar error."""
    try:
        h, _ = normalize(host or url)
        r = fetch(url)
    except (FetchError, ValueError) as e:
        return host or url, f'gagal: {e}'[:80]
    e = extract(r['html'], r['final_url'], r['headers'])
    if len(e['text']) < 200:
        return h, 'teks kosong'
    s, label, reasons = score(e['text'], e['title'])
    feats = set(e['features']) | {('ip', r['ip'])}
    if label_src.startswith('urlscan'):
        feats |= {(k, v) for k, v, _ in hash_assets(e, 3)}
    db.upsert_host(con, h, reg_of(h), source='kolam', status=r['status'], ip=r['ip'], title=e['title'], relevan=s, label=label,
                   reasons=reasons, fetched_at=r['fetched_at'], final_url=r['final_url'], text=e['text'][:20000], label_src=label_src)
    db.add_features(con, h, sorted(feats))
    return h, label


def collect(con, n_pos=200, n_neg=120, log=print):
    us = Urlscan(budget=60)
    have = {r[0] for r in con.execute('SELECT host FROM hosts WHERE label_src IS NOT NULL')}
    pos = [(d, u) for d, u in urlscan_domains(us, POS_Q, n_pos * 2) if d not in have and not ignored(d)][:n_pos]
    log(f'positif: {len(pos)} domain baru dari urlscan')
    neg = [(None, u) for u in news_urls(n_neg)]
    for d, u in urlscan_domains(us, NEG_Q, n_neg):
        if d not in have:
            neg.append((d, u))
    neg = neg[:n_neg * 2]
    log(f'negatif: {len(neg)} halaman (berita + situs umum)')
    jobs = [(u, 'urlscan:judol', d) for d, u in pos] + [(u, 'neg:berita' if d is None else 'neg:umum', d) for d, u in neg]
    done = {}
    with ThreadPoolExecutor(T.WORKERS) as pool:
        for _, res in pool.map(lambda j: ingest(con, *j), jobs):
            done[res.split(':')[0]] = done.get(res.split(':')[0], 0) + 1
    log(f'hasil ingest: {done}')
    return done


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d: int(a[a.index(k) + 1]) if k in a else d
    collect(db.connect(), opt('--pos', 200), opt('--neg', 120))
