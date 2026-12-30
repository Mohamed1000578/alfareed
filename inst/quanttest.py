# -*- coding: utf-8 -*-
"""مقارنة تكميمات Nuqta: الحجم والزمن وCER/WER مقابل أعلى تكميم.

يشغّل نفس صفحات الاختبار على كل تكميم، ويحسب المسافة التحريرية على الحروف
والكلمات، بالتشكيل وبدونه، مقابل نص أعلى تكميم.
"""
import json
import os
import sys
import time

ROOT = os.environ.get('ALF_ROOT') or ''
PDF = os.environ.get('OCR_PDF') or os.path.join(ROOT, 'ocr_sample.pdf')
OCR_DIR = os.environ.get('OCR_DIR') or os.path.join(ROOT, 'ocr-models')
OUT = os.environ.get('OCR_OUT') or os.path.join(ROOT, 'quant-out')
REF = os.environ.get('QUANT_REF') or 'Q8_0'
QUANTS = (os.environ.get('QUANTS') or 'Q8_0,Q6_K,Q5_K_M,Q4_K_M,IQ4_XS,Q3_K_M').split(',')

sys.path.insert(0, ROOT)
from alf import bookocr, models  # noqa: E402

os.makedirs(OUT, exist_ok=True)


def lev(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def strip_tashkeel(t):
    return ''.join(ch for ch in t if not ('\u064b' <= ch <= '\u065f' or ch == '\u0670'))


def norm(t, tashkeel=True):
    s = ' '.join(str(t or '').split())
    if not tashkeel:
        s = strip_tashkeel(s)
        s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
        s = s.replace('ى', 'ي').replace('ة', 'ه')
    return s


def cer(ref, hyp, tashkeel=True):
    a, b = norm(ref, tashkeel), norm(hyp, tashkeel)
    return 100.0 * lev(a, b) / max(1, len(a))


def wer(ref, hyp, tashkeel=True):
    a, b = norm(ref, tashkeel).split(), norm(hyp, tashkeel).split()
    return 100.0 * lev(a, b) / max(1, len(a))


rows = []
texts = {}
for q in QUANTS:
    q = q.strip()
    if not q:
        continue
    model = os.path.join(OCR_DIR, 'nuqta-%s.gguf' % q)
    if not os.path.isfile(model):
        print('SKIP %s: no file %s' % (q, model))
        continue
    size = os.path.getsize(model)
    models.ocr_ready = lambda: True

    # الموديل المتغيّر لكل تكميم، والرؤية ثابتة
    def _ocr_file(which, _m=model):
        return _m if which == 'model' else os.path.join(OCR_DIR, 'nuqta-mmproj.gguf')
    models.ocr_file = _ocr_file
    out_dir = os.path.join(OUT, q)
    os.makedirs(out_dir, exist_ok=True)
    prog = os.path.join(out_dir, 'progress.jsonl')
    open(prog, 'w').close()
    job = {'input': PDF, 'output': out_dir, 'pages': '', 'fmt': 'txt'}
    t0 = time.time()
    rc = bookocr.run(job, prog)
    secs = time.time() - t0
    txt_path = os.path.join(out_dir, os.path.splitext(os.path.basename(PDF))[0] + '.txt')
    body = ''
    if os.path.isfile(txt_path):
        body = open(txt_path, encoding='utf-8', errors='replace').read()
    texts[q] = body
    rows.append({'quant': q, 'bytes': size, 'mb': round(size / 1048576.0, 1),
                 'rc': rc, 'seconds': round(secs, 1), 'chars': len(body)})
    print('DONE %s rc=%s %.1fs %d chars %.1f MB' % (q, rc, secs, len(body), size / 1048576.0))

ref = texts.get(REF, '')
if not ref:
    print('NO REFERENCE TEXT for', REF)
    sys.exit(2)

print('\n=== TABLE ===')
print('quant\tMB\tseconds\tchars\tCER%\tCER(no tashkeel)%\tWER%')
for r in rows:
    body = texts.get(r['quant'], '')
    r['cer'] = round(cer(ref, body, True), 2)
    r['cer_plain'] = round(cer(ref, body, False), 2)
    r['wer'] = round(wer(ref, body, True), 2)
    print('%s\t%.1f\t%.1f\t%d\t%.2f\t%.2f\t%.2f'
          % (r['quant'], r['mb'], r['seconds'], r['chars'], r['cer'], r['cer_plain'], r['wer']))

with open(os.path.join(OUT, 'result.json'), 'w', encoding='utf-8') as f:
    json.dump({'reference': REF, 'rows': rows}, f, ensure_ascii=False, indent=1)
print('\nresult.json written')
