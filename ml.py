"""ML di belakang antarmuka rules.score. TF-IDF + Logistic Regression pada teks halaman, dan n-gram karakter pada nama domain.
Model hanya dipakai bila terbukti lebih baik dari aturan di data uji (data/ml.json -> active). Hanya memberi probabilitas.
Latih: python ml.py train   (butuh data dari pool.py)"""
import json
import sys
from functools import lru_cache
from pathlib import Path

import rules

DATA = Path(__file__).parent / 'data'


@lru_cache
def _models():
    meta = DATA / 'ml.json'
    if not meta.exists():
        return None
    m = json.loads(meta.read_text(encoding='utf-8'))
    if not m.get('active'):
        return None
    import joblib
    return joblib.load(DATA / 'ml_text.joblib'), joblib.load(DATA / 'ml_domain.joblib')


def score(text, title=''):
    s, label, reasons = rules.score(text, title)
    m = _models()
    if not m or label == 'lemah':  # gerbang transaksi tetap dari aturan
        return s, label, reasons
    p = float(m[0].predict_proba([f'{title} {text}'[:20000]])[0][1])
    label = 'judol' if p >= 0.5 else 'tidak_yakin' if p >= 0.35 else 'bukan'
    return s, label, reasons + [f'ML p(judol)={p:.2f}']


def domain_prob(host):
    """Filter awal kandidat dari nama domain saja (0.5 bila model belum aktif)."""
    m = _models()
    return float(m[1].predict_proba([host])[0][1]) if m else 0.5


def train(con):
    import joblib
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline

    rows = con.execute("SELECT host, title, text, label_src FROM hosts WHERE label_src IS NOT NULL AND text IS NOT NULL AND length(text) > 200").fetchall()
    X = [f'{r["title"] or ""} {r["text"]}' for r in rows]
    y = [1 if r['label_src'].startswith(('urlscan:judol', 'manual:judol')) else 0 for r in rows]
    hosts = [r['host'] for r in rows]
    kind = [r['label_src'] for r in rows]
    if len(set(y)) < 2 or min(y.count(0), y.count(1)) < 15:
        raise SystemExit(f'data kurang: {y.count(1)} positif, {y.count(0)} negatif (butuh >= 15 masing-masing; jalankan pool.py)')
    Xtr, Xte, ytr, yte, htr, hte, ktr, kte = train_test_split(X, y, hosts, kind, test_size=0.3, random_state=7, stratify=y)
    text_m = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=50000, sublinear_tf=True),
                           LogisticRegression(max_iter=2000, class_weight='balanced')).fit(Xtr, ytr)
    dom_m = make_pipeline(TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4)),
                          LogisticRegression(max_iter=2000, class_weight='balanced')).fit(htr, ytr)
    p_ml = [int(p >= 0.6) for p in text_m.predict_proba(Xte)[:, 1]]
    p_rules = [int(rules.score(x)[1] == 'judol') for x in Xte]
    news = [i for i, k in enumerate(kte) if k == 'neg:berita']
    fp = lambda pred: sum(pred[i] for i in news)
    res = {
        'n_train': len(Xtr), 'n_test': len(Xte), 'pos': y.count(1), 'neg': y.count(0),
        'acc_rules': round(accuracy_score(yte, p_rules), 3), 'acc_ml': round(accuracy_score(yte, p_ml), 3),
        'f1_rules': round(f1_score(yte, p_rules), 3), 'f1_ml': round(f1_score(yte, p_ml), 3),
        'berita_uji': len(news), 'fp_berita_rules': fp(p_rules), 'fp_berita_ml': fp(p_ml),
        'acc_domain': round(accuracy_score(yte, dom_m.predict(hte)), 3),
    }
    res['active'] = res['f1_ml'] > res['f1_rules'] and res['fp_berita_ml'] <= res['fp_berita_rules']
    DATA.mkdir(exist_ok=True)
    joblib.dump(text_m, DATA / 'ml_text.joblib')
    joblib.dump(dom_m, DATA / 'ml_domain.joblib')
    (DATA / 'ml.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    _models.cache_clear()
    return res


if __name__ == '__main__':
    if sys.argv[1:2] == ['train']:
        import db
        print(json.dumps(train(db.connect()), indent=1))
    else:
        sys.exit(__doc__)
