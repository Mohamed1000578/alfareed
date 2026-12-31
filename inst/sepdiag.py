# -*- coding: utf-8 -*-
"""تشخيص: نفس النسخة، ملفين مختلفين، وسجل البرنامج كامل من أول التشغيل."""
import os
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = sys.argv[1]
WORK = sys.argv[2]
os.makedirs(WORK, exist_ok=True)
sys.path.insert(0, ROOT)
_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()
from alf import paths  # noqa: E402
ff = paths.ffmpeg_path()
log = os.path.join(os.environ.get('LOCALAPPDATA') or '', 'الفريد', 'alfareed.log')

sine = os.path.join(WORK, 'sine.wav')
synth = os.path.join(WORK, 'synth.wav')
subprocess.run([ff, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=20',
                '-f', 'lavfi', '-i', 'sine=frequency=660:duration=20',
                '-filter_complex', '[0:a][1:a]amix=inputs=2', '-ac', '2', '-ar', '44100', sine],
               check=True, capture_output=True)
subprocess.run([ff, '-y', '-v', 'error', '-i', sine, '-c:a', 'pcm_s16le', synth],
               check=True, capture_output=True)
files = {'sine': sine, 'synth': synth}
for tag, src in files.items():
    out = os.path.join(WORK, 'out-' + tag)
    os.makedirs(out, exist_ok=True)
    before = 0
    if os.path.isfile(log):
        before = len(open(log, encoding='utf-8', errors='replace').read().splitlines())
    print('=== %s (%d bytes) ===' % (tag, os.path.getsize(src)), flush=True)
    env = dict(os.environ)
    env.pop('PYTHONIOENCODING', None)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'septest.py'), ROOT, src, out, 'fast'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)
    for line in (r.stdout or '').splitlines():
        print('  | ' + line.encode('ascii', 'replace').decode('ascii'), flush=True)
    for line in (r.stderr or '').splitlines()[-10:]:
        print('  ! ' + line, flush=True)
    print('  --- full log since job start ---', flush=True)
    if os.path.isfile(log):
        lines = open(log, encoding='utf-8', errors='replace').read().splitlines()
        for line in lines[before:]:
            print('  L ' + line[:300].encode('ascii', 'replace').decode('ascii'), flush=True)
