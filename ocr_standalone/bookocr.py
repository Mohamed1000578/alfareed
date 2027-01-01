# -*- coding: utf-8 -*-
"""تحويل الكتب المصوّرة إلى نص عربي.

محرك واحد محلي، والمدخل ملف PDF أو مجلد صور، والمخرج نص أو Markdown.
التقدم صفحة بصفحة بنسبة حقيقية، والنص ما يتكتبش على القرص غير بعد طلب الحفظ.

كل النداءات هنا من العامل (worker)، مش من الواجهة.
"""
import base64
import io
import json
import os
import re
import socket
import subprocess
import sys
import time

from . import logs, models, paths, tempdirs, win

# البرومبت المثبّت بالاختبار على كارت الموديل: نسخ حرفي، والتشكيل الظاهر فقط
PROMPT = ('Transcribe the Arabic text in this image exactly as written. '
          'Include only the diacritics (tashkeel) that are visible in the image.')

# دقة أعلى من 2.4 ميجابكسل ما بتزيدش النتيجة، وبتضاعف الزمن
TARGET_PIXELS = 2400000

IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp')

OCR_FILES = {'model': '7417e439fce972c807e4f9c9659ef5cb.gguf',
             'mmproj': 'b0e71cd5750d7c6c9859cb3a0afd97b2.gguf'}

def _emit(prog, obj):
    try:
        with open(prog, 'a', encoding='utf-8') as f:
            f.write(json.dumps(obj, ensure_ascii=False) + '\n')
            f.flush()
    except Exception as e:
        try:
            logs.info('تعذّر كتابة حدث التقدم (bookocr.emit): %s' % e)
        except Exception:
            pass


def engine_root():
    """مجلد محرك التحويل: bin/ocr جوه البرنامج."""
    return os.path.join(paths.app_root(), 'bin', 'ocr')


ENGINE_EXE = '3f9a1c7d5b2e8046af31c9d2e7b45a18.exe'


def engine_exe(name):
    return os.path.join(engine_root(), name)


def _threads():
    """خيوط المحرك: كل أنوية المعالج، بحد أدنى ٢."""
    try:
        n = int(os.cpu_count() or 2)
    except Exception:
        n = 2
    return max(2, n)


# ---------- المدخل: صفحات PDF أو صور ----------

def pdf_page_count(path):
    try:
        from pypdf import PdfReader
        return len(PdfReader(path).pages)
    except Exception as e:
        logs.catch(e, 'bookocr.pdf_pages')
        return 0


def images_in(folder):
    """صور المجلد مرتبة ترتيبًا طبيعيًا (٢ قبل ١٠)."""
    out = []
    try:
        for n in os.listdir(folder):
            if os.path.splitext(n)[1].lower() in IMAGE_EXT:
                out.append(os.path.join(folder, n))
    except OSError as e:
        logs.catch(e, 'bookocr.images_in')
        return []
    return sorted(out, key=_natural_key)


def _natural_key(p):
    base = os.path.basename(str(p))
    parts = re.split(r'(\d+)', base)
    return [(0, int(t)) if t.isdigit() else (1, t.lower()) for t in parts if t != '']


def page_total(src):
    """عدد الصفحات المتاح في المدخل."""
    if os.path.isdir(src):
        return len(images_in(src))
    return pdf_page_count(src)


def parse_pages(spec, total):
    """نطاق الصفحات المطلوب (١ للأولى). الفاضي معناه الكتاب كله."""
    if total <= 0:
        return []
    txt = str(spec or '').strip()
    if not txt:
        return list(range(1, total + 1))
    txt = ''.join('-' if ch in '–—ـ' else ch for ch in txt)
    a = b = None
    m = re.match(r'^\s*(\d*)\s*-\s*(\d*)\s*$', txt)
    if m:
        a = int(m.group(1)) if m.group(1) else 1
        b = int(m.group(2)) if m.group(2) else total
    elif txt.isdigit():
        a = b = int(txt)
    else:
        return []
    a = max(1, min(total, a))
    b = max(1, min(total, b))
    if b < a:
        a, b = b, a
    return list(range(a, b + 1))


def _render_pdf_page(pdf_path, index, out_jpg):
    """يرسم صفحة PDF بجودة قراءة (حتى 2.4 ميجابكسل) في ملف JPEG."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    try:
        page = doc[index - 1]
        w, h = page.get_size()
        px = float(w) * float(h) or 1.0
        scale = (TARGET_PIXELS / px) ** 0.5
        scale = max(1.0, min(4.0, scale))
        bmp = page.render(scale=scale, rotation=0)
        pil = bmp.to_pil().convert('RGB')
        pil.save(out_jpg, 'JPEG', quality=92)
        return True
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _prepare_image(src, out_jpg):
    """صورة جاهزة للقراءة: تُصغَّر لو أكبر من الحد، وتُحوَّل JPEG."""
    from PIL import Image
    im = Image.open(src)
    im = im.convert('RGB')
    w, h = im.size
    px = float(w) * float(h)
    if px > TARGET_PIXELS:
        f = (TARGET_PIXELS / px) ** 0.5
        im = im.resize((max(1, int(w * f)), max(1, int(h * f))), Image.LANCZOS)
    im.save(out_jpg, 'JPEG', quality=92)


# ---------- كشف الأسطر: المحرك بينطّح السطور الموسّطة والمزخرفة ----------

def line_bands(img_path, ink_ratio=0.02):
    """حدود أسطر النص على الصورة بتحليل الإسقاط الأفقي (صف فوق صف).

    بيرجّع [(أول صف، آخر صف)] لكل سطر عليه حبر. الفجوة بثلاثة صفوف أو أكثر
    تفصل سطرين، والسطر أقل من ستة صفوف ما يتحسبش.
    """
    try:
        from PIL import Image
        import numpy as np
    except Exception as e:
        logs.catch(e, 'bookocr.bands.import')
        return []
    try:
        im = Image.open(img_path).convert('L')
        w, h = im.size
        arr = np.asarray(im, dtype=np.uint8)
        dark = (arr < 140).sum(axis=1)
        thr = max(2, int(w * ink_ratio))
        on = dark > thr
        # الفجوة والسطر محسوبين على طول الصورة، فالمقاس يشتغل مع أي دقة رسم
        gap_need = max(4, int(h / 150.0))
        min_h = max(4, int(h / 400.0))
        bands = []
        start = None
        gap = 0
        for i in range(h):
            if on[i]:
                if start is None:
                    start = i
                gap = 0
            elif start is not None:
                gap += 1
                if gap >= gap_need:
                    end = i - gap
                    if end - start >= min_h:
                        bands.append((start, end))
                    start = None
                    gap = 0
        if start is not None and (h - start) >= min_h:
            bands.append((start, h - 1))
        return bands
    except Exception as e:
        logs.catch(e, 'bookocr.bands')
        return []


def text_lines(text):
    return sum(1 for ln in str(text or '').split('\n') if ln.strip())


def _merge_slices(parts):
    """دمج نصوص الشرائح بالترتيب، وبلا تكرار السطر الواقع على الحد بين شريحتين."""
    out = []
    for txt in parts:
        rows = [r for r in str(txt or '').split('\n')]
        if out:
            while rows and not rows[0].strip():
                rows.pop(0)
            while out and not out[-1].strip():
                out.pop()
            if rows and out and rows[0].strip() == out[-1].strip():
                rows.pop(0)
        out.extend(rows)
    return '\n'.join(out).strip()


def slice_text(img_path, parts, read_one):
    """يقرأ الصفحة شرائح أفقية متتابعة ويرجّع النص مدموجًا بالترتيب."""
    from PIL import Image
    im = Image.open(img_path)
    w, h = im.size
    overlap = 0.06
    texts = []
    made = []
    for i in range(parts):
        top = int(max(0, h * (i / float(parts) - overlap)))
        bot = int(min(h, h * ((i + 1) / float(parts) + overlap)))
        if bot - top < 20:
            continue
        piece = '%s.s%d.jpg' % (img_path, i)
        im.crop((0, top, w, bot)).save(piece, 'JPEG', quality=92)
        made.append(piece)
        try:
            texts.append(clean_text(read_one(piece)))
        finally:
            try:
                os.remove(piece)
            except OSError:
                pass
    return _merge_slices(texts)


def band_widths(img_path, ink_ratio=0.02):
    """عرض الحبر في كل سطر مكتشف: وزن كل سطر في إعادة بناء فواصل النص."""
    bands = line_bands(img_path, ink_ratio=ink_ratio)
    if not bands:
        return []
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(img_path).convert('L')
        w, h = im.size
        arr = np.asarray(im, dtype=np.uint8)
        dark = arr < 140
        out = []
        for a, b in bands:
            block = dark[a:b + 1]
            cols = block.sum(axis=0)
            idx = np.nonzero(cols > 0)[0]
            out.append(int(idx[-1] - idx[0]) if len(idx) else 1)
        return out
    except Exception as e:
        logs.catch(e, 'bookocr.band_widths')
        return [1 for _ in bands]


def reflow(text, widths):
    """يعيد فواصل الأسطر في نص رجع سطرًا واحدًا طويلًا، بأوزان عرض الأسطر على الصورة."""
    body = str(text or '')
    n = len(widths or ())
    words = body.split()
    if n < 2 or not words or text_lines(body) >= n:
        return body.strip()
    total = float(sum(max(1, w) for w in widths)) or 1.0
    counts = [max(1, int(round(len(words) * max(1, w) / total))) for w in widths]
    while sum(counts) > len(words):
        i = counts.index(max(counts))
        if counts[i] <= 1:
            break
        counts[i] -= 1
    while sum(counts) < len(words):
        i = counts.index(min(counts))
        counts[i] += 1
    rows = []
    k = 0
    for c in counts:
        piece = ' '.join(words[k:k + c]).strip()
        k += c
        if piece:
            rows.append(piece)
    return '\n'.join(rows).strip()


def _best_slices(img_path, read_one, want, log_tag):
    """قراءة الصفحة شرائح (نصفين ثم أثلاث)، ويُحتفظ بالناتج الأكثر أسطرًا."""
    best = ''
    for parts in (2, 3):
        try:
            alt = slice_text(img_path, parts, read_one)
        except Exception as e:
            logs.catch(e, 'bookocr.slice')
            break
        if text_lines(alt) > text_lines(best):
            best = alt
        if best and (want < 2 or text_lines(best) >= want):
            break
    logs.info('تحويل الكتب: بعد الشرائح أسطر النص=%d من %d | %s'
              % (text_lines(best), want, log_tag))
    return best


def read_page(img_path, read_one, log_tag=''):
    """قراءة صفحة: نص عربي، ولو رجعت فاضية أو ناقصة أسطرًا تُقرأ شرائح تلقائيًا.

    المحرك بيرجّع أحيانًا سطرًا واحدًا طويلًا، ففواصل الأسطر تتبني من كاشف
    الأسطر على الصورة، والنص يبقى مقروءًا بقارئ الشاشة.
    """
    text = clean_text(read_one(img_path))
    widths = band_widths(img_path)
    want = len(widths)
    if not has_arabic(text):
        logs.info('تحويل الكتب: صفحة رجعت بلا نص، إعادة القراءة شرائح | %s' % log_tag)
        text = _best_slices(img_path, read_one, want, log_tag)
    elif want >= 2 and text_lines(text) < want:
        logs.info('تحويل الكتب: كشف الأسطر=%d | أسطر النص=%d، إعادة بشرائح | %s'
                  % (want, text_lines(text), log_tag))
        alt = _best_slices(img_path, read_one, want, log_tag)
        if text_lines(alt) > text_lines(text):
            text = alt
    if not has_arabic(text):
        return ''
    return reflow(text, widths)


# ---------- الخادم المحلي للمحرك ----------

def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])
    finally:
        try:
            s.close()
        except Exception:
            pass


class _Server(object):
    """خادم محلي واحد لكل عملية: تحميل الموديل مرة واحدة لكل كتاب."""

    def __init__(self, emit):
        self.emit = emit
        self.proc = None
        self.url = ''
        self.log_path = ''

    def start(self, model_path, mmproj_path):
        exe = engine_exe(ENGINE_EXE)
        if not os.path.isfile(exe):
            return 'محرك التحويل غير موجود في البرنامج. أعد تثبيت البرنامج.'
        port = _free_port()
        self.url = 'http://127.0.0.1:%d' % port
        d = tempdirs.make('alfareed-ocr-', 'محرك التحويل')
        self.log_path = os.path.join(d, 'server.log')
        cmd = [exe, '-m', model_path, '--mmproj', mmproj_path,
               '-c', '8192', '-t', str(_threads()),
               '--host', '127.0.0.1', '--port', str(port),
               '--no-webui', '-ngl', '0']
        try:
            out = open(self.log_path, 'w', encoding='utf-8', errors='replace')
            env = dict(os.environ)
            env['PATH'] = engine_root() + os.pathsep + (env.get('PATH') or '')
            self.proc = win.track(subprocess.Popen(
                cmd, cwd=engine_root(), env=env,
                stdout=out, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
        except Exception as e:
            logs.catch(e, 'bookocr.server_start')
            return 'تعذّر تشغيل محرك التحويل: %s' % e
        return self._wait_ready()

    def _wait_ready(self):
        """ينتظر جاهزية الخادم: فحص الحالة كل نص ثانية حتى ٣ دقائق."""
        deadline = time.time() + 180.0
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                tail = self._log_tail()
                return 'توقّف محرك التحويل قبل أن يبدأ: ' + tail
            try:
                with urllib_request(self.url + '/health', timeout=5) as r:
                    if r.status == 200:
                        return ''
            except Exception:
                pass
            time.sleep(0.5)
        return 'تأخّر محرك التحويل في الاستعداد: ' + self._log_tail()

    def _log_tail(self, n=300):
        try:
            with open(self.log_path, encoding='utf-8', errors='replace') as f:
                return ' '.join(f.read()[-n:].split())
        except Exception:
            return ''

    def transcribe(self, img_path, on_tick=None):
        """يقرأ صورة واحدة ويرجّع نصها، أو يرمي استثناءً برسالة مفهومة.

        القراءة بالتقطير: كل ما المحرك يخرج جزءًا من النص، بنبلّغ به فورًا،
        فشريط التقدم بيتحرك جوه الصفحة نفسها مش بعد ما تخلص.
        """
        with open(img_path, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode('ascii')
        body = {
            'messages': [{'role': 'user', 'content': [
                {'type': 'text', 'text': PROMPT},
                {'type': 'image_url',
                 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
            ]}],
            'temperature': 0.0,
            'top_k': 1,
            'repeat_penalty': 1.0,
            'max_tokens': 4096,
            'stream': True,
        }
        data = json.dumps(body).encode('utf-8')
        req = urllib_request(self.url + '/v1/chat/completions', data=data,
                             headers={'Content-Type': 'application/json'},
                             timeout=1800)
        parts = []
        chunks = 0
        with req as r:
            if r.status != 200:
                raw = r.read().decode('utf-8', 'replace')
                raise RuntimeError('رد المحرك %s: %s' % (r.status, raw[:200]))
            ctype = str(r.headers.get('Content-Type') or '').lower()
            if 'event-stream' not in ctype:
                raw = r.read().decode('utf-8', 'replace')
                try:
                    obj = json.loads(raw)
                    return str(obj['choices'][0]['message']['content'] or '')
                except Exception:
                    raise RuntimeError('رد غير مفهوم من المحرك: ' + raw[:200])
            for line in r:
                s = line.decode('utf-8', 'replace').strip()
                if not s or not s.startswith('data:'):
                    continue
                payload = s[5:].strip()
                if payload == '[DONE]':
                    break
                try:
                    obj = json.loads(payload)
                    delta = obj['choices'][0].get('delta') or {}
                    piece = delta.get('content') or ''
                except Exception:
                    continue
                if not piece:
                    continue
                parts.append(piece)
                chunks += 1
                if on_tick is not None and chunks % 4 == 0:
                    on_tick(chunks)
        if on_tick is not None:
            on_tick(chunks)
        self.last_chunks = chunks
        text = ''.join(parts)
        if not text:
            raise RuntimeError('رد فارغ من المحرك')
        return text

    def stop(self):
        p = self.proc
        self.proc = None
        if p is None:
            return
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except Exception:
                    p.kill()
        except Exception as e:
            logs.catch(e, 'bookocr.server_stop')


def urllib_request(url, data=None, headers=None, timeout=60):
    """طلب HTTP بسيط بمكتبة بايثون القياسية، مع إغلاق مضمون."""
    import urllib.request
    req = urllib.request.Request(url, data=data, method='POST' if data else 'GET')
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    return urllib.request.urlopen(req, timeout=timeout)


# ---------- تنظيف النص ----------

_FENCE = re.compile(r'^```[a-zA-Z]*\s*$', re.M)
_THINK = re.compile(r'<think\b[^>]*>.*?</think\s*>', re.S | re.I)
_THINK_OPEN = re.compile(r'<think\b[^>]*>.*\Z', re.S | re.I)
_THINK_TAG = re.compile(r'</?(?:think|analysis|reasoning)\b[^>]*>', re.I)


def strip_think(text):
    """يشيل كتلة التفكير &lt;think&gt;…&lt;/think&gt; (حتى لو ما اتقفلتش) وأي وسم تفكير."""
    t = str(text or '')
    t = _THINK.sub('', t)
    t = _THINK_OPEN.sub('', t)
    t = _THINK_TAG.sub('', t)
    return t


def has_arabic(text, need=3):
    """هل في النص حروف عربية فعلية؟ (حماية من رد إنجليزي أو فاضي)."""
    return sum(1 for ch in str(text or '') if '\u0600' <= ch <= '\u06FF') >= need


def clean_text(raw):
    """نص نضيف: بلا تفكير، بلا أسوار Markdown، بلا صدى البرومبت، وبلا سطور مكرّرة."""
    t = strip_think(raw).replace('\r\n', '\n').replace('\r', '\n')
    t = _FENCE.sub('', t)
    lines = [ln.rstrip() for ln in t.split('\n')]
    while lines and lines[0].strip() and PROMPT[:40] in lines[0]:
        lines.pop(0)
    out = []
    for ln in lines:
        s = ' '.join(ln.split())
        if s and out and s == out[-1]:
            continue
        out.append(s)
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    text = '\n'.join(out)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


# ---------- التشغيل ----------

def _empty_mark(num):
    return '[صفحة %s: لم يُقرأ منها نص]' % _ar(num)


def _write_outputs(job, pages_text, base):
    """يكتب النواتج في مجلد العمل حسب الصيغة، ولا يكتب ملفًا فاضيًا أبدًا."""
    out_dir = job.get('output') or ''
    fmt = str(job.get('fmt') or 'txt')
    os.makedirs(out_dir, exist_ok=True)
    good = [(n, t) for n, t in pages_text if str(t or '').strip()]
    if not good:
        return []
    made = []
    if fmt == 'pages':
        for num, text in good:
            name = '%s - %03d.txt' % (base, num)
            with open(os.path.join(out_dir, name), 'w', encoding='utf-8', newline='\n') as f:
                f.write(text + '\n')
            made.append(name)
        return made
    if fmt == 'md':
        name = base + '.md'
        parts = ['# ' + base, '']
        for num, text in pages_text:
            parts.append('## صفحة %s' % _ar(num))
            parts.append('')
            parts.append(text if str(text or '').strip() else _empty_mark(num))
            parts.append('')
        with open(os.path.join(out_dir, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(parts).rstrip() + '\n')
        return [name]
    name = base + '.txt'
    blocks = []
    for num, text in pages_text:
        blocks.append(text if str(text or '').strip() else _empty_mark(num))
    with open(os.path.join(out_dir, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n\n'.join(blocks).rstrip() + '\n')
    return [name]


_AR_DIGITS = '٠١٢٣٤٥٦٧٨٩'


def _ar(n):
    return ''.join(_AR_DIGITS[int(ch)] if ch.isdigit() else ch for ch in str(n))


def run(job, prog):
    """العملية كاملة: مدخل ← صفحات ← محرك ← نواتج. يرجّع 0 عند النجاح."""
    src = str(job.get('input') or '')
    if not src or not os.path.exists(src):
        _emit(prog, {'event': 'fatal', 'msg': 'لا يوجد مدخل للتحويل.'})
        return 2
    total_avail = page_total(src)
    if total_avail <= 0:
        _emit(prog, {'event': 'fatal',
                     'msg': 'تعذّر قراءة صفحات المدخل. تأكد أن الملف PDF سليم أو أن المجلد فيه صور.'})
        return 3
    nums = parse_pages(job.get('pages'), total_avail)
    if not nums:
        _emit(prog, {'event': 'fatal', 'msg': 'نطاق الصفحات غير صحيح.'})
        return 4
    base = (os.path.splitext(os.path.basename(src.rstrip('\\/')))[0]
            if os.path.isfile(src) else os.path.basename(os.path.normpath(src)))

    work = tempdirs.make('alfareed-ocr-img-', 'صور صفحات التحويل')
    if not models.ocr_ready():
        _emit(prog, {'event': 'fatal',
                     'msg': 'ملفات محرك التحويل غير مكتملة على الجهاز. نزّلها من داخل البرنامج أولًا.'})
        return 5
    model_path = models.ocr_file('model')
    mmproj_path = models.ocr_file('mmproj')
    if not (model_path and mmproj_path):
        _emit(prog, {'event': 'fatal', 'msg': 'تعذّر فكّ ملفات محرك التحويل.'})
        return 5
    _emit(prog, {'event': 'stage', 'msg': 'بتحميل محرك التحويل'})
    server = _Server(lambda o: _emit(prog, o))
    err = server.start(model_path, mmproj_path)
    if err:
        _emit(prog, {'event': 'fatal', 'msg': err})
        return 6

    total = len(nums)
    done = []
    seconds = []
    chunks_seen = []
    try:
        for i, num in enumerate(nums):
            img = os.path.join(work, 'p%04d.jpg' % num)
            _emit(prog, {'event': 'stage',
                         'msg': 'الصفحة %s من %s' % (_ar(i + 1), _ar(total))})
            _emit(prog, {'event': 'progress', 'pct': 100.0 * i / total,
                         'done': i, 'total': total,
                         'msg': 'الصفحة %s من %s' % (_ar(i + 1), _ar(total))})
            try:
                if os.path.isdir(src):
                    files = images_in(src)
                    _prepare_image(files[num - 1], img)
                else:
                    _render_pdf_page(src, num, img)
            except Exception as e:
                logs.catch(e, 'bookocr.render')
                _emit(prog, {'event': 'fatal',
                             'msg': 'تعذّر تجهيز الصفحة %s: %s' % (_ar(num), e)})
                return 7

            expect = [700]
            if chunks_seen:
                expect[0] = max(60, int(sum(chunks_seen) / float(len(chunks_seen))))
            last = [0.0]

            def _tick(n, _i=i, _expect=expect, _last=last):
                now = time.time()
                if now - _last[0] < 1.0:
                    return
                _last[0] = now
                frac = min(0.95, float(n) / float(max(1, _expect[0])))
                _emit(prog, {'event': 'progress',
                             'pct': 100.0 * (_i + frac) / total,
                             'done': _i, 'total': total,
                             'msg': 'الصفحة %s من %s' % (_ar(_i + 1), _ar(total))})

            def _read_one(path, _server=server, _tick=_tick):
                return _server.transcribe(path, on_tick=_tick)

            t_page = time.time()
            try:
                text = read_page(img, _read_one, log_tag='الصفحة %s' % _ar(num))
            except Exception as e:
                logs.catch(e, 'bookocr.read')
                _emit(prog, {'event': 'fatal',
                             'msg': 'تعذّر قراءة الصفحة %s: %s' % (_ar(num), e)})
                return 8
            seconds.append(max(0.1, time.time() - t_page))
            try:
                chunks_seen.append(int(getattr(server, 'last_chunks', 0) or 0))
            except Exception:
                chunks_seen.append(0)
            if not str(text or '').strip():
                logs.info('تحويل الكتب: الصفحة %s رجعت بلا نص حتى بعد الشرائح' % _ar(num))
            done.append((num, text or ''))
            try:
                os.remove(img)
            except OSError:
                pass
            left = None
            try:
                avg = sum(seconds) / float(len(seconds))
                left = int(round(avg * (total - (i + 1))))
            except Exception:
                left = None
            ev = {'event': 'progress', 'pct': 100.0 * (i + 1) / total,
                  'done': i + 1, 'total': total,
                  'msg': 'الصفحة %s من %s' % (_ar(i + 1), _ar(total))}
            if left:
                ev['left'] = left
            _emit(prog, ev)
    finally:
        server.stop()

    empty = [n for n, t in done if not str(t or '').strip()]
    try:
        names = _write_outputs(job, done, base)
    except Exception as e:
        logs.catch(e, 'bookocr.write')
        _emit(prog, {'event': 'fatal', 'msg': 'تعذّر حفظ النص: %s' % e})
        return 9
    if not names:
        _emit(prog, {'event': 'fatal',
                     'msg': 'لم يُقرأ نص من أي صفحة. جرّب نطاق صفحات أقل أو صورة أوضح.'})
        return 10
    logs.info('تحويل الكتاب: %d صفحة | صفحات بلا نص=%s | الصيغة=%s | الملفات=%s'
              % (len(done), ('، '.join(_ar(n) for n in empty) or 'لا يوجد'),
                 job.get('fmt'), '، '.join(names)))
    return 0
