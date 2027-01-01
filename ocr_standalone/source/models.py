"""جدول النماذج: منقول بالحرف من كود PowerShell (الأسماء والأحجام والبصمات).

كل نموذج بيتحط في models/vocal_extraction (نفس مكان البرنامج القديم)، وpymss
بيقرا سجل واحد بيتبني من الموجود فعلًا على الجهاز.
"""
import hashlib
import os

from . import logs, modelstore, paths
from . import catalog as _catalog

_D = _catalog.data()

# ---------- بيانات التواصل مع المطوّر ----------
# تظهر في حول ← التواصل مع المطور، وفي نافذة التواصل نفسها. القيم من صاحب
# البرنامج بالحرف، ولا تُقرأ من أي ملف نصي جنب البرنامج.
CONTACT = {
'telegram': 'AbuBadralklaf',
'whatsapp': '+201010466501',
'email': 'Alklafmhmdaymn@gmail.com',
'gmail': 'Alklafmhmdaymn@gmail.com',
'facebook': 'https://www.facebook.com/share/1A7whSDtda/',
}

SEP = _D['SEP']

CLEANUP = _D['CLEANUP']

DEEP_FILTER = _D['DEEP_FILTER']

# ---------- فاصل الكراكات: htdemucs_6s (Demucs v4، رخصة MIT) ----------
# الملفات مستضافة عندنا، ومتحقَّق منها محليًا: النموذج اتحمّل على المعالج وطلّع 6 ستيمات.
BASE_STEMS6 = _D['BASE_STEMS6']
STEMS6 = _D['STEMS6']

MOSSFORMER = _D['MOSSFORMER']


# ---------- التصحيح الاسترشادي للتلاوة: نص القرآن (Tanzil) + محرك قرآني ----------
BASE_QURAN = _D['BASE_QURAN']
QURAN_DATA_URL = _D['QURAN_DATA_URL']
QURAN_DATA = _D['QURAN_DATA']
# مواضع علامات الوقف وحدها، مفصولة عن نص الآيات: رقم الموضع = عدد الكلمات قبله.
# المصدر: نص عثماني من مجمع الملك فهد عبر واجهة Quran.com، والعلامات الست اتطابقت
# أعدادها مع الجدول المنشور (لازم ٢٢، أولى ٦٠٣، سواء ١٩٧٢، وصل أولى ١٦٨٢،
# تعانق ١٢، ممنوع ٦٨) زيادة على السكتات.
WAQF_DATA_URL = _D['WAQF_DATA_URL']
WAQF_DATA = _D['WAQF_DATA']
RECITE = _D['RECITE']


def recite_dir():
    return os.path.join(model_dir(), RECITE['dir'])


    # ---------- نموذج الغنة والقلقلة (اختياري، لا يمنع الأداة) ----------
    # HisnLabs Tajweed v2 (Apache-2.0)، محوَّل إلى int8 بصيغة QDQ ليعمل على
    # onnxruntime العادي. المصدر: Hisnlabs/tajweed-v2 على Hugging Face.
HF_TAJWEED = _D['HF_TAJWEED']
TAJWEED = _D['TAJWEED']


def tajweed_dir():
    return os.path.join(model_dir(), TAJWEED['dir'])


def tajweed_items():
    """ملفات نموذج الغنة والقلقلة بمساراتها وروابطها."""
    out = []
    for ent in TAJWEED['files']:
        n, sz, h = ent[0], ent[1], ent[2]
        remote = ent[3] if len(ent) > 3 else n
        it = _item(HF_TAJWEED + remote, os.path.join(tajweed_dir(), n), sz, h)
        if 'tajweed' in STORE_TOOLS and not n.lower().endswith(DATA_EXT):
            it['store'] = True
        out.append(it)
    return out


def tajweed_missing():
    out = []
    for f in only_binaries(tajweed_items()):
        try:
            if f.get('store'):
                if not store_have(f):
                    out.append(f)
                continue
            if not (os.path.isfile(f['path']) and os.path.getsize(f['path']) == int(f['size'])):
                out.append(f)
        except Exception:
            out.append(f)
    return out


def tajweed_ready():
    return not tajweed_missing()


def recite_items():
    """ملفات التصحيح الاسترشادي للتلاوة: نص القرآن + ملفات المحرك."""
    items = [_item(QURAN_DATA_URL, os.path.join(paths.models_dir(), 'quran', QURAN_DATA['name']),
    QURAN_DATA['size'], QURAN_DATA['sha256'])]
    items.append(_item(WAQF_DATA_URL, os.path.join(paths.models_dir(), 'quran', WAQF_DATA['name']),
    WAQF_DATA['size'], WAQF_DATA['sha256']))
    items += [_item(BASE_QURAN + n, os.path.join(recite_dir(), n), s, h)
    for n, s, h in RECITE['files']]
    return items


def model_dir():
    return paths.sep_model_dir()


def has_file(name, size=None):
    """الملف موجود؟ (في المخزن المشفّر أو كملف قديم مقروء)."""
    if modelstore.have(name, size):
        return True
    p = os.path.join(model_dir(), name)
    if not os.path.isfile(p):
        return False
    if size is not None:
        try:
            return os.path.getsize(p) == size
        except OSError:
            return False
    return True


def verify(name, size, sha):
    """تحقق فعلي: الحجم والبصمة. بيرجّع (ok, reason)."""
    p = os.path.join(model_dir(), name)
    if not os.path.isfile(p):
        return False, 'غير موجود: ' + p
    try:
        if os.path.getsize(p) != size:
            return False, 'الحجم غلط: %s (%d بدل %d)' % (name, os.path.getsize(p), size)
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        if h.hexdigest() != sha:
            return False, 'البصمة غلط: ' + name
    except Exception as e:
        logs.catch(e, 'models.verify')
        return False, 'تعذّر التحقق: %s' % e
    return True, ''


def available():
    """أسماء النماذج الجاهزة فعلاً على الجهاز (للأدوات اللي بتشتغل بـpymss)."""
    out = []
    if has_file(SEP['file'], SEP['size']) and has_file(SEP['yaml'], SEP['ysize']):
        out.append(SEP['key'])
    for t, m in CLEANUP.items():
        if has_file(m['file'], m['size']) and has_file(m['yaml'], m['ysize']):
            out.append(m['key'])
    return out


def adopt_shipped():
    """يشفّر النماذج اللي جاية مع البرنامج (زي نموذج الفصل) أول تشغيل.

    بعد كده مفيش ملف نموذج مقروء في مجلد البرنامج.
    """
    n = 0
    d = model_dir()
    for name, size, sha in ((SEP['file'], SEP['size'], SEP['sha']),
    (SEP['yaml'], SEP['ysize'], SEP['ysha'])):
        src = os.path.join(d, name)
        try:
            if os.path.isfile(src) and not modelstore.exists(name):
                if modelstore.put(src, name):
                    n += 1
        except Exception as e:
            logs.catch(e, 'models.adopt_shipped')
    if n:
        logs.info('المخزن: شُفّرت %d من ملفات النموذج المدمجة' % n)
    return n


def _name_shape(path, original):
    """شكل الاسم اللي المحرك بياخده، من غير كتابة الاسم نفسه في السجل.

    الاسم الأصلي ممنوع يظهر في السجل، لكن الفحص محتاج يعرف: هل الاسم اللي
    المحرك خده هو الأصلي أم اسم مبهم من ٣٢ حرفًا؟ ده اللي بيكسر التعرف.
    """
    base = os.path.basename(str(path or ''))
    stem, ext = os.path.splitext(base)
    low = stem.lower()
    opaque = len(low) == 32 and all(c in '0123456789abcdef' for c in low)
    return {'base': base,
    'ext': ext or '-',
    'opaque': opaque,
    'same': bool(base) and base == os.path.basename(str(original or '')),
    'exists': os.path.isfile(str(path or '')),
    'tag': hashlib.sha256(base.encode('utf-8')).hexdigest()[:12] if base else '-'}


def log_model_paths(key, fname, mp, yname, yp):
    """تشخيص فقط: المسار الكامل اللي المحرك بياخده، وشكل الاسم، بلا تغيير سلوك."""
    m = _name_shape(mp, fname)
    y = _name_shape(yp, yname)
    logs.info('مسار النموذج للمحرك: %s | المجلد=%s | الامتداد=%s | الاسم مبهم=%s'
    ' | مطابق للأصلي=%s | موجود=%s | بصمة الاسم=%s'
    % (key, os.path.dirname(str(mp or '')) or '-', m['ext'],
    'نعم' if m['opaque'] else 'لا', 'نعم' if m['same'] else 'لا',
    'نعم' if m['exists'] else 'لا', m['tag']))
    logs.info('مسار إعداد النموذج: %s | الامتداد=%s | الاسم مبهم=%s | مطابق للأصلي=%s'
    ' | موجود=%s | بصمة الاسم=%s'
    % (key, y['ext'], 'نعم' if y['opaque'] else 'لا',
    'نعم' if y['same'] else 'لا', 'نعم' if y['exists'] else 'لا', y['tag']))


def registry_names():
    """أسماء النماذج التي نسجّلها للمحرك (مفاتيح السجل نفسها)."""
    out = [SEP['key']]
    out += [v['key'] for v in CLEANUP.values()]
    return out


def check_tool_model_names():
    """فحص الإقلاع: كل أداة محركها pymss يجب أن يكون اسمها من أسماء السجل."""
    try:
        from . import tools as _tools
        names = set(registry_names())
        bad = []
        for t in _tools.TOOLS:
            if t.get('kind') != 'pymss':
                continue
            nm = str(t.get('model') or '')
            if nm and nm not in names:
                bad.append((t.get('key'), nm))
        for key, nm in bad:
            logs.error('سجل النماذج: اسم أداة غير مسجّل | الأداة=%s | الاسم=%s'
            % (key, nm))
        if not bad:
            logs.info('سجل النماذج: أسماء أدوات المحرك كلها مسجّلة (%d اسمًا)'
            % len(names))
        return bad
    except Exception as e:
        logs.catch(e, 'models.check_tool_model_names')
        return []


def registry_entries():
    """مدخلات سجل pymss لكل نموذج موجود، بنفس شكل البرنامج القديم."""
    d = model_dir()
    out = []
    def add(key, arch, stem, fname, yname):
        mp = local_path({'name': fname, 'store': True, 'path': os.path.join(d, fname)})
        yp = local_path({'name': yname, 'store': True, 'path': os.path.join(d, yname)})
        try:
            log_model_paths(key, fname, mp, yname, yp)
        except Exception as e:
            logs.catch(e, 'models.log_paths')
        if not (os.path.isfile(mp) and os.path.isfile(yp)):
            return
        out.append({
        'name': key, 'model_type': arch, 'model_path': mp, 'config_path': yp,
        'aliases': [], 'architecture': arch, 'target_stem': stem,
        })
    add(SEP['key'], SEP['arch'], SEP['stem'], SEP['file'], SEP['yaml'])
    for t, m in CLEANUP.items():
        add(m['key'], m['arch'], m['stem'], m['file'], m['yaml'])
    return out


    # ---------- التنزيل: نفس روابط البرنامج القديم بالحرف ----------
BASE_MAIN = _D['BASE_MAIN']
BASE_DENOISE = _D['BASE_DENOISE']
BASE_DF = _D['BASE_DF']


def _f(base, name, size, sha):
    return {'url': base + name, 'name': name, 'size': size, 'sha256': sha}


def download_plan(tool_key):
    """الملفات اللي محتاجة تتنزل عشان الأداة تشتغل. الفاضي معناه مفيش تنزيل."""
    if tool_key == 'fast':
        return [] # نموذج الفصل جوه البرنامج
    if tool_key == 'dereverb':
        m = CLEANUP['dereverb']
        return [_f(BASE_MAIN, m['file'], m['size'], m['sha']),
        _f(BASE_MAIN, m['yaml'], m['ysize'], m['ysha'])]
    if tool_key == 'breath':
        m = CLEANUP['breath']
        return [_f(BASE_MAIN, m['file'], m['size'], m['sha']),
        _f(BASE_MAIN, m['yaml'], m['ysize'], m['ysha'])]
    if tool_key == 'denoise':
        return [_f(BASE_DF, DEEP_FILTER['file'], DEEP_FILTER['size'], DEEP_FILTER['sha'])]
    return []


def plan_bytes(files):
    return sum(int(f['size']) for f in files)


    # ---------- إزالة التردد: MossFormer2 + حزمة المحرك ----------
BASE_MODELS2 = _D['BASE_MODELS2']
BASE_PACK_DEREVERB = _D['BASE_PACK_DEREVERB']
BASE_STT = _D['BASE_STT']

DEREVERB2 = _D['DEREVERB2']

STT = _D['STT']


def pack_dir(key):
    return os.path.join(paths.data_dir(), 'packs', key)


def stt_dir():
    return os.path.join(model_dir(), STT['dir'])


def stt_items():
    """ملفات نموذج التفريغ الوحيد: (رابط، مسار، حجم، بصمة)."""
    return [_item(BASE_STT + n, os.path.join(stt_dir(), n), sz, h)
    for n, sz, h in STT['files']]


def stt_ready():
    return not plan_missing('transcribe')


# ---------- تحويل الكتب المصوّرة إلى نص: محرك Nuqta على llama.cpp ----------
BASE_OCR = _D['BASE_OCR']
OCR = _D['OCR']


def ocr_items():
    """ملفا محرك التحويل: الموديل ومشروع الرؤية، بنفس قاعدة التخزين المشفّر."""
    d = model_dir()
    return [_item(BASE_OCR + n, os.path.join(d, n), sz, sha)
            for n, sz, sha in OCR['files']]


def ocr_ready():
    return not plan_missing('bookocr')


def ocr_file(which):
    """مسار ملف محرك التحويل مفكوكًا لهذه الجلسة (model أو mmproj)، أو ''."""
    want = str(OCR.get(which) or '')
    for it in mark_store(ocr_items(), 'bookocr'):
        if str(it.get('name')) == want:
            p = local_path(it)
            if p and os.path.isfile(p):
                return p
    return ''


def _item(url, path, size, sha):
    return {'url': url, 'path': path, 'name': os.path.basename(path), 'size': size, 'sha256': sha}


def stems6_items():
    """ملفا فاصل الكراكات: النموذج وإعداده، بنفس مجلد النماذج.

    رابط التنزيل بيستخدم الاسم المبهم، والاسم الأصلي للقرص وللمحرك فقط.
    """
    d = model_dir()
    rf = STEMS6.get('remote_file') or STEMS6['file']
    ry = STEMS6.get('remote_yaml') or STEMS6['yaml']
    return [_item(BASE_STEMS6 + rf, os.path.join(d, STEMS6['file']),
    STEMS6['size'], STEMS6['sha']),
    _item(BASE_STEMS6 + ry, os.path.join(d, STEMS6['yaml']),
    STEMS6['ysize'], STEMS6['ysha'])]


def tool_model_dir(tool_key):
    """مجلد نماذج الأداة: مصدر واحد يستخدمه التشغيل والتنزيل معًا.

    التلاوة نموذجها في مجلدها الخاص، وباقي الأدوات في مجلد نماذج الفصل.
    """
    if tool_key == 'recite':
        return recite_dir()
    return paths.sep_model_dir()


def download_items(tool_key):
    """الملفات اللي بتنزل فعلًا للأداة (النماذج)، من غير ملفات البيانات."""
    return only_binaries(all_items(tool_key))


def all_items(tool_key):
    """كل الملفات اللي الأداة محتاجاها، بمساراتها الكاملة (نماذج أو حزم)."""
    d = model_dir()
    if tool_key == 'stems6':
        return mark_store(stems6_items(), 'stems6')
    if tool_key == 'dereverb2':
        m = DEREVERB2['model']
        p = DEREVERB2['pack']
        return mark_store([_item(m['base'] + m['name'], os.path.join(d, m['name']),
        m['size'], m['sha256']),
        _item(p['base'] + p['name'], os.path.join(pack_dir(p['dir']), p['name']),
        p['size'], p['sha256'])], 'dereverb2')
    if tool_key == 'transcribe':
        return mark_store(stt_items(), 'transcribe')
    if tool_key == 'bookocr':
        return mark_store(ocr_items(), 'bookocr')
    if tool_key == 'recite':
        return mark_store(recite_items(), 'recite')
    if tool_key == 'tts':
    # محرك الأصوات له مساره: ملفات مشتركة + مرجع الصوت (ttsengine)
        return []
    if tool_key == 'tashkeel':
        return []
    return mark_store(download_plan(tool_key), tool_key)


DATA_EXT = ('.json', '.txt')

# الأدوات اللي نماذجها بتتخزن مشفّرة باسم مبهم (بتتوسّع أداة أداة)
STORE_TOOLS = ('tashkeel', 'tajweed', 'transcribe', 'recite', 'tts',
'audiobook', 'stems6', 'dereverb', 'breath', 'denoise', 'dereverb2',
'bookocr', 'engine')


def stored(item):
    """هل ملف الأداة ده بيتخزن مشفّرًا؟"""
    return item.get('store') is True


def local_path(item):
    """مسار حقيقي لملف نموذج: من المخزن المشفّر (مفكوك للجلسة) أو من القرص القديم."""
    name = str(item.get('name') or '')
    if item.get('store'):
    # ٢.٣.٢٠١: الاسم المخصّص أولاً (ملفات الأصوات لا تتصادم)
        key = store_key(item)
        got = modelstore.materialize(key, os.path.splitext(name)[1] or '.bin')
        if not got and key != name:
            got = modelstore.materialize(name, os.path.splitext(name)[1] or '.bin')
        if got:
            return got
    return str(item.get('path') or os.path.join(model_dir(), name))


def stored_pairs(items, tool_key=''):
    """(الاسم الأصلي، المسار المفكوك) لملفات المخزن، من قائمة معلَّمة بنفس قاعدة التنزيل.

    الدرس من الميدان: مناداة stt_items() أو recite_items() مباشرة بترجّع قائمة
    غير معلَّمة بـ store، فحلقة «لو f.get('store')» كانت بتفضل فاضية دايمًا،
    والمجلد المؤقت يطلع بلا model.bin، والمحرك يقول Unable to open file.
    بيرجّع (الأزواج، أسماء الملفات اللي المخزن مش لاقيها).
    """
    pairs = []
    missing = []
    for f in only_binaries(mark_store(items, tool_key)):
        if not f.get('store'):
            continue
        name = str(f.get('name') or '')
        got = local_path(f)
        if name and got and os.path.isfile(got):
            pairs.append((name, got))
        elif name:
            missing.append(name)
    return pairs, missing


def missing_in_dir(items, src_dir, use_dir):
    """أسماء الملفات المتوقعة اللي مكانها الأصلي src_dir والناقصة في use_dir."""
    try:
        have = {n.lower() for n in os.listdir(use_dir)}
    except OSError:
        have = set()
    out = []
    for f in items:
        p = str(f.get('path') or '')
        if src_dir and os.path.normcase(os.path.dirname(p)) != os.path.normcase(str(src_dir)):
            continue
        n = str(f.get('name') or '')
        if n and n.lower() not in have:
            out.append(n)
    return out


def store_state(name, size=None, sha=None):
    """حالة ملف النموذج في المخزن المشفّر: «موجود» أو «غير موجود» أو «ناقص»."""
    try:
        if not modelstore.exists(name):
            return 'غير موجود'
        if modelstore.have(name, size, sha):
            return 'موجود'
        return 'ناقص'
    except Exception as e:
        logs.catch(e, 'models.store_state')
        return 'غير معروف'


def items_present(items):
    """كل ملفات القائمة موجودة فعلًا؟ الفحص على المخزن نفسه، لا على الخطة."""
    for f in items or []:
        try:
            if f.get('store'):
                if not store_have(f):
                    return False
                continue
            p = f.get('path') or os.path.join(model_dir(), str(f.get('name') or ''))
            if not (os.path.isfile(p) and os.path.getsize(p) == int(f.get('size') or 0)):
                return False
        except Exception as e:
            logs.catch(e, 'models.items_present')
            return False
    return True


def delete_items(items):
    """حذف ملفات نماذج: من المخزن المشفّر إن كانت مخزّنة، وإلا من مسارها.

    بيرجّع عدد الملفات اللي اتحذفت فعلًا.
    """
    gone = 0
    for f in items or []:
        try:
            if f.get('store'):
                if modelstore.delete(store_key(f)):
                    gone += 1
                continue
            p = f.get('path') or os.path.join(model_dir(), str(f.get('name') or ''))
            if os.path.isfile(p):
                os.remove(p)
                gone += 1
        except Exception as e:
            logs.catch(e, 'models.delete_items')
    return gone


def ensure(item):
    """يجهّز ملف نموذج للتشغيل: يفكّه من المخزن ويتأكد أنه موجود وبالحجم الصحيح.

    يرجع (المسار، السبب). المسار الفاضي معناه أن الملف غير جاهز، والسبب يوضح لماذا.
    كل نداء يكتب سطرًا واحدًا: فك تشفير النموذج: المسار=… الحجم=… موجود=…
    """
    name = str(item.get('name') or '')
    try:
        size = int(item.get('size') or 0)
    except Exception:
        size = 0
    ext = os.path.splitext(name)[1] or '.bin'
    p = ''
    from_store = False
    try:
        if item.get('store'):
            p = modelstore.materialize(store_key(item), ext)
            if not p and store_key(item) != name:
            # توافق: نسخة قديمة مخزّنة بالاسم المجرّد
                p = modelstore.materialize(name, ext)
            from_store = bool(p)
        if not p:
            p = str(item.get('path') or os.path.join(model_dir(), name))
    except Exception as e:
        logs.catch(e, 'models.ensure')
        p = str(item.get('path') or '')
    ok = bool(p) and os.path.isfile(p)
    # الحجم يتأكد للملفات المفكوكة من المخزن؛ ملف قديم على القرص يكفيه وجوده
    if ok and size > 0 and from_store:
        try:
            ok = os.path.getsize(p) == size
        except OSError:
            ok = False
        if not ok and from_store:
        # نسخة مفكوكة ناقصة: تُحذف وتُفكّ مرة أخرى قبل أن نعلن الفشل
            try:
                modelstore.drop(store_key(item))
                p2 = modelstore.materialize(store_key(item), ext)
                ok = bool(p2) and os.path.isfile(p2) and os.path.getsize(p2) == size
                if ok:
                    p = p2
            except Exception as e:
                logs.catch(e, 'models.ensure.retry')
                # ملف على القرص باسمه الحقيقي: وجوده يكفيه هنا (الفحص بالحجم في تدفق التنزيل
                # وفي فحص ما قبل التشغيل)، لأن ملفات قديمة كتير حجمها المسجّل مش مطابق.
    why = ''
    if not ok:
        why = 'الحجم غير مطابق' if (p and os.path.isfile(p)) else 'غير موجود'
    try:
        got = os.path.getsize(p) if (p and os.path.isfile(p)) else 0
        logs.info('فك تشفير النموذج: المسار=%s | الحجم=%d | موجود=%s%s'
        % (p or '-', got, 'نعم' if ok else 'لا',
        (' | السبب=%s' % why) if why else ''))
    except Exception as e:
        logs.catch(e, 'models.ensure.log')
    return (p if ok else ''), why


def is_data_file(item):
    """ملف بيانات (json/txt)؟ دي بقت جوّه data.dat مش على القرص."""
    return str(item.get('name') or '').lower().endswith(DATA_EXT)


def mark_store(items, tool_key=''):
    """يعلّم ملفات النموذج الكبيرة إنها تتخزن مشفّرة (لو الأداة مفعّلة)."""
    out = []
    for f in items:
        g = dict(f)
        name = str(g.get('name') or '').lower()
        if (tool_key in STORE_TOOLS or not tool_key) and not name.endswith(DATA_EXT):
            g['store'] = True
        out.append(g)
    return out


def only_binaries(items):
    """الملفات اللي لسه بتنزل فعلًا: النماذج الكبيرة بس."""
    return [f for f in items if not is_data_file(f)]


def store_key(item):
    """اسم التخزين للملف: المخصّص للصوت أولاً، فلا تتصادم ملفات الأصوات المتشابهة.

    كل الأصوات فيها ملفات بنفس الأسماء وبصمات مختلفة،
    فالتخزين بالاسم وحده كان يجعل صوتًا واحدًا يغطي على الباقي، والبرنامج يقول
    «غير منزّل» لصوت منزّل فعلاً.
    """
    return str(item.get('store_name') or item.get('name') or '')


def plain_path(item):
    """مكان الملف باسمه الحقيقي على القرص (المسار الاحتياطي لما المخزن ما يقبلوش)."""
    return str(item.get('path') or os.path.join(model_dir(), str(item.get('name') or '')))


def store_have(item):
    """الفحص على المخزن نفسه: الاسم المخصّص أولاً، ثم الاسم القديم للتوافق.

    ٢.٣.٢٠١: ولو المخزن ما خدش الملف (زي ملف أكبر من ٦٤ ميجا ومكتبة التشفير
    السريعة غير متاحة)، الملف بيتحفظ باسمه الحقيقي على القرص — ويُحسب منزّلًا
    من هناك. قبل كده كان الفحص على المخزن وحده، فالصوت المنزّل كان يبان ناقص.
    """
    keys = [store_key(item)]
    name = str(item.get('name') or '')
    if name and name not in keys:
        keys.append(name)
    for k in keys:
        if not k:
            continue
        try:
            if modelstore.have(k, item.get('size'), item.get('sha256')):
                return True
        except Exception as e:
            logs.catch(e, 'models.store_have')
    try:
        size = int(item.get('size') or 0)
        p = plain_path(item)
        if os.path.isfile(p) and (not size or os.path.getsize(p) == size):
            return True
    except Exception as e:
        logs.catch(e, 'models.store_have.plain')
    return False


def _missing_of(items):
    """الناقص فعلًا من قائمة ملفات، من المخزن المشفّر أو من القرص."""
    out = []
    for f in only_binaries(items):
        if f.get('store'):
            if not store_have(f):
                out.append(f)
            continue
        p = f.get('path') or os.path.join(model_dir(), f['name'])
        if not (os.path.isfile(p) and os.path.getsize(p) == int(f['size'])):
            out.append(f)
    return out


def plan_missing(tool_key):
    """الملفات الناقصة فعلًا (بالحجم) من خطة الأداة، من غير ملفات البيانات."""
    return _missing_of(only_binaries(download_items(tool_key)))


def stt_complete():
    return not plan_missing('transcribe')


def engine_dir(name):
    """مجلد ملفات محرك الأصوات (الملف والإعداد والتشكيل)."""
    return os.path.join(paths.data_dir(), 'engines', str(name or 'gguf'))


def tashkeel_dir():
    return os.path.join(paths.models_dir(), 'tashkeel')


def catt_items(spec=None):
    """ملفات CATT-EO المطلوبة من المواصفات اللي بيبعتها الكود، أو [] لو مفيش.

    ملفات التشكيل تُنزَّل وتُقرأ كملفات عادية في مجلد التشكيل: محرك CATT يقرأها
    من مسارها على القرص، فلا تُخزَّن مشفّرة.
    """
    spec = spec or {}
    files = spec.get('files') or []
    base = str(spec.get('base') or '')
    if not (files and base):
        return []
    d = tashkeel_dir()
    out = []
    for n, sz, h in files:
        it = _item(base + n, os.path.join(d, n), sz, h)
        out.append(it)
    return out


def plain_hash(path):
    """بصمة SHA-256 لملف على القرص، أو نص فاضي لو تعذّرت القراءة."""
    try:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b''):
                h.update(chunk)
        return h.hexdigest()
    except Exception as e:
        logs.catch(e, 'models.plain_hash')
        return ''


def plain_ok(item):
    """ملف عادي موجود وبالحجم والبصمة المسجّلين."""
    try:
        p = plain_path(item)
        if not os.path.isfile(p):
            return False
        size = int(item.get('size') or 0)
        if size and os.path.getsize(p) != size:
            return False
        want = str(item.get('sha256') or '')
        if want and plain_hash(p) != want:
            return False
        return True
    except Exception as e:
        logs.catch(e, 'models.plain_ok')
        return False


def catt_missing(spec=None):
    """ملفات CATT-EO الناقصة على الجهاز: فحص الملف العادي بالحجم والبصمة."""
    out = []
    for f in catt_items(spec):
        try:
            if not plain_ok(f):
                out.append(f)
        except Exception as e:
            logs.catch(e, 'models.catt_missing')
            out.append(f)
    return out


