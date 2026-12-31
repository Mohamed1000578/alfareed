# -*- coding: utf-8 -*-
"""فحص دخان لكل مسار صوتي بعد البناء: استيراد، librosa، إعادة تعيين المعدل،
تحويل بصيغة، وفصل حقيقي."""
import os
import subprocess
import sys
import wave

import numpy as np

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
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

ok = []
bad = []

def check(name, fn):
    try:
        detail = fn()
        ok.append(name)
        print('OK   %-28s %s' % (name, detail or ''), flush=True)
    except Exception as e:
        bad.append((name, '%s: %s' % (type(e).__name__, e)))
        print('FAIL %-28s %s: %s' % (name, type(e).__name__, str(e)[:200]), flush=True)

def t_librosa():
    import librosa
    return 'librosa ' + librosa.__version__

def t_librosa_load():
    import librosa
    wav = os.path.join(WORK, 't.wav')
    n = 44100 * 2
    t = np.arange(n) / 44100.0
    sig = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype('<i2')
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(sig.tobytes())
    y, sr = librosa.load(wav, sr=None, mono=True)
    return 'samples=%d sr=%d' % (len(y), sr)

def t_pymss_librosa_loader():
    from pymss import audio_io
    wav = os.path.join(WORK, 't.wav')
    y, sr = audio_io._load_audio_librosa(wav, sr=None, mono=True)
    return 'samples=%d sr=%d' % (len(y), sr)

def t_opus_resample():
    from pymss.plugins import codecs
    x = np.random.RandomState(0).randn(2, 44100).astype(np.float32) * 0.1
    y, sr = codecs._resample_opus(x, 44100)
    return 'shape=%s sr=%d' % (str(y.shape), sr)

def t_ffmpeg_convert():
    from alf import paths
    ff = paths.ffmpeg_path()
    src = os.path.join(WORK, 't.wav')
    out = os.path.join(WORK, 'conv.mp3')
    r = subprocess.run([ff, '-y', '-v', 'error', '-i', src, '-b:a', '192k', out],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-200:])
    return '%d bytes' % os.path.getsize(out)

def t_separation():
    from alf import engine, models
    ff = None
    from alf import paths
    ff = paths.ffmpeg_path()
    mix = os.path.join(WORK, 'mix.wav')
    subprocess.run([ff, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=20',
                    '-f', 'lavfi', '-i', 'sine=frequency=660:duration=20',
                    '-filter_complex', '[0:a][1:a]amix=inputs=2', '-ac', '2', '-ar', '44100', mix],
                   check=True, capture_output=True)
    out = os.path.join(WORK, 'sep')
    os.makedirs(out, exist_ok=True)
    job = engine.Separation('fast', mix, out, model='leap_voc', extra={})
    job.start()
    import time
    t0 = time.time()
    while job.running and time.time() - t0 < 900:
        time.sleep(1)
    files = job.result_files() or []
    if not files:
        raise RuntimeError('no output files after %.0f s' % (time.time() - t0))
    return '%d files in %.0f s' % (len(files), time.time() - t0)

for name, fn in (('import librosa', t_librosa), ('librosa.load', t_librosa_load),
                 ('pymss librosa loader', t_pymss_librosa_loader),
                 ('opus resample', t_opus_resample),
                 ('ffmpeg convert', t_ffmpeg_convert),
                 ('separation', t_separation)):
    check(name, fn)

print('\npassed: %d | failed: %d' % (len(ok), len(bad)))
for n, e in bad:
    print('  FAILED %s -> %s' % (n, e))
sys.exit(1 if bad else 0)
