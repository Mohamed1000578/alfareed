# -*- coding: utf-8 -*-
"""اختبار محرك تحويل الكتب المصوّرة على ويندوز من غير الواجهة.

يشغّل التحويل على عيّنة PDF، ويطبع: كود الخروج، والزمن، ونص أول صفحة.
المحرك والملفات تُقرأ من مجلد الاختبار، لا من المخزن المشفّر.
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
OCR_DIR = os.environ.get('OCR_DIR') or os.path.join(ROOT, 'ocr-models')
OUT = os.environ.get('OCR_OUT') or os.path.join(ROOT, 'ocr-out')

sys.path.insert(0, ROOT)

# البرنامج بيحمّل وحداته من كتلة الكود المشفّرة، فبنركّب نفس المستورد هنا
_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

from alf import bookocr, models  # noqa: E402

models.ocr_ready = lambda: True


def _ocr_file(which):
    return os.path.join(OCR_DIR, bookocr.OCR_FILES[which])


models.ocr_file = _ocr_file

os.makedirs(OUT, exist_ok=True)
prog = os.path.join(OUT, 'progress.jsonl')
open(prog, 'w').close()

print('ROOT =', ROOT)
print('PDF =', PDF, 'pages =', bookocr.page_total(PDF))
print('engine exe =', bookocr.engine_exe('llama-server.exe'),
      os.path.isfile(bookocr.engine_exe('llama-server.exe')))
print('model =', _ocr_file('model'), os.path.getsize(_ocr_file('model')))
print('mmproj =', _ocr_file('mmproj'), os.path.getsize(_ocr_file('mmproj')))
try:
    import pypdfium2
    print('pypdfium2 =', getattr(pypdfium2, 'V_PYPDFIUM2', 'ok'))
except Exception as e:
    print('pypdfium2 MISSING:', e)

job = {'input': PDF, 'output': OUT, 'pages': '', 'engine': 'accurate', 'fmt': 'txt'}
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
sys.exit(4)
