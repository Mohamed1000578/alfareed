# -*- coding: utf-8 -*-
"""مقارنة تكميمات Nuqta مستقلة عن البرنامج: حجم، زمن، CER/WER مقابل Q8.

تشغّل llama-server على لينكس بنفس الإعدادات اللي في الأداة (2.4 ميجابكسل،
حرارة صفر، top-k 1، البرومبت بالحرف)، وتقيس على نفس صفحات الاختبار.
"""
import base64
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request

BIN = os.environ.get('LLAMA_DIR', '/tmp/llama')
MODELS = os.environ.get('MODEL_DIR', '/tmp/models')
OUT = os.environ.get('OUT_DIR', '/tmp/out')
PDF = os.environ.get('OCR_PDF', 'inst/ocr_sample.pdf')
QUANTS = (os.environ.get('QUANTS') or 'Q8_0,Q6_K,Q5_K_M,Q4_K_M,IQ4_XS,Q3_K_M').split(',')
REF = os.environ.get('QUANT_REF') or 'Q8_0'
PROMPT = ('Transcribe the Arabic text in this image exactly as written. '
          'Include only the diacritics (tashkeel) that are visible in the image.')
TARGET_PIXELS = 2400000


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def req(url, data=None, timeout=600):
    r = urllib.request.Request(url, data=data, method='POST' if data else 'GET')
    if data:
        r.add_header('Content-Type', 'application/json')
    return urllib.request.urlopen(r, timeout=timeout)


def render_pages():
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(PDF)
    paths = []
    for i in range(len(doc)):
        page = doc[i]
        w, h = page.get_size()
        scale = max(1.0, min(4.0, (TARGET_PIXELS / max(1.0, w * h)) ** 0.5))
        img = page.render(scale=scale).to_pil().convert('RGB')
        p = os.path.join(OUT, 'page%d.jpg' % (i + 1))
        img.save(p, 'JPEG', quality=92)
        paths.append(p)
    return paths


def read_page(url, img_path):
    with open(img_path, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode('ascii')
    body = {'messages': [{'role': 'user', 'content': [
        {'type': 'text', 'text': PROMPT},
        {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}}]}],
        'temperature': 0.0, 'top_k': 1, 'repeat_penalty': 1.0,
        'max_tokens': 4096, 'stream': False}
    raw = req(url + '/v1/chat/completions', json.dumps(body).encode()).read().decode('utf-8', 'replace')
    obj = json.loads(raw)
    return str(obj['choices'][0]['message']['content'] or '')


def clean(t):
    t = re.sub(r'<think\b[^>]*>.*?</think\s*>', '', str(t or ''), flags=re.S | re.I)
    t = re.sub(r'<think\b[^>]*>.*\Z', '', t, flags=re.S | re.I)
    return ' '.join(t.split())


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


def plain(t):
    t = ''.join(ch for ch in t if not ('\u064b' <= ch <= '\u065f' or ch == '\u0670'))
    return (t.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
             .replace('ى', 'ي').replace('ة', 'ه'))


def cer(ref, hyp, tashkeel=True):
    a = ref if tashkeel else plain(ref)
    b = hyp if tashkeel else plain(hyp)
    return 100.0 * lev(a, b) / max(1, len(a))


def wer(ref, hyp, tashkeel=True):
    a = (ref if tashkeel else plain(ref)).split()
    b = (hyp if tashkeel else plain(hyp)).split()
    return 100.0 * lev(a, b) / max(1, len(a))


def start_server(model):
    port = free_port()
    url = 'http://127.0.0.1:%d' % port
    log = open(os.path.join(OUT, 'server-%s.log' % os.path.basename(model)), 'w')
    p = subprocess.Popen([os.path.join(BIN, 'llama-server'), '-m', model,
                          '--mmproj', os.path.join(MODELS, 'mmproj.gguf'),
                          '-c', '8192', '-t', str(os.cpu_count() or 2),
                          '--host', '127.0.0.1', '--port', str(port),
                          '--no-webui', '-ngl', '0'], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(600):
        if p.poll() is not None:
            raise RuntimeError('server died: ' + open(log.name).read()[-400:])
        try:
            with req(url + '/health', timeout=5) as r:
                if r.status == 200:
                    return p, url
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError('server not ready')


os.makedirs(OUT, exist_ok=True)
pages = render_pages()
print('pages:', pages, [os.path.getsize(p) for p in pages])

texts = {}
rows = []
for q in QUANTS:
    q = q.strip()
    if not q:
        continue
    model = os.path.join(MODELS, 'nuqta-%s.gguf' % q)
    if not os.path.isfile(model):
        print('SKIP', q)
        continue
    size = os.path.getsize(model)
    import hashlib
    h = hashlib.sha256()
    with open(model, 'rb') as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b''):
            h.update(chunk)
    sha = h.hexdigest()
    print('FILE %s bytes=%d sha256=%s' % (os.path.basename(model), size, sha))
    proc, url = start_server(model)
    try:
        parts = []
        t0 = time.time()
        for pth in pages:
            parts.append(clean(read_page(url, pth)))
        secs = time.time() - t0
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except Exception:
            proc.kill()
    body = '\n'.join(parts)
    texts[q] = body
    per_page = secs / max(1, len(pages))
    rows.append({'quant': q, 'mb': round(size / 1048576.0, 1), 'bytes': size,
                 'sha256': sha, 'seconds': round(secs, 1),
                 'per_page': round(per_page, 1), 'chars': len(body)})
    print('DONE %s %.1f MB %.1fs (%.1fs/page) %d chars' % (q, size / 1048576.0, secs, per_page, len(body)))

ref = texts.get(REF, '')
if not ref:
    print('NO REF', REF)
    sys.exit(2)

print('\n=== TABLE ===')
print('quant\tMB\tsec/page\tchars\tCER%\tCER_plain%\tWER%')
for r in rows:
    b = texts.get(r['quant'], '')
    r['cer'] = round(cer(ref, b, True), 2)
    r['cer_plain'] = round(cer(ref, b, False), 2)
    r['wer'] = round(wer(ref, b, True), 2)
    print('%s\t%.1f\t%.1f\t%d\t%.2f\t%.2f\t%.2f'
          % (r['quant'], r['mb'], r['per_page'], r['chars'], r['cer'], r['cer_plain'], r['wer']))

with open(os.path.join(OUT, 'result.json'), 'w', encoding='utf-8') as f:
    json.dump({'reference': REF, 'rows': rows}, f, ensure_ascii=False, indent=1)
for q, t in texts.items():
    with open(os.path.join(OUT, 'text-%s.txt' % q), 'w', encoding='utf-8') as f:
        f.write(t)
print('\nresult.json written')
