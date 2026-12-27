"""Bukti -> item_code -> claims.json + dossier PDF + daftar link. Item diklaim hanya bila buktinya ada di dossier.
evidence_page diambil dari PDF hasil render (dicari judul bagian), lalu PDF dirender ulang sampai stabil."""
import datetime
import json
import re
from pathlib import Path

import ai
import db
import dossier
from norm import icann_reg

SECTIONS = ['sampul', 'claims', 'aktif', 'judol', 'klaster', 'bayar', 'iklan', 'metode', 'tindakan']
MANUAL = {'ACT_TICKET', 'ACT_ADUAN', 'ACT_ACK', 'ACT_AD', 'ACT_NXDOMAIN', 'LEGAL_INCONSISTENT', 'PAY_DOSSIER', 'ACT_MULTIRAIL', 'ACT_FULL'}
REF_REQUIRED = {'ACT_TICKET', 'ACT_ADUAN', 'ACT_ACK'}
CODES = {'EVID_BASIC', 'EVID_ACTIVE', 'EVID_KEYWORD', 'EVID_FINGERPRINT', 'LINK_ALT', 'KLASTER_SIG1', 'KLASTER_SIG2', 'KLASTER_3',
         'KLASTER_10', 'KLASTER_DOSSIER', 'LEGAL_CLAIM', 'LEGAL_INCONSISTENT', 'ADS_NETWORK', 'ADS_REDIRECT', 'ADS_AUDIT', 'ADS_STORE',
         'PAY_BANK', 'PAY_EWALLET', 'PAY_QRIS', 'PAY_VA', 'PAY_MAP', 'PAY_DOSSIER', 'ACT_TICKET', 'ACT_ADUAN', 'ACT_ACK', 'ACT_AD',
         'ACT_NXDOMAIN', 'ACT_BLOCK', 'ACT_MULTIRAIL', 'ACT_FULL'}


def items(ev):
    """(item_code, bagian, alasan) untuk tiap item yang buktinya ada. Penilaian akhir tetap milik panitia."""
    sp, m = ev['seed_page'], ev['members']
    if sp['label'] != 'judol' or sp['status'] >= 400:
        return []  # seed tidak terbukti aktif sebagai judol; jangan klaim turunannya
    kuat = [x for x in m if x['level'] == 'Kuat']
    sig = [x for x in m if x['level'] in ('Kuat', 'Sedang') and x['classes']]
    kw = sp['keywords']
    pays = ev['payments']
    types = {p['type'] for p in pays}
    out = []
    if ev.get('seed_shot'):
        out.append(('EVID_BASIC', 'aktif', f'HTTP {sp["status"]}, screenshot {sp["fetched_at"]}'))
    if sp['ip'] and (ev['ip'].get('asn') or ev['wayback']):
        out.append(('EVID_ACTIVE', 'aktif', f'IP {sp["ip"]}, {ev["ip"].get("asn")}, arsip {bool(ev["wayback"])}'))
    if ev.get('seed_shot') and len(kw['kata']) >= 2 and kw['transaksi']:
        out.append(('EVID_KEYWORD', 'judol', f'{len(kw["kata"])} kata kunci, {len(kw["transaksi"])} elemen transaksi'))
    if sp['fingerprint'] and (ev['rdap'].get('registrar') or ev['ip'].get('asn')):
        out.append(('EVID_FINGERPRINT', 'aktif', ', '.join(f'{k}' for k in sp['fingerprint'])))
    if any(p.get('shot') and len(p['mirrors']) >= 2 for p in ev['link_alt']):
        out.append(('LINK_ALT', 'klaster', f'{max(len(p["mirrors"]) for p in ev["link_alt"] if p.get("shot"))} mirror tertaut'))
    if sig and any(x.get('shot') for x in kuat):
        out.append(('KLASTER_SIG1', 'klaster', f'{sig[0]["host"]}: {", ".join(sig[0]["classes"])}'))
    if any(len(x['classes']) >= 2 and x.get('shot') for x in kuat):
        out.append(('KLASTER_SIG2', 'klaster', 'anggota Kuat dengan >= 2 kelas sinyal'))
    if len(kuat) >= 2 and any(x.get('shot') for x in kuat):  # seed + >= 2 domain lain = minimal 3 domain
        out.append(('KLASTER_3', 'klaster', f'{len(kuat) + 1} domain (termasuk seed), >= 2 kelas sinyal'))
    if len(kuat) >= 9 and all(x.get('shot') for x in kuat):
        out.append(('KLASTER_10', 'klaster', f'{len(kuat) + 1} domain terverifikasi'))
    # Dossier klaster butuh arsip per-domain dan timeline rotasi yang ditinjau manusia.
    if sp['legal'] and ev.get('seed_shot'):
        out.append(('LEGAL_CLAIM', 'judol', ', '.join(sp['legal'][:4])))
    ads = [a for a in sp['adnets'] if a not in ('Google Ads', 'DoubleClick')] or sp['adnets']
    if ads:
        out.append(('ADS_NETWORK', 'iklan', ', '.join(ads)))
    # Redirect domain biasa bukan bukti rantai iklan; klaim ini harus ditinjau manual.
    # ADS_AUDIT menuntut audit pelacak lengkap, bukan dua ID atau satu tautan afiliasi.
    if sp['apks'] or any(p.get('apks') for p in ev['pages']):
        out.append(('ADS_STORE', 'iklan', 'APK / Play Store teridentifikasi'))
    sources_with_shots = {p['url'] for p in ev['pages'] if p.get('shot') and p.get('payments')}
    if ev.get('seed_shot') and sp.get('payments'):
        sources_with_shots.add(sp['url'])
    for t, code in (('bank', 'PAY_BANK'), ('ewallet', 'PAY_EWALLET'), ('qris', 'PAY_QRIS'), ('va', 'PAY_VA')):
        if t in types and any(p['type'] == t and p['source'] in sources_with_shots for p in pays):
            out.append((code, 'bayar', ', '.join(f'{p["provider"]} {p["number"]}' for p in pays if p['type'] == t)[:120]))
    if sources_with_shots and len(types) >= 2 and (sp['min_depo'] or any(p.get('min_depo') for p in ev['pages'])) and (sp['jam'] or any(p.get('jam') for p in ev['pages'])):
        out.append(('PAY_MAP', 'bayar', 'instrumen + minimum + jam'))
    # ACT_BLOCK perlu bukti blokir yang dapat direproduksi dari jaringan Indonesia, bukan PTR DNS saja.
    return out


def manual_items(out):
    f = Path(out) / 'manual.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else []


def make_claims(ev, auto, manual, pages):
    claims = [{'item_code': c, 'evidence_page': pages[s]} for c, s, _ in auto]
    have = {c['item_code'] for c in claims}
    for x in manual:
        if x['item_code'] in CODES and x['item_code'] not in have:
            claims.append({k: v for k, v in {'item_code': x['item_code'], 'evidence_page': pages[x.get('section', 'tindakan')],
                                             'ref_id': x.get('ref_id')}.items() if v})
            have.add(x['item_code'])
    kuat = sorted({x['reg'] for x in ev['members'] if x['level'] == 'Kuat'})
    ai_calls = ev.get('ai_calls', 0)
    c = {
        'submission_id': f'HYDRA-{ev["run"]:05d}',
        'team': ev['meta'].get('team') or None,
        'seed_domain': ev['seed'],
        'category_claim': 'judol' if ev['seed_page']['label'] == 'judol' else 'tidak_yakin',
        'found_at': ev['found_at'],
        'claims': claims[:40],
        'cluster_claim': kuat[:200],
        'tools_used': ['Hydra (httpx, DoH dns.google)', 'urlscan.io', 'crt.sh', 'RDAP', 'Wayback Machine', 'Chrome headless', 'Bing (dork)'],
        'ai_used': [ai.CHANNEL] if ai_calls else None,
        'contact': ev['meta'].get('contact') or None,
    }
    out = {k: v for k, v in c.items() if v not in (None, [], '')}
    out.setdefault('claims', claims[:40])  # kunci wajib claims.json: jangan hilang saat daftar kosong
    return out


def validate(c, n_pages):
    """Aturan format /info resmi. Kosong = format siap; pemakaian AI opsional dan tidak diperiksa."""
    err = []
    if not re.fullmatch(r'(?!www\.)[a-z0-9.-]+\.[a-z0-9-]+', c.get('seed_domain', '')):
        err.append('seed_domain harus huruf kecil tanpa www/path/port')
    if c.get('category_claim') not in ('judol', 'penipuan', 'ilegal_lain', 'tidak_yakin'):
        err.append('category_claim tidak valid')
    try:
        t = datetime.datetime.fromisoformat(c['found_at'])
        if t.tzinfo is None:
            err.append('found_at tanpa zona waktu')
        elif datetime.datetime.now(datetime.timezone.utc) - t > datetime.timedelta(hours=24):
            err.append('found_at lebih dari 24 jam lalu: jalankan ulang sebelum submit')
    except (KeyError, ValueError):
        err.append('found_at bukan ISO 8601')
    cl = c.get('claims', [])
    if not 1 <= len(cl) <= 40:
        err.append(f'claims harus 1-40 item (ada {len(cl)})')
    codes = [x['item_code'] for x in cl]
    if len(codes) != len(set(codes)):
        err.append('item_code ganda')
    for x in cl:
        if not 1 <= x['evidence_page'] <= n_pages:
            err.append(f'{x["item_code"]}: evidence_page {x["evidence_page"]} di luar 1-{n_pages}')
        if x['item_code'] in REF_REQUIRED and not x.get('ref_id'):
            err.append(f'{x["item_code"]} butuh ref_id')
        if x['item_code'].startswith('DEEP_'):
            err.append('DEEP_* tidak diterima')
    if len(c.get('cluster_claim', [])) > 200:
        err.append('cluster_claim > 200')
    if len(json.dumps(c, ensure_ascii=False).encode()) > 64 * 1024:
        err.append('claims.json > 64 KB')
    return err


def validate_pdf_evidence(c, pdf):
    """Bukti screenshot harus benar-benar berada di halaman PDF yang dirujuk."""
    from pypdf import PdfReader

    pages = PdfReader(pdf).pages
    visual = {'EVID_BASIC', 'EVID_KEYWORD', 'LEGAL_CLAIM', 'LINK_ALT', 'KLASTER_SIG1', 'KLASTER_SIG2', 'KLASTER_3', 'KLASTER_10',
              'PAY_BANK', 'PAY_EWALLET', 'PAY_QRIS', 'PAY_VA', 'PAY_MAP'}
    return [f'{x["item_code"]}: screenshot bukti tidak ada pada halaman {x["evidence_page"]}'
            for x in c['claims'] if x['item_code'] in visual and
            (not 1 <= x['evidence_page'] <= len(pages) or
             not pages[x['evidence_page'] - 1].images or
             'Screenshot' not in (pages[x['evidence_page'] - 1].extract_text() or ''))]


def enrich(ev, con, rid, log):
    """Timeline, redirect, panggilan AI (ringkasan + draf laporan abuse). AI tidak menyentuh skor/level."""
    t = []
    for x in [m for m in ev['members'] if m['level'] == 'Kuat']:
        if x.get('rdap', {}).get('created') and icann_reg(x['reg']) == x['reg']:  # subdomain platform (pages.dev): tanggal milik platform
            t.append((x['rdap']['created'][:10], x['reg'], 'domain didaftarkan (RDAP)'))
        for s in x['signals']:
            if s.get('ref') and s.get('time'):
                t.append((s['time'][:10], x['host'], 'tercatat di urlscan'))
    if ev['rdap'].get('created') and icann_reg(ev['reg']) == ev['reg']:
        t.append((ev['rdap']['created'][:10], ev['reg'], 'seed didaftarkan (RDAP)'))
    for c in ev['discovery']['certs'][:15]:
        if c.get('not_before'):
            t.append((c['not_before'][:10], ', '.join(c['names'][:3]), 'sertifikat TLS terbit (crt.sh)'))
    for s in ev['discovery']['scans']:
        if s.get('time') and s['domain']:
            t.append((s['time'][:10], s['domain'], 'scan urlscan'))
    ev['timeline'] = sorted(set(t))[-60:]
    ev['redirects'] = [r for r in ev['seed_page']['chain']] + [
        {'url': s['value'], 'ref': s.get('ref')} for x in ev['members'] for s in x['signals'] if s['kind'] == 'redirect']
    ev['redirects'] = ev['redirects'][:20]

    brief = {
        'seed': ev['seed'], 'kata_kunci': ev['seed_page']['keywords'],
        'pembayaran': [{'type': p['type'], 'provider': p['provider']} for p in ev['payments']][:15],
        'tracker': ev['seed_page']['trackers'], 'iklan': ev['seed_page']['adnets'], 'legal': ev['seed_page']['legal'],
        'klaster': [{'domain': x['host'], 'level': x['level'], 'kelas': x['classes']} for x in ev['members'][:25]],
        'hosting': {'ip': ev['seed_page']['ip'], 'asn': ev['ip'].get('asn'), 'registrar': ev['rdap'].get('registrar')},
        'blokir_isp': ev['block'].get('blocked'),
    }
    data = json.dumps(brief, ensure_ascii=False)
    ev['ai_summary'] = ai.chat(con, rid, 'ringkasan', 'Tulis ringkasan temuan 4-6 kalimat untuk sampul dossier dari data JSON ini. '
                               'Sebut seed, bukti judol, instrumen pembayaran, ukuran klaster, dan infrastruktur. Data:\n' + data)
    ev['ai_report'] = ai.chat(con, rid, 'draf_abuse', 'Tulis draf email laporan abuse singkat (subjek + isi, maks 180 kata) ke penyedia hosting/registrar '
                              'untuk situs judi online ilegal di Indonesia berdasarkan data ini. Sertakan domain, IP, dan daftar bukti. Data:\n' + data, 500)
    ev['ai_text_check'] = ai.chat(con, rid, 'cek_teks', 'Dari kata kunci yang diekstrak dari situs, sebutkan dalam daftar pendek elemen '
                                  'perjudian (permainan, pasaran, RTP, bonus, deposit/WD). Jangan menyimpulkan skor. Data:\n' +
                                  json.dumps(ev['seed_page']['keywords'], ensure_ascii=False), 300)
    ev['ai_calls'] = con.execute("SELECT COUNT(*) FROM ledger WHERE run=? AND kind='ai'", (rid,)).fetchone()[0]
    if not ev['ai_calls']:
        failed = con.execute("SELECT detail FROM ledger WHERE run=? AND kind='ai_error' ORDER BY id DESC LIMIT 1", (rid,)).fetchone()
        status = json.loads(failed['detail']).get('status') if failed else None
        log(f'AI: Netra menolak panggilan (HTTP {status}); ai_used dikosongkan' if status else
            'AI: tidak ada panggilan Netra yang berhasil; ai_used dikosongkan')
    else:
        log(f'AI: {ev["ai_calls"]} panggilan Netra tercatat')


def build(out, con, rid, log=print):
    out = Path(out)
    ev = json.loads((out / 'evidence.json').read_text(encoding='utf-8'))
    if 'timeline' not in ev:
        enrich(ev, con, rid, log)
        (out / 'evidence.json').write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding='utf-8')
    ev['ai_rejected'] = con.execute("SELECT COUNT(*) FROM ledger WHERE run=? AND kind='ai_error' AND detail LIKE '%\"status\": 401%'", (rid,)).fetchone()[0]
    auto = items(ev)
    manual = manual_items(out)
    pages = {s: i + 1 for i, s in enumerate(SECTIONS)}  # tebakan awal: satu halaman per bagian
    claims = None
    for _ in range(8):
        claims = make_claims(ev, auto, manual, pages)
        found, n_pages = dossier.render(out, ev, claims, auto, manual)
        found = {s: found.get(s, 0) for s in SECTIONS}  # 0 = penanda hilang -> ditolak validate()
        if found == pages:
            break
        pages = found
    else:
        raise RuntimeError('nomor halaman PDF tidak stabil; claims.json lama tidak diubah')
    problems = validate(claims, n_pages) + validate_pdf_evidence(claims, out / 'dossier.pdf')
    (out / 'claims.json').write_text(json.dumps(claims, ensure_ascii=False, indent=2), encoding='utf-8')
    kuat = sorted({x['reg'] for x in ev['members'] if x['level'] == 'Kuat'})
    (out / 'links.txt').write_text('\n'.join([ev['seed'], *kuat]) + '\n', encoding='utf-8')
    db.log(con, rid, 'export', {'claims': len(claims['claims']), 'pages': n_pages, 'problems': problems})
    log(f'ekspor: {len(claims["claims"])} item, PDF {n_pages} halaman' + (f'; MASALAH: {problems}' if problems else '; validasi lolos'))
    return claims, problems


if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        sys.exit('python export.py <folder run>   (render ulang claims.json + dossier, mis. setelah menambah manual.json)')
    d = Path(sys.argv[1])
    con = db.connect()
    rid = json.loads((d / 'evidence.json').read_text(encoding='utf-8'))['run']
    build(d, con, rid)
