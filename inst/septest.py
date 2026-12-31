# -*- coding: utf-8 -*-
"""يفصل ملف صوت بنفس مسار البرنامج الفعلي ويطبع الزمن والنواتج والبصمات."""
import hashlib
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = sys.argv[1]
SRC = sys.argv[2]
OUT = sys.argv[3]
TOOL = sys.argv[4] if len(sys.argv) > 4 else 'fast'

sys.path.insert(0, ROOT)
_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

from alf import engine, logs, models  # noqa: E402

print('ROOT =', ROOT)
print('SRC =', SRC, os.path.getsize(SRC) if os.path.isfile(SRC) else 'MISSING')
try:
    from alf import paths
    fp = paths.ffmpeg_path()
    print('ffmpeg =', fp, os.path.isfile(fp))
    print('ytdlp  =', paths.ytdlp_path(), os.path.isfile(paths.ytdlp_path()))
except Exception as e:
    print('paths error', e)

miss = models.plan_missing(TOOL)
print('missing models:', [m['name'] for m in miss])

os.makedirs(OUT, exist_ok=True)
t0 = time.time()
job = engine.Separation(TOOL, SRC, OUT, model='leap_voc', extra={})
job.start()
last = 0
while job.running:
    time.sleep(1.0)
    el = int(time.time() - t0)
    if el - last >= 10:
        last = el
        print('  ... %d s' % el)
elapsed = time.time() - t0
print('SECONDS = %.1f' % elapsed)
print('finished =', job.finished)
files = []
try:
    files = list(job.result_files() or [])
except Exception as e:
    print('result_files error', e)
print('files =', len(files))
for f in files:
    p = str(f)
    try:
        h = hashlib.sha256(open(p, 'rb').read()).hexdigest()[:16]
        sz = os.path.getsize(p)
    except Exception as e:
        h, sz = 'ERR', 0
    print('  %s | %d bytes | %s' % (os.path.basename(p), sz, h))
log = os.path.join(os.environ.get('LOCALAPPDATA') or '', 'الفريد', 'alfareed.log')
if os.path.isfile(log):
    print('--- log tail ---')
    lines = open(log, encoding='utf-8', errors='replace').read().splitlines()
    for line in lines[-25:]:
        print(line[:200])
