# -*- coding: utf-8 -*-
"""اختبار محرك تحويل الكتب المصوّرة على ويندوز من غير الواجهة.

بينزّل ملفات المحرك بنفس مسار البرنامج (تحقق حجم وبصمة)، ويحوّل عيّنة PDF،
ويطبع: كود الخروج، والزمن، ونص أول صفحة.
"""
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = os.environ.get('ALF_ROOT') or (sys.argv[1] if len(sys.argv) > 1 else '')
PDF = os.environ.get('OCR_PDF') or os.path.join(ROOT, 'ocr_sample.pdf')
OUT = os.environ.get('OCR_OUT') or os.path.join(ROOT, 'ocr-out')

sys.path.insert(0, ROOT)

_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

from alf import bookocr, download, models  # noqa: E402

print('ROOT =', ROOT)
print('engine exe =', bookocr.engine_exe(bookocr.ENGINE_EXE),
      os.path.isfile(bookocr.engine_exe(bookocr.ENGINE_EXE)))
print('catalog model =', models.OCR['model'])
print('catalog files =', [(f[0], f[1]) for f in models.OCR['files']])

miss = models.plan_missing('bookocr')
print('missing =', [m['name'] for m in miss])
if miss:
    t0 = time.time()
    download.fetch_all(miss, models.model_dir())
    print('download seconds = %.1f' % (time.time() - t0))

print('ocr_ready =', models.ocr_ready())
from alf import modelstore  # noqa: E402
for it in models.mark_store(models.ocr_items(), 'bookocr'):
    n = it.get('name')
    key = models.store_key(it)
    try:
        have = modelstore.have(key, it.get('size'), it.get('sha256'))
    except Exception as e:
        have = 'ERR %s' % e
    plain = models.plain_path(it)
    print('item', n, '| store_key', key, '| have', have, '| plain exists', os.path.isfile(plain))
    got = modelstore.materialize(key, os.path.splitext(n)[1] or '.bin')
    print('   materialize ->', got, os.path.getsize(got) if got and os.path.isfile(got) else 0)
model = models.ocr_file('model')
mmproj = models.ocr_file('mmproj')
print('model =', model, os.path.getsize(model) if model else 0)
print('mmproj =', mmproj, os.path.getsize(mmproj) if mmproj else 0)
if not model or not mmproj:
    print('MODEL NOT READY')
    log = os.path.join(os.environ.get('LOCALAPPDATA') or '', 'الفريد', 'alfareed.log')
    if os.path.isfile(log):
        print('--- app log tail ---')
        with open(log, encoding='utf-8', errors='replace') as f:
            for line in f.read().splitlines()[-30:]:
                print(line[:220])
    sys.exit(4)

print('PDF =', PDF, 'pages =', bookocr.page_total(PDF))
try:
    import pypdfium2
    print('pypdfium2 =', getattr(pypdfium2, 'V_PYPDFIUM2', 'ok'))
except Exception as e:
    print('pypdfium2 MISSING:', e)

os.makedirs(OUT, exist_ok=True)
prog = os.path.join(OUT, 'progress.jsonl')
open(prog, 'w').close()

job = {'input': PDF, 'output': OUT, 'pages': '', 'fmt': 'txt'}
t0 = time.time()
rc = bookocr.run(job, prog)
elapsed = time.time() - t0
print('RC =', rc)
print('SECONDS = %.1f' % elapsed)

print('--- progress ---')
try:
    with open(prog, encoding='utf-8') as f:
        for line in f:
            print(line.strip()[:160])
except Exception as e:
    print('no progress:', e)

txt = os.path.join(OUT, os.path.splitext(os.path.basename(PDF))[0] + '.txt')
print('--- output file ---', txt, os.path.isfile(txt))
if os.path.isfile(txt):
    body = open(txt, encoding='utf-8', errors='replace').read()
    print('chars =', len(body))
    print(body[:1500])
    arabic = sum(1 for ch in body if '\u0600' <= ch <= '\u06FF')
    print('arabic chars =', arabic)
    sys.exit(0 if (rc == 0 and arabic > 40) else 3)
sys.exit(2)
