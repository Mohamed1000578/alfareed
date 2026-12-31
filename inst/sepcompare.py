# -*- coding: utf-8 -*-
"""مقارنة فصل الصوت بين نسختين: نفس الملف، ومقاييس موضوعية مرجعية.

المرجع معروف لأن الخلطة مُصنّعة: مسار صوتي (٤٤٠+٨٨٠ هرتز مع تضميد) ومسار
موسيقى (١١٠+١٦٥+٢٢٠ هرتز و٦ و٨ كيلوهرتز) — النطاقات منفصلة، فالتسريب مقيس.
"""
import json
import os
import subprocess
import sys
import wave

import numpy as np

SR = 44100
DUR = 20.0

def log(*a):
    try:
        print(*a, flush=True)
    except Exception:
        print(' '.join(str(x) for x in a).encode('ascii', 'replace').decode('ascii'), flush=True)

def ffmpeg_of(root):
    best, size = None, 0
    for dirpath, _d, files in os.walk(root):
        for f in files:
            if f.lower().endswith('.exe'):
                p = os.path.join(dirpath, f)
                try:
                    s = os.path.getsize(p)
                except OSError:
                    continue
                if s > size:
                    best, size = p, s
    return best

def write_wav(path, x):
    """x: float [-1,1] shape (n,) -> stereo 16-bit wav"""
    y = np.clip(x, -1, 1)
    data = (y * 32767).astype('<i2')
    stereo = np.repeat(data[:, None], 2, axis=1)
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())

def make_sources(dst):
    n = int(SR * DUR)
    t = np.arange(n) / SR
    trem = 0.6 + 0.4 * np.sin(2 * np.pi * 4.0 * t)          # تضميد ٤ هرتز
    vocal = (0.55 * np.sin(2 * np.pi * 440 * t) +
             0.30 * np.sin(2 * np.pi * 880 * t) +
             0.15 * np.sin(2 * np.pi * 1320 * t)) * trem
    music = (0.35 * np.sin(2 * np.pi * 110 * t) +
             0.25 * np.sin(2 * np.pi * 165 * t) +
             0.20 * np.sin(2 * np.pi * 220 * t) +
             0.12 * np.sin(2 * np.pi * 6000 * t) +
             0.08 * np.sin(2 * np.pi * 8000 * t))
    vocal = vocal / np.max(np.abs(vocal)) * 0.5
    music = music / np.max(np.abs(music)) * 0.5
    mix = vocal + music
    mix = mix / np.max(np.abs(mix)) * 0.9
    os.makedirs(dst, exist_ok=True)
    p = {}
    for name, sig in (('vocal', vocal), ('music', music), ('mix', mix)):
        p[name] = os.path.join(dst, name + '.wav')
        write_wav(p[name], sig)
    return p

def decode(ff, path):
    r = subprocess.run([ff, '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1',
                        '-ar', str(SR), '-'], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError('decode failed %s: %s' % (path, r.stderr[-300:]))
    return np.frombuffer(r.stdout, dtype='<f4').astype(np.float64)

def db(x):
    return 20 * np.log10(max(float(x), 1e-12))

def bands(x):
    if len(x) == 0:
        return {}
    win = np.hanning(len(x))
    spec = np.abs(np.fft.rfft(x * win)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    tot = spec.sum() + 1e-20
    out = {}
    for name, lo, hi in (('vocal', 300, 3000), ('low', 0, 300), ('high', 4000, SR / 2)):
        m = (freqs >= lo) & (freqs < hi)
        out[name] = float(spec[m].sum() / tot)
    return out

def corr(a, b):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    a = a - a.mean()
    b = b - b.mean()
    d = np.sqrt((a * a).sum() * (b * b).sum()) + 1e-20
    return float((a * b).sum() / d)

def best_lag(a, b, maxlag=4000):
    """إزاحة العينات التي تعطي أعلى ارتباط بين الإشارتين."""
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    size = 1 << int(np.ceil(np.log2(2 * n)))
    fa = np.fft.rfft(a, size)
    fb = np.fft.rfft(b, size)
    xc = np.fft.irfft(fa * np.conj(fb), size)
    lags = np.concatenate([np.arange(0, maxlag + 1), np.arange(-maxlag, 0)])
    vals = np.concatenate([xc[:maxlag + 1], xc[-maxlag:]])
    i = int(np.argmax(vals))
    denom = np.sqrt((a * a).sum() * (b * b).sum()) + 1e-20
    return int(lags[i]), float(vals[i] / denom)

def sdr(est, ref):
    """SDR بعد معايرة أفضل مقياس، وSIR: طاقة التقدير في اتجاه المرجع التاني."""
    n = min(len(est), len(ref))
    e, r = est[:n], ref[:n]
    al = float((e * r).sum() / ((r * r).sum() + 1e-20))
    proj = al * r
    sdr_v = 10 * np.log10((proj * proj).sum() / (((e - proj) ** 2).sum() + 1e-20) + 1e-20)
    return float(sdr_v)

def phase_sep(root, tag, work, ff):
    src = make_sources(os.path.join(work, 'sources'))
    files = {}
    for fmt in ('mp3', 'wav', 'm4a'):
        p = os.path.join(work, 'mix.' + fmt)
        if not os.path.isfile(p):
            args = [ff, '-y', '-v', 'error', '-i', src['mix']]
            if fmt == 'mp3':
                args += ['-b:a', '192k']
            elif fmt == 'm4a':
                args += ['-c:a', 'aac', '-b:a', '192k']
            args += [p]
            subprocess.run(args, check=True, capture_output=True)
        files[fmt] = p
        log('sample %s: %d bytes' % (fmt, os.path.getsize(p)))
    py = os.path.join(root, 'python', 'python.exe')
    sep = os.path.join(root, 'septest.py')
    for fmt, path in files.items():
        out = os.path.join(work, 'out-%s-%s' % (tag, fmt))
        os.makedirs(out, exist_ok=True)
        log('=== separate %s %s ===' % (tag, fmt))
        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        r = subprocess.run([py, sep, root, path, out, 'fast'],
                           capture_output=True, text=True, encoding='utf-8',
                           errors='replace', env=env)
        log('  rc=%s' % r.returncode)
        for line in (r.stdout or '').splitlines():
            log('  | ' + line)
        for line in (r.stderr or '').splitlines()[-15:]:
            log('  ! ' + line)
        got = []
        for dirpath, _d, fs in os.walk(out):
            for f in fs:
                if f.lower().endswith(('.wav', '.flac', '.mp3', '.m4a')):
                    got.append(os.path.join(dirpath, f))
        log('  outputs = %d' % len(got))
        for g in got:
            log('    %s (%d bytes)' % (os.path.basename(g), os.path.getsize(g)))


def phase_analyze(work, ff):
    src = make_sources(os.path.join(work, 'sources'))
    refs = {k: decode(ff, v) for k, v in src.items()}
    results = []
    for tag in ('new', 'old'):
        for fmt in ('mp3', 'wav', 'm4a'):
            out = os.path.join(work, 'out-%s-%s' % (tag, fmt))
            got = []
            for dirpath, _d, fs in os.walk(out):
                for f in fs:
                    if f.lower().endswith(('.wav', '.flac', '.mp3', '.m4a')):
                        got.append(os.path.join(dirpath, f))
            for g in sorted(got):
                x = decode(ff, g)
                rv, rm = corr(x, refs['vocal']), corr(x, refs['music'])
                stem = 'vocals' if rv > rm else 'music'
                b = bands(x)
                results.append(dict(build=tag, fmt=fmt, file=os.path.basename(g), stem=stem,
                    samples=int(len(x)), dur=round(len(x) / SR, 3),
                    rms_db=round(db(np.sqrt((x ** 2).mean())), 2),
                    peak_db=round(db(np.max(np.abs(x))), 2),
                    r_vocal=round(rv, 4), r_music=round(rm, 4),
                    band_vocal=round(b['vocal'], 4), band_low=round(b['low'], 4),
                    band_high=round(b['high'], 4),
                    sdr_vocals=round(sdr(x, refs['vocal']), 2),
                    sdr_music=round(sdr(x, refs['music']), 2), path=g))
    pairs = []
    for fmt in ('mp3', 'wav', 'm4a'):
        for stem in ('vocals', 'music'):
            a = [r for r in results if r['build'] == 'new' and r['fmt'] == fmt and r['stem'] == stem]
            b = [r for r in results if r['build'] == 'old' and r['fmt'] == fmt and r['stem'] == stem]
            if not a or not b:
                continue
            xa, xb = decode(ff, a[0]['path']), decode(ff, b[0]['path'])
            lag, cc = best_lag(xa, xb)
            pairs.append(dict(fmt=fmt, stem=stem, corr=round(cc, 4), lag_samples=lag,
                              len_new=len(xa), len_old=len(xb)))
    log('')
    log('=== TABLE ===')
    for r in results:
        log('%-4s %-4s %-6s n=%7d rms=%7.2f peak=%7.2f rv=%7.4f rm=%7.4f bv=%6.4f bl=%6.4f bh=%6.4f sdrv=%7.2f sdrm=%7.2f' % (
            r['build'], r['fmt'], r['stem'], r['samples'], r['rms_db'], r['peak_db'],
            r['r_vocal'], r['r_music'], r['band_vocal'], r['band_low'], r['band_high'],
            r['sdr_vocals'], r['sdr_music']))
    log('')
    log('=== NEW vs OLD ===')
    for p in pairs:
        log('%-4s %-6s corr=%.4f lag=%d len_new=%d len_old=%d' % (
            p['fmt'], p['stem'], p['corr'], p['lag_samples'], p['len_new'], p['len_old']))
    with open(os.path.join(work, 'sepcompare.json'), 'w', encoding='utf-8') as f:
        json.dump({'results': results, 'pairs': pairs}, f, ensure_ascii=False, indent=1)


def main():
    phase = sys.argv[1]
    work = sys.argv[2]
    os.makedirs(work, exist_ok=True)
    if phase == 'sep':
        root, tag = sys.argv[3], sys.argv[4]
        phase_sep(root, tag, work, ffmpeg_of(root))
    else:
        ff = ffmpeg_of(sys.argv[3])
        phase_analyze(work, ff)

if __name__ == '__main__':
    main()
