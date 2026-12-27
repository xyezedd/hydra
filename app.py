"""UI Hydra. Gunakan HYDRA_PASSWORD untuk mengaktifkan login pada deployment HTTPS."""
import base64
import hmac
import json
import os
import re
import secrets
import shutil
import threading
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.requests import Request
from fastapi.staticfiles import StaticFiles
from urllib.parse import quote

import db
import pipeline
from norm import normalize
from thresholds import PUBLIC_MODE

password = os.environ.get('HYDRA_PASSWORD')
if not password and os.environ.get('HYDRA_REQUIRE_AUTH') == '1':
    raise RuntimeError('HYDRA_PASSWORD wajib diisi pada deployment ini')
AUTH_HEADER = b'Basic ' + base64.b64encode(f'hydra:{password}'.encode()) if password else None

app = FastAPI(title='Hydra')
app.mount('/static', StaticFiles(directory=Path(__file__).parent / 'static'), name='static')
tpl = Jinja2Templates(directory=Path(__file__).parent / 'templates')
con = db.connect()
LIVE = set()  # run yang sedang dikerjakan atau antre di server ini; tidak boleh dihapus
ADMISSION = threading.Lock()
FILES = {'claims.json', 'dossier.pdf', 'links.txt', 'evidence.json', 'dossier.html'}


@app.middleware('http')
async def require_login(request: Request, call_next):
    if PUBLIC_MODE and request.url.path != '/healthz':
        if request.method == 'POST':
            if request.headers.get('sec-fetch-site') not in (None, 'same-origin', 'none'):
                return PlainTextResponse('Form harus dikirim dari Hydra', status_code=403)
            length = request.headers.get('content-length', '0')
            if not re.fullmatch(r'[0-9]{1,4}', length) or int(length) > 4096 or 'transfer-encoding' in request.headers:
                return PlainTextResponse('Form terlalu besar', status_code=413)
        saved = request.cookies.get('hydra_visitor', '')
        existing = re.fullmatch(r'[a-f0-9]{64}', saved)
        request.state.owner = saved if existing else secrets.token_hex(32)
        response = await call_next(request)
        if not request.url.path.startswith('/static/'):
            if not existing:
                response.set_cookie('hydra_visitor', request.state.owner, secure=True, httponly=True,
                                    samesite='lax', max_age=30 * 24 * 3600)
            response.headers['Cache-Control'] = 'no-store'
        return response
    if AUTH_HEADER and request.url.path != '/healthz':
        if not hmac.compare_digest(request.headers.get('authorization', '').encode(), AUTH_HEADER):
            return PlainTextResponse('Login diperlukan', status_code=401,
                                     headers={'WWW-Authenticate': 'Basic realm="Hydra"', 'Cache-Control': 'no-store'})
        if request.method == 'POST' and request.headers.get('sec-fetch-site') not in (None, 'same-origin', 'none'):
            return PlainTextResponse('Form harus dikirim dari Hydra', status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        return response
    return await call_next(request)


@app.get('/healthz', include_in_schema=False)
def health():
    return {'status': 'ok'}


def _evidence(r):
    p = Path(r['outdir'] or '') / 'evidence.json'
    return json.loads(p.read_text(encoding='utf-8')) if r['outdir'] and p.exists() else None


def _visible_run(request, rid):
    if PUBLIC_MODE:
        run = con.execute('''SELECT runs.* FROM runs JOIN public_runs ON run = runs.id
                             WHERE runs.id = ? AND owner = ?''', (rid, request.state.owner)).fetchone()
    else:
        run = con.execute('SELECT * FROM runs WHERE id = ?', (rid,)).fetchone()
    if not run:
        raise HTTPException(404)
    return run


@app.get('/', response_class=HTMLResponse)
def index(request: Request, error: str = '', gagal: str = ''):
    if PUBLIC_MODE:
        runs = con.execute('''SELECT runs.* FROM runs JOIN public_runs ON run = runs.id
                              WHERE owner = ? ORDER BY id DESC LIMIT 30''', (request.state.owner,)).fetchall()
    else:
        runs = con.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 30').fetchall()
    shots = {r['id'] for r in runs if r['outdir'] and (Path(r['outdir']) / 'shots' / f"{r['seed']}.jpg").exists()}
    counts = {}
    for r in runs:
        ev = _evidence(r)
        if ev and ev['members']:
            levels = [m['level'] for m in ev['members']]
            counts[r['id']] = {'total': len(levels), 'kuat': levels.count('Kuat'), 'sedang': levels.count('Sedang')}
    return tpl.TemplateResponse(request, 'index.html', {'runs': runs, 'error': error, 'gagal': gagal, 'public': PUBLIC_MODE, 'deletable': {r['id'] for r in runs} - LIVE, 'shots': shots, 'counts': counts})


@app.post('/run')
def start(seed: str = Form(...), request: Request = None):
    try:
        host, _ = normalize(seed)
    except ValueError as e:
        return RedirectResponse(f'/?error={quote(str(e))}', status_code=303)
    with ADMISSION:
        if PUBLIC_MODE:
            if LIVE:
                return RedirectResponse('/?gagal=Pemeriksaan%20sedang%20berjalan.%20Coba%20lagi%20nanti.#riwayat', status_code=303)
            if shutil.disk_usage(pipeline.OUT.parent).free < 96 * 1024 * 1024:
                return RedirectResponse('/?gagal=Penyimpanan%20Hydra%20hampir%20penuh.#riwayat', status_code=303)
            rid = db.new_public_run(con, host, request.state.owner)
            if rid is None:
                return RedirectResponse('/?gagal=Jatah%20pemeriksaan%20hari%20ini%20habis.#riwayat', status_code=303)
        else:
            rid = db.new_run(con, host)
        LIVE.add(rid)
        threading.Thread(target=_bg, args=(host, rid), daemon=True).start()
    return RedirectResponse(f'/run/{rid}', status_code=303)


def _bg(host, rid):
    try:
        pipeline.run(host, con=con, rid=rid)
    except Exception:
        pass  # sudah dicatat di runs.error oleh pipeline.run
    finally:
        LIVE.discard(rid)


@app.post('/run/{rid}/hapus')
def delete(request: Request, rid: int):
    # Server tanpa login: tolak form yang dikirim dari situs lain.
    if request.headers.get('sec-fetch-site', 'same-origin') not in ('same-origin', 'none'):
        raise HTTPException(403)
    r = _visible_run(request, rid)
    fail = lambda msg: RedirectResponse(f'/?gagal={quote(msg)}#riwayat', status_code=303)
    if rid in LIVE:
        return fail(f'Run #{rid} masih berjalan. Tunggu sampai selesai.')
    out = Path(r['outdir']).resolve() if r['outdir'] else None
    if out and out.parent == pipeline.OUT.resolve() and out.exists():  # hanya folder di data/runs
        try:
            shutil.rmtree(out)
        except OSError:
            return fail(f'Berkas run #{rid} sedang dibuka program lain. Tutup dulu, lalu hapus lagi.')
    db.delete_run(con, rid)
    return RedirectResponse('/#riwayat', status_code=303)


@app.get('/run/{rid}', response_class=HTMLResponse)
def show(request: Request, rid: int):
    r = _visible_run(request, rid)
    logs = [x['detail'] for x in con.execute("SELECT detail FROM ledger WHERE run=? AND kind IN ('log','error') ORDER BY id", (rid,))]
    ev, claims, problems = _evidence(r), None, []
    if r['outdir'] and (Path(r['outdir']) / 'claims.json').exists():
        claims = json.loads((Path(r['outdir']) / 'claims.json').read_text(encoding='utf-8'))
        x = con.execute("SELECT detail FROM ledger WHERE run=? AND kind='export' ORDER BY id DESC", (rid,)).fetchone()
        problems = json.loads(x['detail'])['problems'] if x else []
    done = r['stage'] in ('Selesai', 'Gagal')
    idx = pipeline.STAGES.index(r['stage']) if r['stage'] in pipeline.STAGES else (len(pipeline.STAGES) if r['stage'] == 'Selesai' else -1)
    if r['stage'] == 'Gagal':
        last = con.execute("SELECT detail FROM ledger WHERE run=? AND kind='stage' ORDER BY id DESC LIMIT 1", (rid,)).fetchone()
        idx = pipeline.STAGES.index(last['detail']) if last and last['detail'] in pipeline.STAGES else 0
    if not done and (db.now()[:10] != r['started'][:10]):
        problems.append('Run mungkin terputus saat server restart; jalankan seed ulang jika progres tidak bergerak.')
    return tpl.TemplateResponse(request, 'run.html', {'r': r, 'logs': logs, 'ev': ev, 'claims': claims, 'problems': problems,
                                                       'stages': pipeline.STAGES, 'idx': idx, 'done': done,
                                                       'progress': 100 if r['stage'] == 'Selesai' else max(2, round(100 * max(idx, 0) / len(pipeline.STAGES))) if r['stage'] in (*pipeline.STAGES, 'Gagal') else 0})


@app.get('/run/{rid}/file/{name}')
def file(request: Request, rid: int, name: str):
    r = _visible_run(request, rid)
    if name not in FILES or not r['outdir'] or not (Path(r['outdir']) / name).exists():
        raise HTTPException(404)
    return FileResponse(Path(r['outdir']) / name, filename=name)


@app.get('/run/{rid}/shot/{name}')
def shot(request: Request, rid: int, name: str):
    r = _visible_run(request, rid)
    if not r['outdir']:
        raise HTTPException(404)
    p = Path(r['outdir']) / 'shots' / Path(name).name
    if not p.exists() or p.suffix != '.jpg':
        raise HTTPException(404)
    return FileResponse(p)
