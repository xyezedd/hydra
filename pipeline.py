"""Satu seed masuk, satu paket bukti keluar. Tahap: Recon -> Enum -> Fingerprint -> Fetch -> Cluster -> Report.
CLI: python pipeline.py <domain> [--team NAMA] [--contact EMAIL]"""
import hashlib
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ai
import cluster
import db
import export
import thresholds as T
import vision
from discover import PIVOT_PAGES, Finder, hash_assets, ignored, rdap, rdap_ip, wayback
from extract import extract
from fetch import FetchError, block_check, doh, fetch, fetch_site, render, screenshot
from ml import score
from norm import icann_reg, normalize, reg_of
from rules import keywords

STAGES = ['Recon', 'Enum', 'Fingerprint', 'Fetch', 'Cluster', 'Report']
RUN_LOCK = threading.Lock()  # satu run sekaligus (RAM 6 GB, satu browser headless)
OUT = Path(__file__).parent / 'data' / 'runs'
HDR_KEEP = ('server', 'date', 'content-type', 'cf-ray', 'x-powered-by', 'via', 'cache-control', 'location', 'set-cookie', 'x-cache', 'strict-transport-security')


def analyze(r):
    e = extract(r['html'], r['final_url'], r['headers'])
    e['url'], e['cert_san'] = r['final_url'], r.get('cert_san', [])
    # CDN/library umum (fonts.googleapis, ampproject, cdnjs...) bukan ciri operator
    e['features'] = [f for f in e['features'] if not (f[0] == 'assethost' and ignored(f[1]))]
    s, label, reasons = score(e['text'], e['title'])
    if label != 'judol' and len(e['text']) < 300:
        label = 'tidak_yakin'
        reasons.append('teks sangat sedikit (render JavaScript / cloaking?)')
    e.update(relevan=s, label=label, reasons=reasons)
    return e


def analyze_r(r, log):
    """analyze + fallback browser: HTML mentah tipis (situs JS-render/challenge) -> DOM hasil render Chrome."""
    e = analyze(r)
    e['rendered'] = False
    if T.PUBLIC_MODE or len(e['text']) >= 300:
        return e
    try:
        dom = render(r['final_url'], r['ip'])
    except (FetchError, ValueError) as ex:
        log(f'render browser {r["final_url"]} gagal: {ex}')
        return e
    r['html'] = dom
    r['bytes'] = len(dom)
    r['sha256'] = hashlib.sha256(dom.encode('utf-8')).hexdigest()
    e = analyze(r)
    e['rendered'] = True
    return e


def gate(e):
    return True if e['label'] == 'judol' else None if e['label'] == 'tidak_yakin' else False


def ns_pair(reg):
    ns = doh(reg, 'NS') or []
    return ','.join(sorted(n.lower() for n in ns)) if ns else None


def save_host(con, host, r, e, source, feats):
    db.upsert_host(con, host, reg_of(host), source=source, status=r['status'], ip=r['ip'], title=e['title'], relevan=e['relevan'],
                   label=e['label'], reasons=e['reasons'], fetched_at=r['fetched_at'], final_url=r['final_url'], text=e['text'][:20000])
    db.add_features(con, host, sorted(feats))


def retrain(con, rid, log):
    """Latih ulang ML dari kolam (pool.collect + ml.train); gagal = catat, jangan gagalkan run."""
    try:
        import ml
        import pool
        pool.collect(con, log=log)
        ml.train(con)
        log('ML dilatih ulang dari kolam')
    except SystemExit as ex:
        log(f'ML latih ulang dilewati: {ex}')
    except Exception as ex:
        log(f'ML latih ulang gagal: {type(ex).__name__}: {ex}')


def run(seed_text, team='', contact='', con=None, rid=None, outdir=None):
    con = con or db.connect()
    host, reg = normalize(seed_text)
    rid = rid or db.new_run(con, host)
    out = Path(outdir or OUT / f'{rid}-{host}')
    (out / 'shots').mkdir(parents=True, exist_ok=True)
    db.update_run(con, rid, outdir=str(out))

    def stage(name):
        db.update_run(con, rid, stage=name)
        db.log(con, rid, 'stage', name)

    def log(msg):
        db.log(con, rid, 'log', msg)
        print(f'[{rid}] {msg}', flush=True)

    with RUN_LOCK:
        try:
            ev = _run(con, rid, host, reg, out, stage, log)
            ev['meta'] = {'team': team, 'contact': contact}
            (out / 'evidence.json').write_text(json.dumps(ev, ensure_ascii=False, indent=1, default=list), encoding='utf-8')
            stage('Report')
            export.build(out, con, rid, log)
            db.update_run(con, rid, stage='Selesai', finished=db.now())
            if not T.PUBLIC_MODE and rid % 5 == 0:
                retrain(con, rid, log)  # ML ikut memuai dari kolam tiap 5 run
        except Exception as ex:
            db.update_run(con, rid, stage='Gagal', error=f'{type(ex).__name__}: {ex}'[:500], finished=db.now())
            db.log(con, rid, 'error', f'{type(ex).__name__}: {ex}')
            raise
    return rid, out


def _run(con, rid, host, reg, out, stage, log):
    # ---------- Recon: seed, DNS, blokir ISP, WHOIS/RDAP, arsip ----------
    stage('Recon')
    block = block_check(host)
    log(f'DNS publik {block["doh_ips"]}, resolver ISP {block["system_ips"]}' + (' -> DIBLOKIR ISP' if block['blocked'] else ''))
    r = fetch_site(host)
    seed = analyze_r(r, log)
    log(f'seed {r["status"]} {r["final_url"]} | {seed["title"][:80]} | relevan {seed["relevan"]} ({seed["label"]})')
    if seed['label'] == 'bukan':
        log('PERINGATAN: seed tidak terlihat seperti situs judol; hasil tetap disusun untuk diperiksa manual')
    pages = []
    picks = [l for l in seed['internal'] if PIVOT_PAGES.search(l['url'] + ' ' + l['text']) and l['url'].rstrip('/') != r['final_url'].rstrip('/')]
    for l in list({p['url']: p for p in picks}.values())[:T.SITE_PAGES]:
        try:
            pr = fetch(l['url'])
        except (FetchError, ValueError) as ex:
            log(f'halaman {l["url"]} gagal: {ex}')
            continue
        pe = analyze_r(pr, log)
        pe.update(status=pr['status'], ip=pr['ip'], fetched_at=pr['fetched_at'], link_text=l['text'])
        pages.append(pe)
    log(f'{len(pages)} halaman internal diambil (deposit/link alternatif/kontak)')
    who, ipi = rdap(reg), rdap_ip(r['ip'])
    ns = ns_pair(reg)
    log(f'RDAP: registrar {who.get("registrar")}, dibuat {who.get("created")}; IP {r["ip"]} {ipi.get("asn")}')
    arch = wayback(r['final_url'])
    log(f'arsip: {arch["url"] if arch else "gagal"}')

    seed_feats = set(seed['features'])
    for p in pages:
        seed_feats |= {f for f in p['features'] if f[0] not in ('simdom', 'simtext', 'phrase')}
    seed_feats |= {('ip', r['ip'])} | ({('ns', ns)} if ns else set()) | ({('asn', ipi['asn'])} if ipi.get('asn') else set())

    # ---------- Enum: link, urlscan, dork, exa, crt.sh, kolam, pola nama ----------
    stage('Enum')
    f = Finder(host, log)
    if reg_of(r['host']) != reg:
        f.add(r['host'], {'kind': 'redirect', 'value': f'{host} -> {r["host"]}', 'src': 'fetch'})
    f.links([seed, *pages])
    f.urlscan(seed)  # menyetel merek dulu; dorks & exa memakainya
    f.dorks(seed)
    if not T.PUBLIC_MODE:
        f.exa(seed)
    f.certs(r.get('cert_san', []))

    # ---------- Fingerprint: hash favicon/aset seed, pivot hash, kolam ----------
    stage('Fingerprint')
    hashed = f.hashes(seed)
    seed_feats |= set(hashed)
    save_host(con, host, r, seed, 'seed', seed_feats)
    if not T.PUBLIC_MODE:
        f.pool(con)
    f.patterns(seed)

    # ---------- Fetch: kandidat (BFS maks kedalaman 2) ----------
    stage('Fetch')
    nodes = {host: {'feats': _group(seed_feats), 'via': [], 'gate': True, 'alive': True, 'reg': reg, 'depth': 0,
                    'r': _slim(r), 'e': _slim_e(seed)}}
    common = {h['sha256'] for h in f.info['hashes'] if h['common']}
    errors = {}

    def probe(h):
        try:
            pr = fetch_site(h)
        except (FetchError, ValueError) as ex:
            return h, None, None, str(ex)[:120]
        pe = analyze_r(pr, log)
        fe = set(pe['features']) | {('ip', pr['ip'])}
        fe |= {(k, x) for k, x, _ in hash_assets(pe, 4) if x not in common}
        n = ns_pair(reg_of(h))
        if n:
            fe.add(('ns', n))
        return h, pr, pe, fe

    for depth in (1, 2):
        rank = lambda h: -sum(T.WEIGHTS.get(v['kind'], (0,))[0] for v in f.found[h])
        todo = sorted((h for h in f.found if h not in nodes and h not in errors), key=rank)
        todo = todo[:max(0, T.MAX_FETCH - len(nodes) - len(errors) + 1)]
        log(f'kedalaman {depth}: {len(todo)} dari {len(f.found)} kandidat diambil')
        with ThreadPoolExecutor(T.WORKERS) as pool:
            for h, pr, pe, fe in pool.map(probe, todo):
                if not pr:
                    errors[h] = pe
                    continue
                alive = pr['status'] < 400 and len(pe['text']) > 0
                via = list(f.found.get(h, []))
                fin = reg_of(pr['host'])
                for other, nd in nodes.items():
                    if fin == nd['reg'] and fin != reg_of(h):
                        via.append({'kind': 'redirect', 'value': f'{h} -> {pr["host"]}', 'src': 'fetch', 'to': other})
                save_host(con, h, pr, pe, 'kandidat', fe)
                nodes[h] = {'feats': _group(fe), 'via': via, 'gate': gate(pe), 'alive': alive, 'reg': reg_of(h), 'depth': depth,
                            'r': _slim(pr), 'e': _slim_e(pe)}
        if depth == 1:  # kedalaman 2: link keluar dari anggota Kuat
            n0 = len(f.found)
            for s in [x['host'] for x in cluster.build(host, nodes) if x['level'] == 'Kuat']:
                f.links([_ext_of(nodes[s])], to=s, quiet=True)
            log(f'link dari anggota Kuat: +{len(f.found) - n0} kandidat')
    log(f'{len(nodes) - 1} kandidat terambil, {len(errors)} gagal/mati')

    # ---------- Cluster: hash umum dibuang, pHash, 2 kelas sinyal ----------
    stage('Cluster')
    _drop_common_hashes(nodes, f, common, log)
    rows = cluster.build(host, nodes)
    shots = {}
    if not T.PUBLIC_MODE:
        for h in [host] + [x['host'] for x in rows]:  # semua level ikut difoto, situs 404/mati termasuk
            png = out / 'shots' / f'{h}.png'
            try:
                if screenshot(nodes[h]['r']['final_url'], nodes[h]['r']['ip'], str(png)):
                    nodes[h]['feats']['phash'] = {vision.phash(png)}
                    vision.to_jpeg(png, png.with_suffix('.jpg'), url=nodes[h]['r']['final_url'], captured_at=db.now())
                    png.unlink()
                    shots[h] = f'shots/{h}.jpg'
                else:
                    log(f'screenshot {h}: Chrome tidak menghasilkan berkas')
            except (FetchError, ValueError, OSError) as ex:
                log(f'screenshot {h} gagal: {ex}')
        for p in pages:  # semua halaman internal ikut difoto
            png = out / 'shots' / f'page-{len(shots)}.png'
            try:
                if screenshot(p['url'], p['ip'], str(png)):
                    vision.to_jpeg(png, png.with_suffix('.jpg'), url=p['url'], captured_at=db.now())
                    png.unlink()
                    shots[p['url']] = f'shots/{png.stem}.jpg'
                else:
                    log(f'screenshot halaman {p["url"]}: Chrome tidak menghasilkan berkas')
            except (FetchError, ValueError, OSError) as ex:
                log(f'screenshot halaman {p["url"]} gagal: {ex}')
    log(f'{len(shots)} screenshot')
    rows = cluster.build(host, nodes)
    members = cluster.dedup([x for x in rows if x['level'] in ('Kuat', 'Sedang', 'Tidak yakin')], reg)
    db.add_edges(con, rid, [(x['to'], x['host'], json.dumps(sorted({s['kind'] for s in x['signals']}))) for x in members])
    lv = {k: sum(1 for x in members if x['level'] == k) for k in ('Kuat', 'Sedang', 'Tidak yakin')}
    log(f'klaster: {lv["Kuat"]} Kuat, {lv["Sedang"]} Sedang, {lv["Tidak yakin"]} Tidak yakin (dedup eTLD+1)')

    for x in members:
        n = nodes[x['host']]
        x.update(title=n['e']['title'], status=n['r']['status'], ip=n['r']['ip'], label=n['e']['label'], relevan=n['e']['relevan'],
                 final_url=n['r']['final_url'], fetched_at=n['r']['fetched_at'], shot=shots.get(x['host']), depth=n['depth'],
                 payments=n['e']['payments'], san=n['r']['cert_san'][:10])
    for x in [m for m in members if m['level'] == 'Kuat'][:25]:
        x['rdap'] = rdap(x['reg'])

    mirrors_by_page = []
    member_hosts = {x['host'] for x in members if x['level'] in ('Kuat', 'Sedang')}
    for p in [seed, *pages]:
        mm = sorted(set(p['outbound']) & member_hosts)
        if mm:
            mirrors_by_page.append({'url': p['url'], 'title': p['title'], 'mirrors': mm, 'shot': shots.get(p['url'])})

    return {
        'run': rid, 'seed': host, 'reg': reg, 'found_at': r['fetched_at'],
        'http_only': T.PUBLIC_MODE,
        'seed_page': {**_slim(r), **{k: seed[k] for k in ('title', 'description', 'relevan', 'label', 'reasons', 'payments', 'trackers',
                                                       'adnets', 'affiliates', 'apks', 'legal', 'fingerprint', 'min_depo', 'jam', 'outbound',
                                                       'rendered')},
                      'keywords': keywords(seed['text'] + ' ' + ' '.join(p['text'][:20000] for p in pages)),
                      'text_sample': seed['text'][:1500]},
        'pages': [{k: p.get(k) for k in ('url', 'title', 'label', 'relevan', 'payments', 'min_depo', 'jam', 'apks', 'legal', 'link_text', 'fetched_at')}
                  | {'shot': shots.get(p['url']), 'outbound': p['outbound'][:40]} for p in pages],
        'payments': _merge_payments(seed, pages),
        'block': block, 'rdap': who, 'rdap_domain': icann_reg(reg), 'ip': ipi, 'ns': ns, 'wayback': arch,
        'discovery': {**f.info, 'candidates': len(f.found), 'fetched': len(nodes) - 1, 'errors': len(errors)},
        'members': members, 'link_alt': mirrors_by_page, 'shots': shots, 'seed_shot': shots.get(host),
        'seed_features': sorted(f'{k}:{v}' for k, v in seed_feats if k not in ('simdom', 'simtext')),
    }


def _group(feats):
    g = {}
    for k, v in feats:
        g.setdefault(k, set()).add(v)
    return g


def _slim(r):
    return {'url': r['url'], 'final_url': r['final_url'], 'host': r['host'], 'status': r['status'], 'ip': r['ip'], 'ips': r['ips'],
            'headers': {k: v[:200] for k, v in r['headers'].items() if k.lower() in HDR_KEEP}, 'chain': r['chain'],
            'cert_san': r['cert_san'], 'cert_issuer': r['cert_issuer'], 'cert_not_before': r['cert_not_before'], 'tls_error': r['tls_error'],
            'sha256': r['sha256'], 'bytes': r['bytes'], 'fetched_at': r['fetched_at']}


def _slim_e(e):
    return {k: e[k] for k in ('title', 'label', 'relevan', 'payments', 'outbound', 'assets', 'favicon_url', 'internal', 'host', 'url')}


def _ext_of(node):
    return {'outbound': node['e']['outbound'], 'assets': node['e']['assets'], 'host': node['e']['host'], 'url': node['e']['url']}


def _merge_payments(seed, pages):
    out, seen = [], set()
    for p in [seed, *pages]:
        for x in p['payments']:
            k = (x['type'], x['number'])
            if k not in seen:
                seen.add(k)
                out.append({**x, 'source': p['url']})
    return out


def _drop_common_hashes(nodes, f, known, log):
    """Hash yang dipakai bersama >= 2 node dicek ke urlscan; library umum (> HASH_COMMON scan) dibuang dari semua node."""
    count = {}
    for n in nodes.values():
        for k in ('asset', 'favicon'):
            for v in n['feats'].get(k, ()):
                count[v] = count.get(v, 0) + 1
    checked = {h['sha256']: h['common'] for h in f.info['hashes']}
    drop = set(known)
    for v, c in count.items():
        if c >= 2 and v not in checked:
            j = f.us.search(f'hash:{v}', size=1)
            checked[v] = (j or {}).get('total', 0) > T.HASH_COMMON
        if checked.get(v):
            drop.add(v)
    for n in nodes.values():
        for k in ('asset', 'favicon'):
            if k in n['feats']:
                n['feats'][k] -= drop
    if drop:
        log(f'{len(drop)} hash umum (library) dibuang dari penautan')


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    opt = lambda k: args[args.index(k) + 1] if k in args else ''
    rid, out = run(args[0], team=opt('--team'), contact=opt('--contact'))
    print(f'selesai: {out}')
