"""Tautkan host ke inti klaster. Aturan: Kuat = skor_tautan >= KUAT dan >= 2 kelas sinyal non-lemah;
sinyal lemah (IP/NS/ASN) tidak pernah berdiri sendiri; host gagal gerbang relevansi = Lemah."""
import thresholds as T
from extract import hamming

SIM = {'simdom': T.SIMHASH_MAX, 'simtext': T.SIMHASH_MAX, 'phash': T.PHASH_MAX}
EXACT = [k for k in T.WEIGHTS if k not in SIM]
DISTINCTIVE = {'payment', 'payname', 'contact', 'tracker', 'asset', 'favicon', 'apk', 'redirect', 'link'}


def shared(a, b):
    """Sinyal bersama antara dua host. a/b: dict kind -> set(value)."""
    out = []
    for k in EXACT:
        for v in sorted(a.get(k, set()) & b.get(k, set())):
            out.append({'kind': k, 'value': v})
    for k, mx in SIM.items():
        for x in a.get(k, ()):
            for y in b.get(k, ()):
                d = hamming(x, y)
                if d <= mx:
                    out.append({'kind': k, 'value': f'jarak {d}'})
    return out


def link_score(signals):
    """Bobot dihitung sekali per jenis; kelas lemah tidak dihitung sebagai kelas bukti."""
    kinds = {s['kind'] for s in signals if s['kind'] in T.WEIGHTS}
    total = sum(T.WEIGHTS[k][0] for k in kinds)
    classes = sorted({T.WEIGHTS[k][1] for k in kinds} - T.WEAK_CLASSES)
    return round(total, 2), classes


def level(tautan, classes, gate_ok, alive):
    if not classes:
        return 'Lemah'
    if not alive:
        return 'Tidak yakin' if tautan >= T.SEDANG else 'Lemah'
    if not gate_ok:
        return 'Lemah'
    if tautan >= T.KUAT and len(classes) >= 2 and DISTINCTIVE.intersection(classes):
        return 'Kuat'
    if tautan >= T.SEDANG:
        return 'Sedang'
    return 'Lemah'


def build(seed, nodes):
    """nodes: host -> {'feats': {kind:set}, 'via': [..], 'gate': bool, 'alive': bool, 'reg': str}.
    'via' = sinyal penemuan (link/hash/nama/SAN/redirect) yang sudah terverifikasi terhadap seed.
    Mengembalikan daftar host dengan skor, kelas, level, alasan; inti = seed + host Kuat (BFS)."""
    core, result = {seed}, {}
    changed = True
    while changed:
        changed = False
        for h, n in nodes.items():
            if h == seed or (h in result and result[h]['level'] == 'Kuat'):
                continue
            best = None
            for c in core:
                sig = shared(n['feats'], nodes[c]['feats'])
                sig += [{'kind': v['kind'], 'value': v.get('value', ''), 'ref': v.get('ref'), 'time': v.get('time')} for v in n.get('via', [])
                        if v['kind'] in T.WEIGHTS and v.get('to', seed) == c]
                tautan, classes = link_score(sig)
                if not best or (tautan, len(classes)) > (best['tautan'], len(best['classes'])):
                    best = {'host': h, 'reg': n['reg'], 'to': c, 'signals': sig, 'tautan': tautan, 'classes': classes}
            best['level'] = level(best['tautan'], best['classes'], n['gate'], n['alive'])
            result[h] = best
            if best['level'] == 'Kuat':
                core.add(h)
                changed = True
    return sorted(result.values(), key=lambda r: ('Kuat Sedang Tidak yakin Lemah'.split(' ').index(r['level'].split()[0]), -r['tautan']))


def dedup(rows, seed_reg):
    """Satu baris per eTLD+1 (level terbaik). Subdomain domain yang sama tidak dihitung sebagai domain baru."""
    out = {}
    for r in rows:
        if r['reg'] == seed_reg:
            continue
        cur = out.get(r['reg'])
        if not cur or (r['level'] == 'Kuat' and cur['level'] != 'Kuat') or r['tautan'] > cur['tautan'] and r['level'] == cur['level']:
            out[r['reg']] = r
    return list(out.values())


if __name__ == '__main__':
    f = lambda **kw: {k: set(v) for k, v in kw.items()}
    nodes = {
        'seed.com': {'feats': f(bank=['BCA:1'], tracker=['GA:G-1'], ip=['1.1.1.1']), 'gate': True, 'alive': True, 'reg': 'seed.com'},
        'a.com': {'feats': f(bank=['BCA:1'], tracker=['GA:G-1']), 'gate': True, 'alive': True, 'reg': 'a.com'},
        'b.com': {'feats': f(wa=['0812'], tracker=['GA:G-1']), 'gate': True, 'alive': True, 'reg': 'b.com'},
        'c.com': {'feats': f(ip=['1.1.1.1']), 'gate': True, 'alive': True, 'reg': 'c.com'},
        'd.com': {'feats': f(bank=['BCA:1']), 'via': [{'kind': 'favicon', 'value': 'x'}], 'gate': False, 'alive': True, 'reg': 'd.com'},
        'e.com': {'feats': f(wa=['0812'], favicon=['h']), 'gate': True, 'alive': True, 'reg': 'e.com'},
    }
    nodes['b.com']['feats']['favicon'] = {'h'}
    r = {x['host']: x for x in build('seed.com', nodes)}
    assert r['a.com']['level'] == 'Kuat' and r['a.com']['classes'] == ['payment', 'tracker']
    assert r['b.com']['level'] == 'Sedang'          # satu kelas (tracker) saja
    assert r['c.com']['level'] == 'Lemah'           # IP saja tidak boleh berdiri sendiri
    assert r['d.com']['level'] == 'Lemah'           # gagal gerbang relevansi
    assert r['e.com']['level'] == 'Lemah' and not r['e.com']['classes']  # mirip b.com, tapi b bukan inti
    print('ok cluster')
