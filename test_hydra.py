"""Self-check tanpa framework: python test_hydra.py (offline, kecuali uji fetch yang ditandai)."""
import sys
from pathlib import Path

import db
from extract import extract, hamming
from norm import normalize
from rules import score

FX = Path(__file__).parent / 'fixtures'


def test_norm():
    assert normalize('https://WWW.TokoBudi.id/produk?x=1') == ('tokobudi.id', 'tokobudi.id')
    assert normalize('TokoBudi.id:8080/a') == ('tokobudi.id', 'tokobudi.id')
    assert normalize('http://shop.tokobudi.co.id/') == ('shop.tokobudi.co.id', 'tokobudi.co.id')
    assert normalize('abc.pages.dev') == ('abc.pages.dev', 'abc.pages.dev')
    assert normalize('bücher.id')[0] == 'xn--bcher-kva.id'
    for bad in ['', '127.0.0.1', 'http://[::1]/', 'localhost', 'user:pw@site.com', 'a' * 301, 'foo', 'x.local',
                'http://-bad-.com', 'site.com:99999', 'http://10.0.0.1/']:
        try:
            normalize(bad)
        except ValueError:
            continue
        raise AssertionError(f'harus ditolak: {bad!r}')


def test_db():
    con = db.connect(':memory:')
    for _ in range(2):
        db.upsert_host(con, *normalize('https://www.TokoBudi.id/a'), title='x')
    db.upsert_host(con, 'tokobudi.id', 'tokobudi.id', status=200)
    rows = con.execute('SELECT * FROM hosts').fetchall()
    assert len(rows) == 1 and rows[0]['title'] == 'x' and rows[0]['status'] == 200
    db.add_features(con, 'a.com', [('wa', '0812'), ('wa', '0812')])
    db.add_features(con, 'b.com', [('wa', '0812')])
    assert db.value_count(con, 'wa', '0812') == 2
    assert db.hosts_sharing(con, 'a.com', ['wa']) == [('b.com', 'wa', '0812')]


def test_fetch_guard():
    from fetch import FetchError, fetch, is_public
    assert not is_public('127.0.0.1') and not is_public('10.1.2.3') and not is_public('169.254.169.254') and is_public('8.8.8.8')
    for u in ['http://127.0.0.1/', 'http://localhost/', 'file:///etc/passwd', 'http://169.254.169.254/latest/',
              'http://user:secret@example.com/', 'https://example.com:8080/']:
        try:
            fetch(u)
        except (FetchError, ValueError):
            continue
        raise AssertionError(f'harus ditolak: {u}')


def test_extract_rules():
    j = extract((FX / 'judol.example.html').read_text(encoding='utf-8'), 'https://gacor88.example/')
    f = set(j['features'])
    assert ('bank', 'BCA:1234567890') in f and ('bank', 'BRI:012301000123501') in f, j['payments']
    assert ('ewallet', 'DANA:081234567890') in f and ('qris', 'QRIS:ID1023456789012') in f
    assert any(p['type'] == 'va' and p['prefix'] == '39010' for p in j['payments'])
    assert next(p for p in j['payments'] if p['number'] == '1234567890')['name'] == 'BUDI SANTOSO'
    assert ('wa', '081299998888') in f and ('tg', 'gacor88cs') in f
    assert {'tracker:GA:G-ABC12345XY', 'tracker:GTM:GTM-K9ZZ7Q', 'tracker:FBPIXEL:123456789012345',
            'tracker:ADSENSE:ca-pub-1234567890123456'} <= {f'{k}:{v}' for k, v in f}
    assert ('apk', 'apk:gacor88.apk') in f and ('assethost', 'cdn.gacor-static.net') in f
    assert 'Google AdSense' in j['adnets'] and 'Meta Pixel' in j['adnets']
    assert any('partner-hoki.net?reff=GCR88' == a for a in j['affiliates'])
    assert 'pagcor' in j['legal'] and j['favicon_url'] == 'https://gacor88.example/assets/img/fav.png'
    assert j['fingerprint']['generator'].startswith('WordPress')
    s, label, why = score(j['text'], j['title'])
    assert label == 'judol', (s, why)

    b = extract((FX / 'berita.example.html').read_text(encoding='utf-8'), 'https://news.example/')
    s, label, why = score(b['text'], b['title'])
    assert label != 'judol', (s, why)
    assert not any(k in ('bank', 'ewallet') for k, _ in b['features'])

    l = extract((FX / 'link-alternatif.example.html').read_text(encoding='utf-8'), 'https://gacor88.example/link-alternatif')
    assert {'gacor88a.com', 'gacor88b.net', 'gacor88-vip.org'} <= set(l['outbound'])
    sj = dict(f)['simdom']
    assert hamming(sj, sj) == 0


def test_fingerprint_improvements():
    from unittest.mock import patch
    from discover import _norm_text
    assert _norm_text(b'/* v1 */\n.btn{color:red}\n') == _norm_text(b'   .btn { color: red }   ')
    j = extract((FX / 'judol.example.html').read_text(encoding='utf-8'), 'https://gacor88.example/')
    assert ('generator', 'WordPress 6.4') in set(j['features'])
    assert j['apk_urls'] == ['https://gacor88.example/app/gacor88.apk']
    og = extract('<html><head><meta property="og:image" content="/img/og.png"></head><body>x</body></html>', 'https://og.example/')
    assert 'https://og.example/img/og.png' in og['assets']
    import pipeline
    r = {'final_url': 'https://spa.example/', 'ip': '8.8.8.8', 'headers': {}, 'html': '<html><body><div id="app"></div></body></html>'}
    dom = '<html><body><h1>Slot Gacor</h1><p>Deposit BCA 1234567890 a.n. BUDI SANTOSO</p></body></html>'
    with patch.object(pipeline, 'render', return_value=dom) as m:
        e = pipeline.analyze_r(r, print)
    assert e['rendered'] and r['html'] == dom and m.called
    body = ''.join(f'<p>kata unik {i}</p>' for i in range(60))
    big = {'final_url': 'https://big.example/', 'ip': '8.8.8.8', 'headers': {}, 'html': f'<html><body>{body}</body></html>'}
    with patch.object(pipeline, 'render', side_effect=AssertionError('tidak boleh dipanggil')) as m2:
        e2 = pipeline.analyze_r(big, print)
    assert not e2['rendered'] and not m2.called


def test_payment_name_signal():
    e = extract('<html><body>1234567890 a.n. SITI AMINAH (BCA)</body></html>', 'https://pay.example/')
    p = next(x for x in e['payments'] if x['type'] == 'bank')
    assert p['provider'] == 'BCA' and p['number'] == '1234567890' and p['name'] == 'SITI AMINAH'
    assert ('payname', 'SITI AMINAH') in set(e['features'])
    total, classes = __import__('cluster').link_score([{'kind': 'bank', 'value': 'BCA:1'}, {'kind': 'payname', 'value': 'SITI'}])
    assert total >= 7 and set(classes) >= {'payment', 'payname'}


def test_dork_discovery():
    from unittest.mock import Mock, patch
    import discover
    f = discover.Finder('seed.example')
    html = ('<a class="result__a" href="https://slot-gacor-ku.com/">a</a>'
            '<a class="result__a" href="https://duckduckgo.com/">b</a>'
            '<a class="result__a" href="https://bank-slot.net/deposit">c</a>')
    resp = Mock(status_code=200, text=html)
    with patch.object(discover, 'api', Mock(get=Mock(return_value=resp))):
        f.dorks({'payments': [{'number': '1234567890'}]})
    hosts = set(f.found)
    assert {'slot-gacor-ku.com', 'bank-slot.net'} <= hosts
    assert 'duckduckgo.com' not in hosts
    assert f.found['slot-gacor-ku.com'][0]['kind'] == 'dork'


def test_patterns_use_payname():
    from unittest.mock import Mock, patch
    import discover
    f = discover.Finder('seed.example')
    f.info['brand'] = 'SlotsJago'
    with patch.object(discover, 'doh', Mock(side_effect=lambda d, t='A': d.lower().startswith(('slotsjago', 'ptmajujaya')))):
        f.patterns({'payments': [{'name': 'PT MAJU JAYA'}]})
    hosts = {h.lower() for h in f.found}
    assert any(h.startswith('slotsjago') for h in hosts)
    assert any(h.startswith('ptmajujaya') for h in hosts)  # nama pemilik rekening jadi sumber pola


def test_dork_fallback_and_payname():
    from unittest.mock import Mock, patch
    import discover
    f = discover.Finder('seed.example')
    f.info['brand'] = 'SlotsJago'
    calls = []

    def get(url, **kw):
        calls.append(url)
        bing = 'bing' in url
        return Mock(status_code=503 if bing else 200, text='' if bing else '<a href="https://slotjago-ku.com/">x</a>')

    with patch.object(discover, 'api', Mock(get=get)), patch.object(discover, 'time', Mock(sleep=Mock())):
        f.dorks({'payments': [{'number': '1234567890', 'name': 'PT MAJU JAYA'}]})
    assert 'slotjago-ku.com' in f.found
    assert any('bing' in u for u in calls) and any('mojeek' in u for u in calls)  # Bing 503 -> Mojeek
    assert any('PT MAJU JAYA' in v['value'] for v in f.found['slotjago-ku.com'])


def test_exa_discovery():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import Mock, patch
    import discover
    resp = Mock(status_code=200)
    resp.json.return_value = {'results': [{'url': 'https://slot-serupa.com/'}, {'url': 'https://google.com/x'}]}
    post = Mock(return_value=resp)

    def cari(seed, ext):
        f = discover.Finder(seed)
        f.info['brand'] = 'SlotsJago'
        f.exa(ext)
        return f.found
    with TemporaryDirectory() as d, patch.object(discover, 'EXA_FILE', Path(d) / 'exa.json'), \
            patch.object(discover, 'api', Mock(post=post)), patch.object(discover, 'time', Mock(sleep=Mock())), \
            patch.object(discover, 'exa_key', return_value='exa-uji') as key:
        ext = {'payments': [{'name': 'PT MAJU JAYA'}]}
        found = cari('seed.example', ext)
        assert found['slot-serupa.com'][0]['src'] == 'Exa' and 'google.com' not in found  # google.com disaring DORK_SKIP
        assert post.call_count == 2  # batas per run
        assert 'slot-serupa.com' in cari('seed.example', ext) and post.call_count == 2  # seed sama: dari simpanan
        assert 'slot-serupa.com' in cari('bukan.example', {'label': 'bukan'}) and post.call_count == 3  # Exa tetap jalan untuk seed non-judol
        with patch.object(discover.T, 'EXA_MONTH', 3):  # merek sama sudah tersimpan, sisa jatah 1
            cari('dua.example', ext)
            cari('tiga.example', ext)
        assert post.call_count == 3
        key.return_value = None  # tanpa key: sumber dilewati diam-diam
        assert not cari('x.example', {}) and post.call_count == 3


def test_retrain_hook():
    from unittest.mock import patch
    import pipeline
    msgs = []
    with patch('ml.train') as tr, patch('pool.collect'):
        pipeline.retrain(None, 10, msgs.append)
    assert tr.called and msgs[-1] == 'ML dilatih ulang dari kolam'
    msgs.clear()
    with patch('ml.train', side_effect=SystemExit('data kurang')), patch('pool.collect'):
        pipeline.retrain(None, 11, msgs.append)
    assert 'dilewati' in msgs[-1] and 'data kurang' in msgs[-1]


def test_cluster_correlation():
    import cluster
    signal = [{'kind': 'favicon', 'value': 'hash'}, {'kind': 'assethost', 'value': 'cdn.same.example'}]
    total, classes = cluster.link_score(signal)
    assert total >= 7 and classes == ['favicon']
    assert cluster.level(total, classes, True, True) == 'Sedang'


def test_export_validation():
    import datetime
    import export
    from ai import CHANNEL
    c = {'seed_domain': 'tokobudi.id', 'category_claim': 'judol',
         'found_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'ai_used': [CHANNEL], 'claims': [{'item_code': 'EVID_BASIC', 'evidence_page': 3}]}
    assert export.validate(c, 3) == []
    c.pop('ai_used')
    assert export.validate(c, 3) == []  # AI opsional
    c['ai_used'] = [CHANNEL]
    c['claims'][0]['evidence_page'] = 4
    assert any('evidence_page' in x for x in export.validate(c, 3))


def test_no_claims_for_non_judol_seed():
    import datetime
    import export
    e = {'seed_page': {'label': 'tidak_yakin', 'status': 200}, 'members': [], 'payments': []}
    assert export.items(e) == []
    e.update(run=8, seed='qq724vfh.com', meta={},
             found_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
    c = export.make_claims(e, [], [], {s: i + 1 for i, s in enumerate(export.SECTIONS)})
    assert c['claims'] == []  # kunci 'claims' tidak boleh hilang saat daftar kosong (KeyError: 'claims')
    assert any('claims' in x for x in export.validate(c, len(export.SECTIONS)))


def test_shared_connection_threads():
    from concurrent.futures import ThreadPoolExecutor
    con = db.connect(':memory:')
    ids = [db.new_run(con, f's{i}.id') for i in range(20)]
    get = lambda i: con.execute('SELECT seed FROM runs WHERE id=?', (ids[i % 20],)).fetchone()['seed'] == f's{i % 20}.id'
    with ThreadPoolExecutor(20) as pool:
        assert all(pool.map(get, range(20000)))


def test_screenshot_second_attempt():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    import fetch
    calls = []

    def chrome(args, timeout):
        calls.append(args)
        if len(calls) == 2:
            Path(next(a for a in args if a.startswith('--screenshot=')).split('=', 1)[1]).write_bytes(b'x')
    with TemporaryDirectory() as d, patch.object(fetch, 'chrome', chrome):
        assert fetch.screenshot('https://example.com/', '93.184.216.34', str(Path(d) / 'a.png'))
    assert len(calls) == 2 and '--timeout=15000' in calls[0] and '--virtual-time-budget=8000' in calls[1]


def test_hosted_ui_requires_login():
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    import app

    with patch.object(app, 'AUTH_HEADER', b'Basic aHlkcmE6dGVzdA=='), TestClient(app.app) as client:
        assert client.get('/healthz').status_code == 200
        assert client.get('/').status_code == 401
        assert client.get('/static/app.css').status_code == 401
        assert client.get('/run/1/file/dossier.pdf').status_code == 401
        assert client.post('/run', auth=('hydra', 'test'), headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
        response = client.get('/', auth=('hydra', 'test'))
        assert response.status_code == 200 and response.headers['Cache-Control'] == 'no-store'


def test_public_visitor_isolation():
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    import app

    con = db.connect(':memory:')
    with patch.object(app, 'PUBLIC_MODE', True), patch.object(app, 'con', con), \
            TestClient(app.app, base_url='https://example.test') as a, \
            TestClient(app.app, base_url='https://example.test') as b:
        assert a.get('/').status_code == 200
        assert b.get('/').status_code == 200
        own = db.new_public_run(con, 'example.com', a.cookies['hydra_visitor'])
        assert f'/run/{own}' in a.get('/').text
        assert f'/run/{own}' not in b.get('/').text
        for path in (f'/run/{own}', f'/run/{own}/file/dossier.pdf', f'/run/{own}/shot/home.jpg'):
            assert b.get(path).status_code == 404
        assert b.post(f'/run/{own}/hapus').status_code == 404
        assert a.post('/run', data={'seed': 'example.com'}, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
        for _ in range(4):
            assert db.new_public_run(con, 'example.org', b.cookies['hydra_visitor'])
        db.delete_run(con, own)
        assert db.new_public_run(con, 'example.net', a.cookies['hydra_visitor']) is None


def test_public_chrome_refuses_live_pages():
    from unittest.mock import patch
    import fetch

    with patch.object(fetch.T, 'PUBLIC_MODE', True), patch.object(fetch.subprocess, 'run') as launch:
        try:
            fetch.chrome(['--dump-dom', 'https://example.com/'])
        except fetch.FetchError:
            launch.assert_not_called()
        else:
            raise AssertionError('Chromium publik menerima halaman langsung')


def test_ui_defaults_and_progress():
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    import app
    with patch.object(app.threading, 'Thread') as thread, patch.object(app.db, 'new_run', return_value=124):
        r = app.start('example.com')
        assert r.status_code == 303 and r.headers['location'] == '/run/124'
        assert thread.call_args.kwargs['args'] == ('example.com', 124)  # tanpa identitas tim
    ev = {'seed': 's.id', 'seed_shot': None, 'members': [], 'payments': []}
    con = db.connect(':memory:')
    rid = db.new_run(con, 's.id')
    db.update_run(con, rid, stage='Selesai')
    with patch.object(app, 'con', con), patch.object(app, '_evidence', return_value=ev), TestClient(app.app) as client:
        r = client.get(f'/run/{rid}')
        assert r.status_code == 200 and 'class="stats"' in r.text and 'Tidak ada situs lain' in r.text
        home = client.get('/').text
        assert 'name="team"' not in home and 'name="contact"' not in home


def test_delete_run():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    import app
    con = db.connect(':memory:')
    with TemporaryDirectory() as d, patch.object(app, 'con', con), patch.object(app.pipeline, 'OUT', Path(d) / 'runs'):
        def make(folder):
            rid = db.new_run(con, 's.id')
            folder.mkdir(parents=True)
            db.update_run(con, rid, outdir=str(folder), stage='Selesai')
            db.log(con, rid, 'log', 'x')
            return rid
        a, b, luar = make(Path(d) / 'runs' / 'a'), make(Path(d) / 'runs' / 'b'), make(Path(d) / 'luar')
        client = TestClient(app.app, follow_redirects=False)
        assert client.post(f'/run/{a}/hapus', headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
        with patch.object(app, 'LIVE', {a}):
            assert 'gagal=' in client.post(f'/run/{a}/hapus').headers['location']
            assert f'/run/{a}/hapus' not in client.get('/').text and f'/run/{b}/hapus' in client.get('/').text
        assert (Path(d) / 'runs' / 'a').exists()
        assert client.post(f'/run/{a}/hapus').status_code == 303 and client.post(f'/run/{luar}/hapus').status_code == 303
        assert not (Path(d) / 'runs' / 'a').exists() and (Path(d) / 'runs' / 'b').exists() and (Path(d) / 'luar').exists()
        assert [r['id'] for r in con.execute('SELECT id FROM runs')] == [b]
        assert [r['run'] for r in con.execute('SELECT run FROM ledger')] == [b]
        assert client.post(f'/run/{a}/hapus').status_code == 404


def test_claim_screenshots_on_referenced_pages():
    import json
    import export
    run = Path(__file__).parent / 'data' / 'runs' / '4-dudazeus.com'
    if run.exists():
        claims = json.loads((run / 'claims.json').read_text(encoding='utf-8'))
        assert not export.validate_pdf_evidence(claims, run / 'dossier.pdf')
        page = next(x['evidence_page'] for x in claims['claims'] if x['item_code'] == 'KLASTER_SIG2')
        broken = {**claims, 'claims': [{'item_code': 'KLASTER_SIG2', 'evidence_page': page + 1}]}
        assert export.validate_pdf_evidence(broken, run / 'dossier.pdf')


def test_rejected_ai_not_claimed():
    import json
    from pypdf import PdfReader
    run = Path(__file__).parent / 'data' / 'runs' / '5-jasino.com'
    if run.exists():
        claims = json.loads((run / 'claims.json').read_text(encoding='utf-8'))
        assert 'ai_used' not in claims
        pdf = PdfReader(run / 'dossier.pdf')
        assert 'HTTP 401' in ' '.join(page.extract_text() or '' for page in pdf.pages)
        assert '"ai_used"' not in (pdf.pages[1].extract_text() or '')


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    if '--offline' in sys.argv:
        tests = [t for t in tests if t.__name__ != 'test_fetch_guard']
    for t in tests:
        t()
        print('ok', t.__name__)
