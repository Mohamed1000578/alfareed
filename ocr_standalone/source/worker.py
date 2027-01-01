"""عامل التنفيذ: عملية بايثون منفصلة بتعمل الشغل التقيل وبتكتب التقدم في ملف.

بيتعامل مع كل أنواع الأدوات: pymss (فصل وتنضيف)، ffmpeg (صيغ وصمت)،
DeepFilterNet3. أي استثناء بيتكتب في التقدم كـfatal.
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback

# مؤقتات الوظيفة: نفس المسار في تشغيل السكربت المباشر وفي `-m alf.worker`
try:
    from . import tempdirs
    from . import logs as _logs
except ImportError: # تشغيل مباشر
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import tempdirs
    from alf import logs as _logs

    # اسم مختصر: بعض الدوال بتكتب `logs.info` مباشرة، ولازم الاسم يكون معرّفًا
    # على مستوى الموديول، وإلا الدالة تفشل بـNameError وقت التشغيل الحقيقي.
logs = _logs


def emit(path, obj):
    try:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(obj, ensure_ascii=False) + '\n')
            f.flush()
    except Exception as e:
    # كان بلاع صامت: لو الكتابة في ملف التقدم فشلت، الشاشة
    # كانت بتقف من غير نسبة ومحدش يعرف. الفشل بيتكتب في السجل.
        try:
            from alf import logs as _lg
            _lg.info('تعذّر كتابة حدث التقدم (worker.emit): %s' % e)
        except Exception:
            pass


class _Tail(object):
    """بيفضل آخر جزء من كلام المحرك، **وبيكتب كل سطر في السجل وقت وصوله**.

    السجل لازم يقول إن المحرك شغال فعلاً، مش يستنى لحد ما يفشل.
    """

    def __init__(self, limit=4000, on_pct=None):
        self.limit = limit
        self.text = ''
        self._buf = ''
        self.on_pct = on_pct
        self.last_pct = -1.0

    def _take_pct(self, line):
        """يقرا النسبة من سطر مثل Total progress: 37%|###| ويبلّغ بيها."""
        if self.on_pct is None:
            return
        try:
            import re as _re
            hits = _re.findall(r'(\d{1,3})%', line)
            if not hits:
                return
            val = float(hits[-1])
            if 0.0 <= val <= 100.0 and val > self.last_pct + 0.01:
                self.last_pct = val
                from alf import logs as _lg
                _lg.progress('تقدم من سطر المحرك: %s%% (%s)' % (val, line.strip()[:80]))
                self.on_pct(val)
        except Exception as e:
            from alf import logs as _lg
            _lg.catch(e, 'worker.tail.pct')


    def write(self, s):
        try:
            s = str(s)
            self.text = (self.text + s)[-self.limit:]
            self._buf += s.replace('\r', '\n')
            while '\n' in self._buf:
                line, self._buf = self._buf.split('\n', 1)
                if line.strip():
                    self._take_pct(line)
                    try:
                        from alf import logs as _lg
                        _lg.info('المحرك: ' + line.strip()[:300])
                    except Exception:
                        pass
            return len(s)
        except Exception:
            return 0

    def flush(self):
        pass

    def isatty(self):
    # tqdm بيطفي الشريط لو المخرج مش طرفية، وده كان بيمنع أي نسبة توصلنا
        return True


        # لاحقة عربية لكل ناتج حسب اسم الملف الذي كتبه المحرك
STEM_AR = (('vocals', 'صوت'), ('other', 'موسيقى'), ('instrumental', 'موسيقى'),
('no_vocals', 'موسيقى'), ('music', 'موسيقى'))

# لاحقة الناتج الثاني لكل أداة: نفس أسماء الواجهة بالحرف (TOOL_SECOND_LABEL)
SECOND_AR = {'fast': 'موسيقى', 'dereverb': 'صدى', 'dereverb2': 'تردد',
'breath': 'أنفاس', 'denoise': 'ضجيج', 'silence': 'صوت بدون صمت'}


def _tool_stem_pair(tool_key):
    """(اسم الستيم الذي يبقى، اسم الستيم الذي يُفصل) من كتالوج الأداة."""
    try:
        from alf import models
        if tool_key == 'fast':
            spec = models.SEP
        else:
            spec = (models.CLEANUP or {}).get(tool_key) or {}
        stem = str(spec.get('stem') or '')
        if '/' in stem:
            keep, drop = stem.split('/', 1)
            return keep.strip().lower(), drop.strip().lower()
    except Exception:
        pass
    return '', ''


def _stem_suffix(name, tool_key=''):
    """اللاحقة العربية المناسبة لاسم ملف ناتج المحرك، أو '' لو ليس معروف.

    الدرس من الميدان: نواتج إزالة الأنفاس كانت بأسماء المحرك («Breath» و«No Breath»)،
    فما كانتش تتصنّف، والواجهة كانت بتعطي الصفوف أدوارها بالترتيب — فبيتبدّلوا.
    دلوقتي التصنيف من اسم الستيم اللي في كتالوج الأداة نفسه، لا من ترتيب الملفات.
    """
    low = os.path.splitext(str(name or ''))[0].lower()
    keep, drop = _tool_stem_pair(tool_key)
    if drop:
    # الستيم اللي يبقى أولًا: No Breath جواه كلمة Breath، فالفحص بالترتيب مهم
        if keep and keep in low:
            return 'صوت'
        if drop in low:
            return SECOND_AR.get(tool_key) or ''
    for key, word in STEM_AR:
        if key in low:
            return word
    return ''


def _safe_pct(on_pct, done, total):
    """نسبة من شريط تقدم، من غير ما نوقع لو الأرقام ليس سليمة."""
    try:
        d = float(done or 0)
        t = float(total or 0)
        if t > 0 and on_pct is not None:
            on_pct(100.0 * d / t)
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.tqdm_pct')


def _make_reporting_tqdm(base, on_pct):
    """صنف tqdm بيبلّغ شاشتنا بكل تحديث تقدم، أيا كان مكان الشريط في المحرك."""

    class ReportingTqdm(base):
        def update(self, n=1):
            out = base.update(self, n)
            _safe_pct(on_pct, getattr(self, 'n', 0), getattr(self, 'total', 0))
            return out

        def refresh(self, *a, **k):
            out = base.refresh(self, *a, **k)
            _safe_pct(on_pct, getattr(self, 'n', 0), getattr(self, 'total', 0))
            return out

    return ReportingTqdm


def _install_tqdm_hook(on_pct):
    """يلف tqdm قبل استيراد المحرك: أي شريط بيظهر في أي مكان يبعت نسبة.

    لازم يتنفّذ قبل `import pymss.cli`، لأن المحرك بيعمل `from tqdm import tqdm`
    وقت الاستيراد، فلو لفّيناه بعد كده مش هيشوف اللفة.
    """
    wrapped = []
    try:
        import tqdm as _tqdm
        import tqdm.std as _std
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.tqdm_import')
        return wrapped
    cls = _make_reporting_tqdm(_std.tqdm, on_pct)
    targets = [(_std, 'tqdm'), (_tqdm, 'tqdm')]
    try:
        import tqdm.auto as _auto
        targets.append((_auto, 'tqdm'))
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.tqdm_auto')
    for mod, name in targets:
        try:
            setattr(mod, name, cls)
            wrapped.append(getattr(mod, '__name__', name))
        except Exception as e:
            from alf import logs as _lg
            _lg.catch(e, 'worker.tqdm_wrap')
    return wrapped


def _find_outputs(root, since=0.0, exclude=()):
    """كل ملفات الصوت تحت `root` بأي عمق، بعد وقت `since`، بلا ملفات الإدخال.

    المحرك مع `--save-as-folder` بيكتب في مجلد فرعي باسم الملف، وممكن يكتب في
    جذر مجلد العمل أو في `out` أو في أي عمق تاني. فالبحث استدعائي على مجلد
    العمل كله، مش على مسار ثابت.
    """
    from alf import logs as _lg
    out = []
    skip = set()
    for path in exclude:
        if not path:
            continue
        try:
            skip.add(os.path.realpath(str(path)))
        except Exception:
            skip.add(str(path))
    try:
        for dirpath, dirs, files in os.walk(root):
            for name in sorted(files):
                if not name.lower().endswith(AUDIO_EXTS):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    real = os.path.realpath(full)
                except Exception:
                    real = full
                if real in skip:
                    continue
                if _mtime(full) < (since - 1.0):
                    continue
                try:
                    if os.path.getsize(full) <= 0:
                        continue
                except OSError:
                    continue
                out.append(full)
    except Exception as e:
        _lg.catch(e, 'worker.find_outputs')
    return sorted(out)


def _rename_produced(files, input_path, tool_key=''):
    """يسمّي نواتج المحرك باسم الملف الأصلي + اللاحقة العربية، ويرجّع المسارات الجديدة."""
    from alf import logs as _lg
    base = os.path.splitext(os.path.basename(str(input_path or '')))[0].strip() or 'الناتج'
    out = []
    renamed = 0
    for path in files:
        name = os.path.basename(path)
        word = _stem_suffix(name, tool_key)
        if not word:
            out.append(path)
            continue
        ext = os.path.splitext(name)[1] or '.wav'
        new_path = os.path.join(os.path.dirname(path), '%s - %s%s' % (base, word, ext))
        try:
            os.replace(path, new_path)
            renamed += 1
            out.append(new_path)
        except Exception as e:
            _lg.catch(e, 'worker.rename_produced')
            out.append(path)
    if renamed:
        _lg.info('مرحلة: سُمّي %d ملف ناتج باسم الملف الأصلي' % renamed)
    return out


MOVE_RETRIES = 3
MOVE_WAIT = 0.5


def _unique_target(dst_dir, name):
    """أول اسم غير موجود في المجلد: «X (2).wav» ثم «X (3).wav» …"""
    base, ext = os.path.splitext(name)
    i = 2
    while i < 100:
        cand = os.path.join(dst_dir, '%s (%d)%s' % (base, i, ext))
        if not os.path.exists(cand):
            return cand
        i += 1
    return None


def _save_one(src_f, dst_dir):
    """يحفظ ملف ناتج واحد في مجلد الحفظ، ويرجّع (الحالة، المسار النهائي).

    الحالة: 'same' حُفظ بنفس الاسم، 'renamed' حُفظ باسم جديد لأن الاسم مشغول،
    'failed' ما قدرناش نحفظه. النسخ بيحصل الأول وبعد نجاحه يُحذف المصدر،
    فمفيش ناتج بيضيع لو الحفظ فشل.
    """
    try:
        from alf import logs as _lg0
        _lg0.info('كتابة ملف: المسار=%s | المستدعي=_save_one | السبب=نقل ناتج المحرك من مجلد العمل'
        % os.path.join(dst_dir, os.path.basename(src_f)))
    except Exception:
        pass
    from alf import logs as _lg
    name = os.path.basename(src_f)
    dst_f = os.path.join(dst_dir, name)
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except Exception as e:
        _lg.catch(e, 'worker.save.mkdir')

    def _copy_to(target):
        part = target + '.part'
        shutil.copyfile(src_f, part)
        try:
            os.replace(part, target)
        except Exception:
            try:
                os.remove(part)
            except Exception:
                pass
            raise
        try:
            os.remove(src_f)
        except Exception:
            pass

    last = None
    for attempt in range(MOVE_RETRIES + 1):
        try:
            _copy_to(dst_f)
            return 'same', dst_f
        except PermissionError as e:
            last = e
            _lg.info('مرحلة: الملف مُغلق أو مفتوح في برنامج آخر (محاولة %d من %d): %s'
            % (attempt + 1, MOVE_RETRIES + 1, dst_f))
        except Exception as e:
            last = e
            _lg.catch(e, 'worker.save.copy')
            break
        if attempt < MOVE_RETRIES:
            time.sleep(MOVE_WAIT)
    alt = _unique_target(dst_dir, name)
    if alt:
        for attempt in range(MOVE_RETRIES + 1):
            try:
                _copy_to(alt)
                return 'renamed', alt
            except Exception as e:
                last = e
                if attempt < MOVE_RETRIES:
                    time.sleep(MOVE_WAIT)
    _lg.info('مرحلة: تعذّر حفظ الناتج %s | السبب: %s' % (dst_f, last))
    return 'failed', dst_f


def _save_outputs(files, dst_dir):
    """يحفظ كل النواتج، ويرجّع (المحفوظة [(المسار، تغيّر الاسم)]، الفاشلة [الأسماء])."""
    from alf import logs as _lg
    saved = []
    failed = []
    for src_f in files:
        status, final = _save_one(src_f, dst_dir)
        if status == 'failed':
            failed.append(os.path.basename(final))
        else:
            saved.append((final, status == 'renamed'))
    if saved:
        _lg.info('مرحلة: حُفظ %d ملف في مجلد الحفظ: %s'
        % (len(saved), ' | '.join(p for p, _r in saved)))
    if failed:
        _lg.info('مرحلة: تعذّر حفظ %d ملف: %s' % (len(failed), ' | '.join(failed)))
    return saved, failed


def _mtime(path):
    """وقت تعديل الملف بالثواني، أو صفر لو ليس موجود."""
    try:
        return float(os.path.getmtime(path))
    except Exception:
        return 0.0


def _log_tree(folder, label):
    """يكتب في السجل كل ملف في مجلد بحجمه، لكي نعرف المحرك كتب فين بالظبط."""
    from alf import logs as _lg
    try:
        rows = []
        for root, dirs, files in os.walk(folder):
            for name in sorted(files):
                full = os.path.join(root, name)
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = -1
                rows.append('%s (%d بايت)' % (os.path.relpath(full, folder), size))
        if rows:
            _lg.info('%s: %d ملف — %s' % (label, len(rows), ' | '.join(rows[:40])))
        else:
            _lg.info('%s: لا توجد ملفات (%s)' % (label, folder))
        return rows
    except Exception as e:
        _lg.catch(e, 'worker.log_tree')
        return []


def _out_files(folder):
    """ملفات الصوت الموجودة في مجلد الناتج، بما فيها المجلدات الفرعية."""
    out = []
    try:
        for root, dirs, files in os.walk(folder):
            for f in files:
                if f.lower().endswith(AUDIO_EXTS):
                    out.append(os.path.join(root, f))
    except Exception:
        pass
    return out


def write_store(data_dir, model_dir):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import models
    entries = []
    for e in models.registry_entries():
        entries.append(e)
        # تشخيص: أي اسم متوقع ومش في السجل، وليه
    try:
        from alf import logs as _lg
        have = {str(e.get('name')) for e in entries}
        for name in models.registry_names():
            if name in have:
                continue
            _lg.error('سجل النماذج: مدخل ناقص | الاسم=%s | المخزن=%s'
            % (name, models.store_state(name)))
    except Exception as e:
        from alf import logs as _lg2
        _lg2.catch(e, 'worker.write_store.diag')
    path = os.path.join(data_dir, 'user_models.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'models': entries}, f, ensure_ascii=False, indent=1)
    return path


AUDIO_EXTS = ('.wav', '.mp3', '.flac', '.m4a', '.opus', '.aiff')


_RB = None


def _filters(job, for_tts=False):
    """فلتر واحد اختياري: سرعة الصوت. الحدّة وضبط المستوى اتشالوا بقرار المستخدم."""
    out = []
    try:
        speed = float(job.get('speed') or 100) / 100.0
    except Exception:
        speed = 1.0
    if for_tts and abs(speed - 1.0) > 0.001:
        out.append('atempo=%.4f' % max(0.5, min(2.0, speed)))
    return out


def _sample_rate(path):
    """تردد العينات الحالي للملف، لكي الضبط ما يغيّرش تردد الناتج."""
    try:
        from alf import ffmpeg as ff
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-i', path])
        import re as _re
        m = _re.search(r'(\d+) Hz', se or so or '')
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return 0


def _apply(path, filters, prog):
    """تطبيق فلاتر على ملف في مكانه. لو فشلت، الملف الأصلي بيفضل مثل ما هو."""
    if not filters:
        return True
    from alf import ffmpeg as ff
    tmp = path + '.post.wav'
    rate = _sample_rate(path)
    extra = ['-ar', str(rate)] if rate else []
    rc, so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-i', path,
    '-af', ','.join(filters), '-c:a', 'pcm_s16le'] + extra + [tmp])
    if rc != 0 or not (os.path.isfile(tmp) and os.path.getsize(tmp) > 1024):
        emit(prog, {'event': 'stage', 'msg': 'لم يعمل تحسين الصوت على %s: %s'
        % (os.path.basename(path), (se or '')[-200:])})
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    os.replace(tmp, path)
    return True


def _model_yaml_name(model_key):
    """اسم ملف إعدادات النموذج من جدول النماذج."""
    try:
        from alf import models as _m
        if model_key == _m.SEP['key']:
            return _m.SEP['yaml']
        for one in _m.CLEANUP.values():
            if one.get('key') == model_key:
                return one.get('yaml') or ''
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'diag.yaml_name')
    return ''


def _engine_diag(job):
    """سطر تشخيص في السجل قبل تشغيل المحرك: المعالج، خيوط torch، الذاكرة، وإعدادات النافذة.

    الفايدة: أي بلاغ عن البطء يتفسّر من السجل مباشرة بدل التخمين.
    """
    from alf import logs as _lg
    try:
        import re as _re
        cpu = os.cpu_count()
        thr = inter = '?'
        try:
            import torch
            thr = torch.get_num_threads()
            try:
                inter = torch.get_num_interop_threads()
            except Exception as e:
                _lg.catch(e, 'diag.interop')
        except Exception as e:
            _lg.catch(e, 'diag.torch')
        ram = '?'
        try:
            from alf import win as _win
            ram = _win.free_ram_mb()
        except Exception as e:
            _lg.catch(e, 'diag.ram')
        envs = ' '.join('%s=%s' % (k, os.environ.get(k, '-'))
        for k in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS'))
        _lg.info('تشخيص المحرك: أنوية المعالج %s | خيوط torch %s/%s | ذاكرة متاحة %s ميجا | %s'
        % (cpu, thr, inter, ram, envs))
        chunk = ov = batch = '?'
        name = _model_yaml_name(job.get('model'))
        if name:
            txt = _model_yaml_text(job)
            if txt:
                m = _re.search(r'chunk_size:\s*(\d+)', txt)
                if m:
                    chunk = int(m.group(1))
                m = _re.search(r'num_overlap:\s*(\d+)', txt)
                if m and chunk != '?':
                    ov = chunk - chunk // int(m.group(1))
                m = _re.search(r'batch_size:\s*(\d+)', txt)
                if m:
                    batch = int(m.group(1))
        if chunk != '?':
            _lg.info('تشخيص النافذة: الحجم %s عينة (%.2f ثانية) | التداخل %s عينة (%.2f ثانية) '
            '| الخطوة %.2f ثانية | batch الافتراضي %s'
            % (chunk, chunk / 44100.0, ov,
            (ov if ov != '?' else 0) / 44100.0,
            (chunk - (ov if ov != '?' else 0)) / 44100.0, batch))
        else:
            _lg.info('تشخيص النافذة: إعدادات النموذج غير مقروءة')
    except Exception as e:
        _lg.catch(e, 'diag')


        # ---------------- المحرك: المسار، النافذة، والنموذج المحمّل ----------------
_SEP_CACHE = {'key': None, 'sep': None}
_SEP_FORCE = {'new': False}


def _ensure_bin_path():
    """يحط مجلد bin (اللي فيه ffmpeg) على مسار العملية، عشان المحرك يشوفه.

    من غير ده pymss بيقول «FFmpeg is not installed» مع إن الملف جوه البرنامج.
    """
    try:
        from alf import logs as _lg
        from alf import paths as _p
        b = _p.bin_dir()
        if not b or not os.path.isdir(b):
            return
        old = os.environ.get('PATH') or ''
        if b.lower() not in old.lower():
            os.environ['PATH'] = (b + os.pathsep + old) if old else b
        exe = _p.ffmpeg_path()
        if os.path.isfile(exe):
            os.environ.setdefault('FFMPEG_BINARY', exe)
            os.environ.setdefault('IMAGEIO_FFMPEG_EXE', exe)
        _lg.timing('مجلد bin على المسار: ' + b)
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.bin_path')


def _model_yaml_text(job):
    """نص ملف إعدادات النموذج: من المخزن المشفّر أولًا، ثم من القرص.

    ملف الـyaml بقى جوّه المخزن المشفّر زي أي إعداد تاني، فقراءته من مجلد
    النموذج وحدها كانت بترجع فاضي وتخلّي حساب التداخل يقع على رقم ثابت.
    """
    name = _model_yaml_name(job.get('model'))
    if not name:
        return ''
    try:
        from alf import modelstore
        if modelstore.exists(name):
            got = modelstore.materialize(name, '.yaml')
            if got:
                with open(got, encoding='utf-8', errors='replace') as f:
                    return f.read()
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.yaml.store')
    path = os.path.join(str(job.get('model_dir') or ''), name)
    try:
        if os.path.isfile(path):
            with open(path, encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.yaml.disk')
    return ''


def _model_chunk_samples(job):
    """حجم النافذة من ملف إعدادات النموذج، لكي نحسب التداخل منه ليس من رقم ثابت."""
    try:
        import re as _re
        txt = _model_yaml_text(job)
        if not txt:
            return 0
        m = _re.search(r'chunk_size:\s*(\d+)', txt)
        return int(m.group(1)) if m else 0
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.chunk')
        return 0


def _patch_last_window():
    """١٫٢٫٤٣: آخر نافذة في الفصل تبقى كاملة.

    المحرك بيبدأ نوافذه من شبكة ثابتة، فآخر نافذة تطلع أقصر من نافذة الملف
    وتتحشى أصفارًا، فيرجع آخر جزء من الملف صمتًا أو ضعيفًا. الإصلاح: آخر نافذة
    تبدأ من (طول الملف − النافذة)، فتبقى كاملة ومتراكبة مع اللي قبلها، والتجميع
    يقسّم على مجموع الأوزان (المحرك بيجمعه في العدّاد أصلًا).
    """
    from alf import logs as _lg
    try:
        from pymss import utils as U
        if getattr(U, '_alfareed_last_window', False):
            return True
        orig = U._build_chunk_plan

        def plan(total_length, chunk_size, step, fade_size):
            starts, windows = orig(total_length, chunk_size, step, fade_size)
            try:
                if total_length > chunk_size and starts:
                    last = total_length - chunk_size
                    keep = [s for s in starts if s <= last]
                    if not keep or keep[-1] != last:
                        keep.append(last)
                    if keep != starts:
                        normal = U._getWindowingArray(chunk_size, fade_size)
                        _copy = getattr(normal, 'clone', None) or getattr(normal, 'copy')
                        windows = []
                        for s in keep:
                            length = min(chunk_size, total_length - s)
                            if s != 0 and s + length < total_length:
                                windows.append(normal)
                                continue
                            w = _copy()
                            if s == 0:
                                w[:fade_size] = 1
                            if s + length >= total_length:
                                w[max(0, length - fade_size):length] = 1
                            windows.append(w)
                        starts = keep
            except Exception as e:
                _lg.catch(e, 'worker.last_window')
            return starts, windows

        U._build_chunk_plan = plan
        U._alfareed_last_window = True
        _lg.info('الفصل: آخر نافذة تبدأ من (الطول − النافذة) لتبقى كاملة')
        return True
    except Exception as e:
        _lg.catch(e, 'worker.patch_last_window')
        return False


def _overlap_samples(job):
    """التداخل بين النوافذ: ٥٪ من النافذة زي توصية المحرك نفسه.

    التداخل الافتراضي في النموذج ٥٠٪، وده معناه إن كل ثانية صوت بتتحسب مرتين.
    خمسة بالمئة بتقلل الشغل للنصف تقريبًا من غير فرق مسموع في الغالب.
    """
    try:
        want = str(job.get('overlap') or '').strip()
        if want:
            return max(0, int(float(want)))
        chunk = _model_chunk_samples(job)
        if chunk <= 0:
        # احتياطي فقط لو حجم النافذة غايب فعلًا: ٥٪ من نافذة نموذج الفصل (881559)
            from alf import logs as _lg
            _lg.info('التداخل: حجم النافذة غير معروف، واستُخدم الاحتياطي 44077 عينة')
            return 44077
        return max(4410, int(chunk * 0.05))
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.overlap')
        return 44077


def _audio_seconds(path):
    """طول الملف بالثواني من ffmpeg، ومن غير أي مكتبة إضافية."""
    try:
        from alf import ffmpeg as ff
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-i', path])
        import re as _re
        m = _re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', (se or '') + (so or ''))
        if not m:
            return 0.0
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        return 0.0


def _mb(path):
    try:
        return os.path.getsize(path) / (1024.0 * 1024.0)
    except Exception:
        return 0.0


class _KeepOpen(object):
    """غلاف حوالين الفاصل: بيدخّله في «with» من غير ما يقفله في الآخر.

    pymss بيقفل النموذج ويفرّغه بعد كل عملية، فكل تشغيل كان بيدفع تمن تحميل
    النموذج من جديد. الغلاف ده بيخلي النموذج يفضل محمّل للعمليات اللي بعدها.
    """

    def __init__(self, sep):
        self.sep = sep

    def __enter__(self):
        return self.sep

    def __exit__(self, *a):
        return False


def _retune_sep(sep, k):
    """يظبط إعدادات الفاصل المحفوظ على الوظيفة الجديدة (مجلد الحفظ والتقدم)."""
    instrs = list(getattr(getattr(sep.config, 'training', None), 'instruments', []) or [])
    sd = k.get('store_dirs')
    if isinstance(sd, str):
        sd = dict((i, sd) for i in instrs)
    if isinstance(sd, dict) and sd:
        sep.store_dirs = sd
    dirs = [v for v in (sep.store_dirs or {}).values() if v]
    sep.save_as_folder = bool(k.get('save_as_folder') and len(set(dirs)) <= 1)
    if k.get('output_format'):
        sep.output_format = str(k.get('output_format'))
    if k.get('audio_params'):
        sep.audio_params = k.get('audio_params')
    sep.progress_callback = k.get('progress_callback')
    if k.get('logger') is not None:
        sep.logger = k.get('logger')
    if 'use_tta' in k:
        sep.use_tta = bool(k.get('use_tta'))
    if k.get('inference_params'):
        sep.inference_params = k.get('inference_params')
        try:
            sep.output_normalize = bool(sep.inference_params.get('normalize', False))
        except Exception:
            pass


def _install_sep_cache(cli):
    """بيلفّ create_separator بحيث النموذج يتحمّل مرة واحدة ويُعاد استخدامه."""
    from alf import logs as _lg
    orig = getattr(cli, '_alfareed_orig_create', None)
    if orig is None:
        orig = getattr(cli, 'create_separator', None)
        if orig is None:
            return
        cli._alfareed_orig_create = orig

    def factory(*a, **k):
        if _SEP_FORCE.get('new'):
            _SEP_CACHE.update({'key': None, 'sep': None})
            t = time.time()
            sep = orig(*a, **k)
            _lg.timing('تحميل النموذج (نسخة جديدة): %.1f ثانية' % (time.time() - t))
            return _KeepOpen(sep)
        key = (a[0] if a else k.get('model_name'), k.get('model_dir'), k.get('device'))
        sep = _SEP_CACHE.get('sep')
        if sep is not None and _SEP_CACHE.get('key') == key:
            try:
                _retune_sep(sep, k)
                _lg.timing('إعادة استخدام النموذج المحمّل (بدون تحميل جديد)')
                return _KeepOpen(sep)
            except Exception as e:
                _lg.catch(e, 'worker.sep.reuse')
                _SEP_CACHE.update({'key': None, 'sep': None})
        t = time.time()
        sep = orig(*a, **k)
        _lg.timing('تحميل النموذج: %.1f ثانية' % (time.time() - t))
        _SEP_CACHE.update({'key': key, 'sep': sep})
        return _KeepOpen(sep)

    cli.create_separator = factory


def _log_rate(state, done, total, t0):
    """سطر معدل السرعة كل ١٠٪: ثواني معالجة لكل ثانية صوت."""
    try:
        from alf import logs as _lg
        d = float(done or 0)
        pct = (100.0 * d / float(total)) if total else 0.0
        if pct < state['next']:
            return
        state['next'] = (int(pct / 10) + 1) * 10
        spent = time.time() - t0
        rate = (spent / d) if d > 0 else 0.0
        _lg.info('سرعة المحرك: %.0f%% | منقضي %.1f ثانية | معدل %.2f ثانية معالجة '
        'لكل ثانية صوت' % (pct, spent, rate))
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.rtf')


BATCH_SIZE = 1


def _speed_line(files, seconds):
    """سطر واحد لمقارنة السرعة بين بناءين: الخيوط والدفعة والزمن وبصمة الناتج."""
    import hashlib
    try:
        import torch
        threads = int(torch.get_num_threads())
    except Exception:
        threads = int(os.cpu_count() or 0)
    digest = ''
    for path in (files or []):
        try:
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for block in iter(lambda: f.read(1 << 20), b''):
                    h.update(block)
            digest = h.hexdigest()[:16]
            break
        except Exception:
            continue
    return ('تسريع: خيوط=%d | دفعة=%d | زمن=%.1f | بصمة الناتج=%s'
    % (threads, BATCH_SIZE, float(seconds or 0.0), digest or 'لا يوجد'))


def _pin_threads():
    """يضبط عدد خيوط torch ويكتب النتيجة في السجل.

    خيط واحد على جهاز بثمانية أنوية معناه بطء يقارب ثمانية أضعاف، ومحدش يشوفه.
    القيمة الافتراضية عند torch هي عدد الأنوية الفيزيائية، بس بنتأكد منها ونسجلها.
    """
    from alf import logs as _lg
    try:
        cores = os.cpu_count() or 1
        want = max(1, int(cores))
        for k in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
            if not os.environ.get(k):
                os.environ[k] = str(want)
        import torch
        before = int(torch.get_num_threads())
        if before != want:
            try:
                torch.set_num_threads(want)
            except Exception as e:
                _lg.catch(e, 'worker.threads.set')
        try:
            torch.set_num_interop_threads(1)
        except Exception:
            pass
        try:
        # استدلال فقط: لا حساب تدرّج ولا رسم بياني محفوظ
            torch.set_grad_enabled(False)
        except Exception as e:
            _lg.catch(e, 'worker.threads.grad')
        _lg.info('خيوط المحرك: %d قبل | %d بعد | أنوية المعالج %d | OMP=%s'
        % (before, int(torch.get_num_threads()), cores,
        os.environ.get('OMP_NUM_THREADS')))
        _lg.timing('ضبط خيوط torch على %d' % int(torch.get_num_threads()))
    except Exception as e:
        _lg.catch(e, 'worker.threads')


def _sync_user_models(store):
    """يوصل سجل النماذج للمحرك، ويمسح أي فهرس قديم محفوظ.

    الدرس من الميدان: «Unknown pymss model: dereverb_echo». الاسم صح ومسجَّل، لكن
    المحرك بيفهرس سجل النماذج أول مرة ويحتفظ بالفهرس، فنموذج نزل بعد كده يفضل
    مجهول عنده. كمان المسار الافتراضي بيتقري وقت تحميل المكتبة، فلو المكتبة
    اتحملت قبل ظبط المتغير يفضل على مسار قديم. هنا بنظبط الاتنين صريح.
    """
    from alf import logs as _lg
    os.environ['PYMSS_USER_MODELS'] = store
    try:
        from pymss import user_models as _um
        try:
            import pathlib as _pl
            _um.DEFAULT_USER_MODELS_PATH = _pl.Path(store)
        except Exception as e:
            _lg.catch(e, 'worker.sync_models.path')
        for _name in ('load_user_models', '_user_model_index'):
            _fn = getattr(_um, _name, None)
            if _fn is not None and hasattr(_fn, 'cache_clear'):
                _fn.cache_clear()
        _lg.info('سجل النماذج: وُصل للمحرك ومسح الفهرس القديم | المسار=%s' % store)
        return True
    except Exception as e:
        _lg.catch(e, 'worker.sync_models')
        return False


def _model_name_known(name, prog):
    """هل المحرك يعرف اسم النموذج فعلًا؟ فحص قبل أي تشغيل، برسالة عربية واضحة."""
    from alf import logs as _lg
    try:
        from pymss import model_registry as _reg
        _reg.get_model_entry(name)
        return True
    except Exception as e:
        state = 'غير معروف'
        try:
            from alf import models as _m
            state = _m.store_state(str(name))
        except Exception as e2:
            _lg.catch(e2, 'worker.model_state')
        try:
            _lg.error('سجل النماذج: الاسم غير معروف للمحرك | الاسم=%s | المخزن=%s | %s'
            % (name, state, e))
        except Exception as e3:
            _lg.catch(e3, 'worker.model_known.log')
        try:
            emit(prog, {'event': 'fatal',
            'msg': 'ملف مطلوب غير موجود. أعد التنزيل من الإعدادات.'})
        except Exception as e4:
            _lg.catch(e4, 'worker.model_known.emit')
        return False


def _verify_model_paths(store, prog):
    """يتأكد إن كل ملف نموذج في سجل المحرك موجود على القرص وبالحجم الصحيح.

    درس من الميدان: المحرك رجع «نموذج فاصل الكراكات غير موجود» والمسار كان
    داخل مجلد فكّ مؤقت اختفى. الفحص هنا يعيد الفك مرة واحدة، ولو لسه ناقص
    يقول اسم الملف وحجمه المتوقع في رسالة عربية واضحة، بدل فشل غامض.
    """
    import json as _json
    try:
        with open(store, encoding='utf-8') as f:
            doc = _json.load(f)
    except Exception as e:
        from alf import logs as _lg
        _lg.catch(e, 'worker.verify_models.read')
        return True
    missing = []
    for m in (doc.get('models') or []):
        path = str(m.get('path') or '')
        if not path:
            continue
        try:
            size = int(m.get('size') or 0)
        except Exception:
            size = 0
        ok = os.path.isfile(path) and (size <= 0 or os.path.getsize(path) == size)
        if not ok:
            missing.append(m)
    if not missing:
        return True
    from alf import logs as _lg
    from alf import modelstore
    import hashlib as _hl
    for m in missing:
        name = str(m.get('name') or '')
        # ممنوع اسم النموذج الأصلي في السجل: بصمة قصيرة تكفي للتشخيص
        tag = _hl.sha256(name.encode('utf-8')).hexdigest()[:12] if name else '-'
        _lg.info('فحص النماذج: ملف ناقص أو حجمه مختلف | البصمة=%s' % tag)
        try:
            if name and modelstore.exists(name):
                got = modelstore.materialize(name, os.path.splitext(name)[1] or '.bin')
                if got and os.path.isfile(got):
                    m['path'] = got
                    _lg.info('فحص النماذج: أُعيد فكّ الملف | البصمة=%s' % tag)
        except Exception as e:
            _lg.catch(e, 'worker.verify_models.rematerialize')
    still = [m for m in missing if not os.path.isfile(str(m.get('path') or ''))]
    if still:
        try:
            emit(prog, {'event': 'fatal',
            'msg': 'ملف مطلوب غير موجود. أعد التنزيل من الإعدادات.'})
        except Exception as e:
            _lg.catch(e, 'worker.verify_models.emit')
        return False
    try:
        with open(store, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    except Exception as e:
        _lg.catch(e, 'worker.verify_models.write')
    return True


def run_pymss(job, prog):
    from alf import logs as _st
    _t_start = time.time()
    _st.timing('بداية عملية الفصل | tool=%s | الملف=%s' % (job.get('tool'), job.get('input')))
    _ensure_bin_path()
    _st.info('مرحلة: كتابة سجل النماذج للمحرك')
    _t = time.time()
    store = write_store(job['data_dir'], job['model_dir'])
    _st.timing('كتابة سجل النماذج (%.1f ثانية)' % (time.time() - _t))
    _st.info('مرحلة: سجل النماذج جاهز في ' + str(store))
    if not _verify_model_paths(store, prog):
        return 3
    _sync_user_models(store)
    if not _model_name_known(job.get('model'), prog):
        return 3
        # القديم ما كانش بيقفل الشبكة: شيلنا متغيرات الأوفلاين عشان المحرك يشتغل
        # زي ما كان شغال عنده بالظبط.
    for _v in ('PYMSS_CATALOG_OFFLINE', 'HF_HUB_OFFLINE'):
        os.environ.pop(_v, None)
    emit(prog, {'event': 'stage',
    'msg': 'جارٍ التحضير.'})
    from alf import logs as _logs
    _t0 = time.time()

    def _plog(msg):
        """سطر تشخيص تقدم: في السجل العادي وفي progress.log معًا."""
        try:
            _logs.progress(msg)
        except Exception:
            try:
                _logs.info(msg)
            except Exception:
                pass

    _plog('العامل بدأ | ملف التقدم: %s' % getattr(_logs, 'progress_path', lambda: '?')())
    # مرسل نسب واحد: أي مصدر تقدم في المحرك يمر من هنا
    _prog_stat = {'n': 0, 't': 0.0}

    _pct_log = {'t': 0.0}

    def _pct_from_engine(pct, done=None, total=None, source=''):
        try:
            val = max(0.0, min(100.0, float(pct)))
        except Exception as e:
            _logs.catch(e, 'worker.pct_value')
            return
        _prog_stat['n'] += 1
        _prog_stat['t'] = time.time()
        if val > 0.0 and not _pct_log.get('first'):
            _pct_log['first'] = val
            _logs.progress('تقدم: أول نسبة غير صفرية %s%% بعد %.1f ثانية'
            % (val, time.time() - _t0))
        if val <= 0.0 and _pct_log.get('zero_sent'):
        # صفر متكرر ما يتكررش على الشاشة
            return
        if val <= 0.0:
            _pct_log['zero_sent'] = True
        now = time.time()
        if now - _pct_log['t'] >= 1.0:
            _pct_log['t'] = now
            _plog('تقدم المحرك: %s/%s = %s%% | المصدر: %s | عدد الأحداث: %d'
            % (done if done is not None else '?',
            total if total is not None else '?',
            val, source or 'غير معروف', _prog_stat['n']))
        emit(prog, {'event': 'progress', 'pct': val})

        # لازم قبل استيراد المحرك: pymss بيعمل from tqdm import tqdm وقت الاستيراد
    _wrapped = _install_tqdm_hook(_pct_from_engine)
    # ١٫٢٫٤٣: إصلاح آخر نافذة، قبل أي استيراد للفصل
    _patch_last_window()
    import pymss.cli as cli
    # تقدم داخل الملف: pymss بيبلّغ عبر _ProgressContext (لكل قطعة/دفعة)
    try:
        from pymss import progress as _pr
        _orig_emit = _pr._ProgressContext.emit

        def _emit(self, done=None):
            out = _orig_emit(self, done)
            try:
                if self.total:
                    _pct_from_engine(100.0 * float(self.done) / float(self.total),
                    self.done, self.total, 'ProgressContext')
            except Exception as e:
                _logs.catch(e, 'worker.progress_ctx.emit')
            return out

        _pr._ProgressContext.emit = _emit
        # بدون كول باك أو شريط، pymss بيعطّل العدّاد نفسه (enabled=False)
        # فالقيمة ما بتتحركش. بنفعّله عشان كل قطعة توصلنا.
        _orig_init = _pr._ProgressContext.__init__

        def _init(self, *a, **k):
            out = _orig_init(self, *a, **k)
            try:
                self.enabled = True
                self.total = int(self.total or 1)
            except Exception as e:
                _logs.catch(e, 'worker.progress_ctx.init')
            return out

        _pr._ProgressContext.__init__ = _init
        _plog('تقدم: تم ربط _ProgressContext.emit لتقدم داخل الملف')
        try:
            from pymss import utils as _pu
            _pc = getattr(_pu, '_ProgressContext', None) or _pr._ProgressContext
            _plog('تقدم: الصنف %s موجود=%s | emit ملتف=%s | __init__ ملتف=%s'
            % (getattr(_pc, '__name__', '?'), _pc is not None,
            getattr(getattr(_pc, 'emit', None), '__name__', '?') == '_emit',
            getattr(getattr(_pc, '__init__', None), '__name__', '?') == '_init'))
        except Exception as e:
            _logs.catch(e, 'worker.progress_check')
    except Exception as e:
        _logs.catch(e, 'worker.progress_ctx')
        _plog('تقدم: تعذّر ربط _ProgressContext: %s' % e)
        # كول باك جاهز يُحقن لو أي مسار نادى demix من غير كول باك
    _cb_state = {'obj': None}

    def _cb_object():
        if _cb_state['obj'] is None:
            class _Cb(object):
                def __call__(self, done=None, total=None, message=None):
                    try:
                        d = float(done or 0)
                        t = float(total or 0)
                        if t:
                            _pct_from_engine(100.0 * d / t, d, t, 'demix')
                    except Exception as e:
                        _logs.catch(e, 'worker.demix_cb')

                def close(self):
                    pass

            _cb_state['obj'] = _Cb()
        return _cb_state['obj']

        # شبكة أمان ثانية: لو أي مسار نادى demix من غير كول باك، نحقن كول باك بتاعنا
    try:
        from pymss import utils as _pu2
        _orig_demix = getattr(_pu2, 'demix', None)
        if _orig_demix is not None:
            def _demix_guard(*a, **k):
                if k.get('progress_callback') is None:
                    k['progress_callback'] = _cb_object()
                    _plog('تقدم: مسار demix في utils بدون كول باك — حُقن كول باك')
                else:
                    _plog('تقدم: مسار demix في utils بكول باك %s'
                    % type(k.get('progress_callback')).__name__)
                return _orig_demix(*a, **k)
            _pu2.demix = _demix_guard
            _plog('تقدم: تم لف demix في utils')
        try:
            import pymss.separator as _ps
            if getattr(_ps, 'demix', None) is _orig_demix:
                _ps.demix = _demix_guard
                _plog('تقدم: تم لف demix في separator')
        except Exception as e:
            _logs.catch(e, 'worker.demix_guard.sep')
    except Exception as e:
        _logs.catch(e, 'worker.demix_guard')
        _plog('تقدم: تعذّر لف demix: %s' % e)
    _real_cls = getattr(cli, '_CliInferenceProgress', None)
    _plog('تقدم: الصنف الحقيقي %s | اتلف tqdm: %s | isatty=%s'
    % (getattr(_real_cls, '__name__', 'غير موجود') if _real_cls else 'غير موجود',
    ('، '.join(_wrapped) if _wrapped else 'لا'),
    True))
    _t1 = time.time()
    _logs.info('زمن التجهيز: استيراد مكتبات المحرك %0.1f ثانية' % (_t1 - _t0))
    _logs.timing('استيراد مكتبات المحرك (%.1f ثانية)' % (_t1 - _t0))
    _pin_threads()
    _install_sep_cache(cli)
    _first = {'t': 0.0}
    _rtf = {'next': 0}

    _base = getattr(cli, '_CliInferenceProgress', None) or object

    class Progress(_base):
        def __init__(self, *a, **k):
            try:
                _base.__init__(self, *a, **k)
            except Exception:
                pass

        def __call__(self, done=None, total=None, message=None, *a, **k):
            if not _first['t']:
                _first['t'] = time.time()
                _logs.info('زمن التجهيز: أول تقدم من المحرك بعد %0.1f ثانية'
                % (_first['t'] - _t0))
            _log_rate(_rtf, done, total, _t0)
            try:
                d = float(done or 0)
                t = float(total or 0)
                if t:
                    _pct_from_engine(100.0 * d / t)
            except Exception as e:
                _logs.catch(e, 'worker.progress_emit')

        def close(self):
            try:
                _base.close(self)
            except Exception:
                pass

    cli._CliInferenceProgress = Progress
    # المعالج فقط: أي محاولة لكارت الشاشة على جهاز بدون كارت مدعوم بتضيع وقت
    # في الفحص وبترجع للمعالج في الآخر، فبنثبّتها من الأول.
    want_device = str(job.get('device') or 'cpu').strip().lower()
    device = 'cpu'
    if want_device not in ('cpu', ''):
        _logs.info('طُلب الجهاز %s، والعمل سيكون على المعالج (CPU) فقط' % want_device)

        # ---- نقل حرفي من القديم ----
        # 1) مسار قصير: المحرك فشل عند القديم مع الأسماء العربية الطويلة، فكان بيعمل
        # نسخة اسمها in.wav في مجلد تشغيل قصير ويسلّمه للمحرك، وبعد النجاح ينقل
        # الناتج لمكانه الحقيقي.
        # 2) الجهاز cpu دايمًا، مش cuda.
        # 3) --source huggingface دايمًا.
        # 4) --param batch_size=1 دايمًا (نماذج المحرك بتفتح 2 وتقع على جهاز قليل الرام)،
        # ولو فشل بنعيد مرة واحدة من غيره.
    short_dir = None
    short_in = job['input']
    short_out = job['output']
    try:
        short_dir = tempdirs.make('alfj-', 'مسار قصير للمحرك')
        ext = os.path.splitext(str(job['input']))[1] or '.wav'
        cand = os.path.join(short_dir, 'in' + ext)
        try:
            os.link(job['input'], cand)
        except Exception:
            shutil.copyfile(job['input'], cand)
        short_in = cand
        short_out = os.path.join(short_dir, 'out')
        os.makedirs(short_out, exist_ok=True)
        _logs.info('مرحلة: مسار قصير للمحرك ' + short_dir)
    except Exception as e:
        _logs.catch(e, 'worker.shortpath')
        short_in, short_out = job['input'], job['output']

        # النطاق اتقص قبل كده مرة واحدة في run_job (مسار واحد لكل الأدوات)
    engine_input = short_in

    # مقطع أقصر من نافذة المحرك: نكمّله صمتًا بدل ما نرفضه، وبعد الفصل
    # نقصّ الناتج على طول المقطع الأصلي. أي مقطع بأي طول بيتفصل.
    pad_seconds = 0.0
    trim_to = 0.0
    try:
        if str(job.get('tool') or '') == 'fast':
            _chunk = _model_chunk_samples(job)
            _dur = _audio_seconds(engine_input)
            _win = (_chunk / 44100.0) if _chunk > 0 else 0.0
            if _win and 0 < _dur < _win - 0.05:
                from alf import ffmpeg as _ffp
                from alf import tempdirs as _tdp
                pad_dir = _tdp.make('alfpad-', 'مقطع مكمّل صمتًا')
                pad_path = os.path.join(pad_dir, 'in-padded.wav')
                _rcp, _op, _ep = _ffp.run(['-hide_banner', '-nostdin', '-y',
                '-i', engine_input, '-af', 'apad=pad_dur=%.3f' % (_win - _dur + 0.5),
                '-acodec', 'pcm_s16le', pad_path])
                if _rcp == 0 and os.path.isfile(pad_path):
                    engine_input = pad_path
                    pad_seconds = _win - _dur + 0.5
                    trim_to = _dur
                    _logs.info('مقطع قصير: كُمّل صمتًا %.1f ثانية للوصول لنافذة المحرك'
                    % pad_seconds)
    except Exception as e:
        _logs.catch(e, 'worker.short_input')

    def build(with_batch=True):
        argv = ['infer', job['model'], '-i', engine_input, '-o', short_out,
        '--save-as-folder', '--device', 'cpu', '--format', 'wav',
        '--source', 'huggingface']
        if with_batch:
            argv += ['--param', 'batch_size=%d' % BATCH_SIZE]
        ov = _overlap_samples(job)
        if ov:
            argv += ['--param', 'overlap_size=%d' % ov]
        return argv

    try:
        import pymss.modules.vocal_remover.vr_models as _vrm
        _vrm.VR_MODEL_METADATA['UVR_De-Breathe_1band_sr44100_hl1024_Sucial_v1.pth'] = {
        'primary_stem': 'No Breath', 'secondary_stem': 'Breath',
        'vr_model_param': '1band_sr44100_hl1024'}
        _logs.info('مرحلة: بيانات نموذج إزالة الأنفاس اتظبطت')
    except Exception as e:
        _logs.catch(e, 'worker.breath_meta')
    emit(prog, {'event': 'stage', 'msg': 'جارٍ العمل.'})
    _logs.info('زمن التجهيز: من أول سطر في العامل حتى بدء العمل %0.1f ثانية'
    % (time.time() - _t0))
    _logs.info('مرحلة: تشغيل المحرك على %s' % device)
    before = set(_out_files(job['output']))
    engine_started = time.time()
    said = _Tail(on_pct=_pct_from_engine)

    def call(argv, fresh=False):
    # كلام المحرك بيتحفظ، عشان لو خرج بدون ملفات نعرف السبب بالظبط
        _SEP_FORCE['new'] = bool(fresh)
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                return int(cli.main(argv) or 0)
        finally:
            _SEP_FORCE['new'] = False

    try:
        _engine_diag(job)
        _argv = build(True)
        _logs.info('مرحلة: نداء المحرك الآن (batch_size=%d) | الأمر: %s'
        % (BATCH_SIZE, ' '.join(_argv)))
        _t_run = time.time()
        rc = call(build(True))
        _logs.info('المحرك: كود الخروج %d | المدة %.1f ثانية' % (rc, time.time() - _t_run))
        _logs.info('المحرك stdout/stderr: ' + ' | '.join((said.text or '').splitlines()[-40:]))
        if rc != 0:
        # نفس سلوك القديم: محاولة تانية بدون المعامل قبل إعلان الفشل
            _logs.info('مرحلة: المحرك رجع %d، وإعادة محاولة بدون batch_size' % rc)
            emit(prog, {'event': 'stage', 'msg': 'المحرك لم يكمل، ويُعاد مرة أخرى بإعداد مختلف'})
            said.text = ''
            rc = call(build(False), fresh=True)
    except SystemExit as e:
        rc = int(getattr(e, 'code', 0) or 0)
    except Exception as e:
        emit(prog, {'event': 'stage', 'msg': 'فشل التشغيل: %s' % e})
        rc = 1
        # محاولة واحدة بس: أي فشل بيوصل للمستخدم برسالة واحدة واضحة، ومفيش أي
        # إعادة تشغيل تلقائية للمحرك (كانت بتعمل لوب على أجهزة معينة).
    if rc != 0:
        tail = ' '.join((said.text or '').split())[-600:]
        msg = 'المحرك لم يكمل العملية (كود %d).' % rc
        if tail:
            msg += ' آخر ما قاله المحرك: ' + tail
        emit(prog, {'event': 'fatal', 'msg': msg})
        # الناتج الحقيقي هو ما كتبه المحرك في مجلده المؤقت، لا محتوى مجلد الحفظ.
        # الفحص القديم كان بيقارن أسماء الملفات في مجلد الحفظ قبل وبعد، فلو نفس
        # الأسماء موجودة من محاولة سابقة كان يعلن فشلًا كاذبًا مع أن العملية نجحت.
    work_root = short_dir or job['output']
    produced = []
    if rc == 0:
        try:
            produced = _find_outputs(work_root, engine_started,
            (short_in, job['input']))
            if not produced and os.path.isdir(job['output']):
                produced = _find_outputs(job['output'], engine_started,
                (short_in, job['input']))
            produced = _rename_produced(produced, job['input'], job.get('tool') or '')
        except Exception as e:
            _logs.catch(e, 'worker.produced')
        try:
            _logs.info('نواتج المحرك قبل النقل: %d ملف — %s'
            % (len(produced), ' | '.join(produced[:40]) or 'لا شيء'))
        except Exception as e:
            _logs.catch(e, 'worker.produced.log')
    saved = []
    failed = []
    if rc == 0 and produced:
        try:
            saved, failed = _save_outputs(produced, job['output'])
        except Exception as e:
            _logs.catch(e, 'worker.save_out')
    if rc == 0 and saved and trim_to > 0:
        try:
            from alf import ffmpeg as _fft
            for _p, _ch in list(saved):
                try:
                    _tmp = _p + '.trim.wav'
                    _r, _o, _e = _fft.run(['-hide_banner', '-nostdin', '-y',
                    '-i', _p, '-t', '%.3f' % trim_to, '-acodec', 'pcm_s16le', _tmp])
                    if _r == 0 and os.path.isfile(_tmp):
                        os.replace(_tmp, _p)
                    elif os.path.isfile(_tmp):
                        os.remove(_tmp)
                except Exception as e:
                    _logs.catch(e, 'worker.trim_one')
            _logs.info('مقطع قصير: تم قصّ الناتج على طول المقطع الأصلي %.2f ثانية' % trim_to)
        except Exception as e:
            _logs.catch(e, 'worker.trim')
    if rc == 0 and saved:
        try:
            renamed_names = [os.path.basename(p) for p, changed in saved if changed]
            if renamed_names:
                emit(prog, {'event': 'stage',
                'msg': 'الاسم كان مشغولًا، وحُفظ الناتج باسم: '
                + '، '.join(renamed_names[:3])})
        except Exception as e:
            _logs.catch(e, 'worker.save.announce')
    if rc == 0 and failed:
        names = '، '.join(failed[:3])
        if saved:
            emit(prog, {'event': 'stage',
            'msg': 'تعذّر حفظ: ' + names
            + ' — الملف مُغلق أو مفتوح في برنامج آخر'})
        else:
            emit(prog, {'event': 'fatal',
            'msg': 'تعذّر حفظ الناتج: الملف مُغلق أو مفتوح في برنامج آخر — '
            + names})
            return 8
    _t_total = time.time() - _t_start
    try:
        secs = _audio_seconds(short_in) or _audio_seconds(job['input'])
    except Exception:
        secs = 0.0
    _logs.info('ملخص العملية: حجم الملف: %.1f ميجا | المدة: %.1f ثانية '
    '| النطاق: معطّل في هذا الإصدار، والمقطع كامل '
    '| مدة المعالجة: %.1f ثانية | التداخل: %d عينة'
    % (_mb(job.get('input') or short_in), secs, _t_total,
    _overlap_samples(job)))
    _logs.timing('نهاية عملية الفصل: %.1f ثانية' % _t_total)
    _plog('تقدم: %d حدث نسبة أُرسل إلى الشاشة، وآخر واحد قبل النهاية بـ%.1f ثانية'
    % (_prog_stat['n'], max(0.0, time.time() - (_prog_stat['t'] or _t_start))))
    new_files = [f for f in _out_files(job['output']) if f not in before]
    _logs.info('مرحلة: المحرك رجع بكود %d، وملفات الناتج من مجلد المحرك %d، '
    'والجديد في مجلد الحفظ %d' % (rc, len(produced), len(new_files)))
    if rc == 0:
        try:
            _logs.info(_speed_line(produced or new_files, _t_total))
        except Exception as e:
            _logs.catch(e, 'worker.speed_line')
    if rc == 0 and not produced:
        msg = 'المحرك انتهى بدون كتابة أي ملف في مجلده المؤقت (كود %d).' % rc
        msg += ' مجلد المحرك: ' + str(short_out)
        msg += ' ومجلد الحفظ: ' + str(job['output'])
        last = [ln for ln in (said.text or '').splitlines() if ln.strip()][-30:]
        if last:
            msg += '\n\nآخر ٣٠ سطر من مخرج المحرك:\n' + '\n'.join(last)
        _log_tree(work_root, 'مجلد عمل المحرك بعد العملية')
        _log_tree(job['output'], 'مجلد الحفظ بعد العملية')
        tail = ' '.join((said.text or '').split())[-600:]
        if tail:
            msg += ' آخر ما قاله المحرك: ' + tail
        emit(prog, {'event': 'fatal', 'msg': msg})
        return 7
    return rc


def run_ffmpeg(job, prog):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import ffmpeg as ff
    inputs = ff.list_inputs(job['input'])
    if not inputs:
        emit(prog, {'event': 'fatal', 'msg': 'لا توجد ملفات صوت أو فيديو في المدخل'})
        return 3
    total = len(inputs)
    for i, src in enumerate(inputs):
        base = os.path.splitext(os.path.basename(src))[0]
        if job.get('op') == 'silence':
            out = os.path.join(job['output'], base + ' - بلا صمت.wav')
            emit(prog, {'event': 'stage', 'msg': 'جارٍ العمل: ' + os.path.basename(src)})
            rc, so, se = ff.silence(src, out)
        else:
            ext = job.get('ext', 'mp3')
            out = os.path.join(job['output'], base + '.' + ext)
            emit(prog, {'event': 'stage', 'msg': 'جارٍ التحويل: ' + os.path.basename(src)})

            def _one_pct(p, _i=i):
            # ٢.٣.١٨٩: نسبة داخل الملف نفسه، عشان الشريط يتحرك مش ينط
                emit(prog, {'event': 'progress',
                'pct': 100.0 * (_i + min(0.99, float(p) / 100.0)) / total})

            rc, so, se = ff.convert_with_progress(src, out, job.get('args') or [], _one_pct)
            if rc != 0 and job.get('alt'):
                emit(prog, {'event': 'stage', 'msg': 'الترميز الأول غير متاح، ويُجرَّب البديل'})
                rc, so, se = ff.convert_with_progress(src, out, job.get('alt') or [], _one_pct)
        if rc != 0:
            emit(prog, {'event': 'fatal', 'msg': 'ffmpeg فشل على %s: %s' % (os.path.basename(src), (se or '')[-400:])})
            return 4
        emit(prog, {'event': 'progress', 'pct': 100.0 * (i + 1) / total, 'done': i + 1, 'total': total})
    return 0


def run_deepfilter(job, prog):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import subprocess
    from alf import ffmpeg as ff, models
    exe, _w = models.ensure({'name': models.DEEP_FILTER['file'],
    'size': models.DEEP_FILTER.get('size'),
    'sha256': models.DEEP_FILTER.get('sha'),
    'store': True,
    'path': os.path.join(job['model_dir'], models.DEEP_FILTER['file'])})
    if not exe:
        emit(prog, {'event': 'fatal',
        'msg': 'أداة إزالة الضجيج غير موجودة: %s | المخزن: %s'
        % (models.DEEP_FILTER['file'],
        models.store_state(models.DEEP_FILTER['file']))})
        return 3
    inputs = ff.list_inputs(job['input'])
    if not inputs:
        emit(prog, {'event': 'fatal', 'msg': 'لا توجد ملفات في المدخل'})
        return 3
    total = len(inputs)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    for i, src in enumerate(inputs):
        base = os.path.splitext(os.path.basename(src))[0]
        # الملف الوسيط ٤٨ كيلو في مجلد مؤقت، عشان مجلد الحفظ ما يبقاش فيه غير ملفين
        tmpdir = tempdirs.make('alf-dn-', 'وسيط إزالة الضجيج')
        wav = os.path.join(tmpdir, base + ' - 48k.wav')
        emit(prog, {'event': 'stage', 'msg': 'جارٍ التحضير: ' + os.path.basename(src)})
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-i', src, '-ar', '48000', '-ac', '1',
        '-c:a', 'pcm_s16le', wav])
        if rc != 0:
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر تجهيز المقطع: ' + (se or '')[-300:]})
            return 4
        outdir = os.path.join(job['output'], base + ' - بلا ضجيج')
        os.makedirs(outdir, exist_ok=True)
        emit(prog, {'event': 'stage', 'msg': 'جارٍ العمل: ' + os.path.basename(src)})
        try:
            r = subprocess.run([exe, '--output-dir', outdir, wav], capture_output=True,
            creationflags=flags, cwd=outdir)
        except Exception as e:
            emit(prog, {'event': 'fatal', 'msg': 'فشل تشغيل أداة إزالة الضجيج: %s' % e})
            return 5
        if r.returncode != 0:
            emit(prog, {'event': 'fatal', 'msg': 'أداة إزالة الضجيج رجعت %d: %s' % (
            r.returncode, (r.stderr or b'').decode('utf-8', 'replace')[-400:])})
            return 6
            # الضجيج اللي اتشال = الأصل ناقص الناتج. بنكتبه ملف منفصل عشان المستخدم يسمعه ويحفظه.
        den = _newest_wav(outdir)
        if den:
            emit(prog, {'event': 'stage', 'msg': 'يُفصل الضجيج الذي أُزيل'})
            noise = os.path.join(job['output'], base + ' - ضجيج.wav')
            rc2, so2, se2 = ff.run(['-hide_banner', '-nostdin', '-y', '-i', wav, '-i', den,
            '-filter_complex',
            '[1:a]volume=-1.0[d];[0:a][d]amix=inputs=2:normalize=0[out]',
            '-map', '[out]', '-ar', '48000', '-ac', '1',
            '-c:a', 'pcm_s16le', noise])
            if rc2 != 0:
                emit(prog, {'event': 'stage',
                'msg': 'تعذّر كتابة ملف الضجيج: ' + (se2 or '')[-200:]})
            else:
                emit(prog, {'event': 'stage', 'msg': 'كُتب الضجيج في ملف منفصل'})
        else:
            emit(prog, {'event': 'stage', 'msg': 'لا يوجد ملف ناتج من أداة إزالة الضجيج'})
        emit(prog, {'event': 'progress', 'pct': 100.0 * (i + 1) / total, 'done': i + 1, 'total': total})
    return 0


def _newest_wav(folder):
    """أحدث ملف wav في مجلد (الناتج الذي أداة إزالة الضجيج كتبته)."""
    best = ''
    best_t = -1
    try:
        for n in os.listdir(folder):
            if not n.lower().endswith('.wav'):
                continue
            p = os.path.join(folder, n)
            try:
                t = os.path.getmtime(p)
            except OSError:
                continue
            if t > best_t and os.path.getsize(p) > 1024:
                best, best_t = p, t
    except OSError:
        return ''
    return best


def _unzip(zip_path, dest):
    import zipfile
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)


def _stems6_mix(loaded, np):
    """الصوت جاهز للمحرك: (قنوات، عينات) float32 متساوي الأطوال.

    قارئ الصوت في pymss يرجّع (الصوت، الترددات) مش الصوت لوحده؛ تمريره كما هو
    يوقّع المحرك بـValueError: inhomogeneous shape. ولو رجّع قنوات في قائمة
    بأطوال مختلفة، نأخذ أقصر طول ونقصّ عليه. والنان واللانهاية يتصفّروا.
    """
    audio = loaded
    if isinstance(audio, (list, tuple)):
        second = audio[1] if len(audio) > 1 else None
        if len(audio) in (2, 3) and isinstance(second, (int, float)):
        # (صوت، ترددات) أو (صوت، ترددات، تخطيط)
            audio = audio[0]
        else:
            chans = [np.asarray(c, dtype=np.float32).reshape(-1) for c in audio]
            if not chans:
                raise ValueError('لا يوجد صوت في الملف.')
            n = min(int(len(c)) for c in chans)
            if n <= 0:
                raise ValueError('لا يوجد صوت في الملف.')
            audio = np.stack([c[:n] for c in chans[:2]], axis=0)
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 0 or arr.size == 0:
        raise ValueError('لا يوجد صوت في الملف.')
    if arr.ndim == 1:
    # مونو: (١، العينات) صريح
        arr = arr.reshape(1, -1)
    elif arr.ndim > 2:
        arr = arr.reshape(arr.shape[0], -1)
        # (عينات، قنوات) لما تكون واضحة كده
    if arr.ndim == 2 and arr.shape[0] > 2 and arr.shape[1] <= 2:
        arr = arr.T
    if arr.shape[0] > 2:
        arr = arr[:2]
    if arr.shape[1] == 0:
        raise ValueError('لا يوجد صوت في الملف.')
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    return np.ascontiguousarray(arr, dtype=np.float32)


def run_stems6(job, prog):
    """فاصل الكراكات: كل آلة لوحدها بنموذج htdemucs_6s على المعالج.

    الستيم الفارغ لا يُكتب ولا يظهر في شاشة النتيجة. وكل قرار يُكتب في السجل
    بذرّته بالديسيبل، لكي نعرف لماذا ظهر ستيم أو اختفى.
    """
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import ffmpeg as ff, models
    from alf import logs as _lg
    # ملف الإعدادات (yaml) بقى في المخزن المشفّر زي النموذج بالحرف:
    # قراءته من مجلد النموذج وحده كانت بترجع فاضي، والمحرك يقول النموذج غير موجود.
    model_path, _w1 = models.ensure({'name': models.STEMS6['file'],
    'size': models.STEMS6['size'],
    'sha256': models.STEMS6.get('sha'),
    'store': True,
    'path': os.path.join(job['model_dir'], models.STEMS6['file'])})
    config_path, _w2 = models.ensure({'name': models.STEMS6['yaml'],
    'size': models.STEMS6['ysize'],
    'sha256': models.STEMS6.get('ysha'),
    'store': True,
    'path': os.path.join(job['model_dir'], models.STEMS6['yaml'])})
    if not (model_path and config_path):
        _miss = models.STEMS6['file'] if not model_path else models.STEMS6['yaml']
        emit(prog, {'event': 'fatal',
        'msg': 'ملف مطلوب غير موجود. أعد التنزيل من الإعدادات.'})
        return 3
    inputs = ff.list_inputs(job['input'])
    if not inputs:
        emit(prog, {'event': 'fatal', 'msg': 'لا توجد ملفات صوت أو فيديو في المدخل'})
        return 5
    try:
        import numpy as np
        from pymss.audio_io import load_audio
        from pymss.separator import MSSeparator
    except Exception as e:
        emit(prog, {'event': 'fatal', 'msg': 'تعذّر تحميل محرك الفصل: %s' % e})
        return 6
    total = len(inputs)
    tmp = tempdirs.make('alfareed-stems6-', 'جارٍ التحضير.')
    out_dir = job['output']
    for i, src in enumerate(inputs):
        base = os.path.splitext(os.path.basename(src))[0]
        emit(prog, {'event': 'stage', 'msg': 'جارٍ التحضير: ' + os.path.basename(src)})
        short = os.path.join(tmp, 'in%d.wav' % i)
        rc, _so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-i', src, '-vn',
        '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', short])
        if rc != 0 or not os.path.isfile(short):
            emit(prog, {'event': 'fatal',
            'msg': 'تعذّر تجهيز الصوت: ' + (se or '')[-300:]})
            return 6

        def _cb(done, units, message=None, _i=i):
            try:
                pct = 100.0 * float(done) / float(units or 1)
            except Exception:
                pct = 0.0
            emit(prog, {'event': 'progress',
            'pct': min(99.0, (100.0 * _i + pct) / float(total))})

        emit(prog, {'event': 'stage', 'msg': 'جارٍ الفصل.'})
        sep = None
        try:
            sep = MSSeparator(model_type='htdemucs', model_path=model_path,
            config_path=config_path, device='cpu',
            output_format='wav', save_as_folder=False,
            progress_callback=_cb)
            loaded = load_audio(short, sr=44100)
            mix = _stems6_mix(loaded, np)
            _lg.info('فصل التراكات: شكل الصوت الداخل=%s | القنوات=%d | العينات=%d'
            % (str(getattr(mix, 'shape', '')), int(mix.shape[0]),
            int(mix.shape[1])))
            stems = sep.separate(mix, pbar=False)
        except Exception as e:
            _lg.catch(e, 'worker.stems6.separate')
            emit(prog, {'event': 'fatal', 'msg': 'فشل الفصل: %s' % e})
            return 7

            # قياس كل ستيم: الذروة بالديسيبل، والفلترة نسبة إلى أعلى ستيم
        peaks = {}
        for key, _word in models.STEMS6['stems']:
            arr = stems.get(key)
            if arr is None:
                continue
            try:
                peak = float(np.max(np.abs(arr)))
            except Exception:
                peak = 0.0
            peaks[key] = 20.0 * float(np.log10(max(peak, 1e-12)))
        loudest = max(peaks.values()) if peaks else -120.0
        threshold = max(-50.0, loudest - 45.0)
        made = []
        for key, word in models.STEMS6['stems']:
            if key not in peaks:
                continue
            db = peaks[key]
            if db < threshold:
                _lg.info('فاصل الكراكات: الستيم=%s | الذروة=%.1f dB | الحالة=فارغ، لم يُكتب'
                % (key, db))
                continue
            name = '%s - %s' % (base, word)
            try:
                sep.save_audio(stems[key], 44100, name, out_dir)
                made.append(word)
                _lg.info('فاصل الكراكات: الستيم=%s | الذروة=%.1f dB | الحالة=كُتب | الملف=%s.wav'
                % (key, db, name))
            except Exception as e:
                _lg.catch(e, 'worker.stems6.save')
                emit(prog, {'event': 'fatal', 'msg': 'تعذّر حفظ الستيم: %s' % e})
                return 8
        if not made:
            emit(prog, {'event': 'fatal',
            'msg': 'لم يظهر أي صوت في المقطع بعد الفصل.'})
            return 9
        emit(prog, {'event': 'stage', 'msg': 'انتهى الفصل.'})
        try:
            sep.close()
        except Exception as e:
            _lg.catch(e, 'worker.stems6.close')
    return 0


def run_mossformer(job, prog):
    """إزالة التردد: محرك MossFormer2 من الحزمة، بنفس طريقة البرنامج القديم."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import subprocess
    import tempfile
    from alf import ffmpeg as ff, models
    spec = models.DEREVERB2
    pt, _w = models.ensure({'name': spec['model']['name'],
    'size': spec['model'].get('size'),
    'sha256': spec['model'].get('sha256'),
    'store': True,
    'path': os.path.join(job['model_dir'], spec['model']['name'])})
    if not pt:
        emit(prog, {'event': 'fatal',
        'msg': 'ملف مطلوب غير موجود. أعد التنزيل من الإعدادات.'})
        return 3
    pdir = models.pack_dir(spec['pack']['dir'])
    eng = os.path.join(pdir, spec['pack']['marker'])
    if not os.path.isfile(eng):
        z = os.path.join(pdir, spec['pack']['name'])
        # الحزمة بقت مشفّرة: بتتفكّ في مجلد مؤقت للجلسة، وبيتحذف مع نهاية العملية
        try:
            from alf import modelstore
            real = modelstore.materialize(spec['pack']['name'], '.zip')
            if real:
                pdir = tempdirs.make('alfareed-pack-', 'فكّ حزمة إزالة التردد')
                z = real
                eng = os.path.join(pdir, spec['pack']['marker'])
        except Exception as e:
            logs.catch(e, 'worker.dereverb2.pack')
        if not os.path.isfile(z):
            emit(prog, {'event': 'fatal', 'msg': 'حزمة محرك إزالة التردد غير موجودة: ' + z})
            return 3
        emit(prog, {'event': 'stage', 'msg': 'جارٍ التحضير.'})
        try:
            _unzip(z, pdir)
        except Exception as e:
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر فك حزمة المحرك: %s' % e})
            return 4
        if not os.path.isfile(eng):
            emit(prog, {'event': 'fatal', 'msg': 'حزمة المحرك ناقصة بعد الفك: ' + eng})
            return 4
    inputs = ff.list_inputs(job['input'])
    if not inputs:
        emit(prog, {'event': 'fatal', 'msg': 'لا توجد ملفات صوت أو فيديو في المدخل'})
        return 5
    total = len(inputs)
    tmp = tempdirs.make('alfareed-derev2-', 'جارٍ التحضير.')
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    for i, src in enumerate(inputs):
        base = os.path.splitext(os.path.basename(src))[0]
        wav = os.path.join(tmp, '%d.wav' % i)
        out = os.path.join(job['output'], base + ' - بلا تردد.wav')
        emit(prog, {'event': 'stage', 'msg': 'جارٍ التحضير: ' + os.path.basename(src)})
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-i', src, '-ar', '48000',
        '-ac', '1', '-c:a', 'pcm_s16le', wav])
        if rc != 0:
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر تجهيز الصوت: ' + (se or '')[-300:]})
            return 6
        emit(prog, {'event': 'stage', 'msg': 'جارٍ العمل: ' + os.path.basename(src)})
        # الشريط يبدأ من نسبة العملية كلها عند صفر، لا عند صفر دورة جديدة
        emit(prog, {'event': 'progress', 'pct': 100.0 * i / total, 'done': i, 'total': total})
        try:
            p = subprocess.Popen([sys.executable, eng, '--in', wav, '--out', out,
            '--model', pt, '--pack', pdir],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=flags, cwd=pdir)
        except Exception as e:
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر تشغيل محرك إزالة التردد: %s' % e})
            return 7
        tail = []
        for raw in iter(p.stdout.readline, b''):
            line = raw.decode('utf-8', 'replace').strip()
            if not line:
                continue
            tail.append(line)
            tail = tail[-25:]
            if line.startswith('PCT '):
                try:
                    pct = float(line.split()[1])
                    emit(prog, {'event': 'progress',
                    'pct': (i + pct / 100.0) / total * 100.0,
                    'done': i, 'total': total})
                except Exception:
                    pass
            elif line.startswith('STEP ') or line.startswith('PROC '):
            # ممنوع عدّاد الدورة يوصل للمستخدم: باقي كذا أو منقضي أو ثوانٍ.
            # الشريط والنسبة من PCT وحدها، والرسالة تصير مرحلة عامة بالملف.
                low = line.lower()
                noisy = ('باقي' in line or 'منقضي' in line or 'ثانية' in line
                or 'remain' in low or 'elapsed' in low or 'eta' in low
                or 'seconds' in low or '/s' in low)
                if not noisy:
                    emit(prog, {'event': 'stage',
                    'msg': 'الملف %d من %d — %s'
                    % (i + 1, total, line[:80])})
        rc = p.wait()
        if rc != 0:
            err = [x for x in tail if x.startswith('ERR ')]
            emit(prog, {'event': 'fatal',
            'msg': 'محرك إزالة التردد فشل (%d): %s'
            % (rc, (err[0] if err else (tail[-1] if tail else ''))[:400])})
            return 8
        if not (os.path.isfile(out) and os.path.getsize(out) > 1024):
            emit(prog, {'event': 'fatal', 'msg': 'انتهى المحرك دون أن يكتب ملف ناتج'})
            return 9
        emit(prog, {'event': 'progress', 'pct': 100.0 * (i + 1) / total, 'done': i + 1, 'total': total})
    return 0


def run_recite(job, prog):
    from alf import recite
    return recite.run(job, prog)


def _pct_word(pct):
    """نسبة مئوية بكلام واضح: «٠٫٤ في المئة» تحت ١٠، و«٣٧ في المئة» فوقها."""
    try:
        p = max(0.0, min(100.0, float(pct)))
        if 0 < p < 10:
            return '%.1f في المئة' % p
        return '%.0f في المئة' % p
    except Exception:
        return '?'


def _left_seconds(spent, pdone, n_pieces):
    """الوقت المتبقي بالثواني من متوسط زمن المقطع الحقيقي. -1 = غير معروف بعد.

    المتوسط = المنقضي ÷ عدد المقاطع المكتملة، والمتبقي = المتوسط × الباقي.
    قبل أول مقطع مكتمل ما فيش متوسط، فما ينفعش نخمّن.
    """
    try:
        pdone = int(pdone)
        n_pieces = int(n_pieces)
        spent = float(spent)
        if pdone < 1 or n_pieces < 1 or spent <= 0:
            return -1.0
        return max(0.0, spent * (n_pieces - pdone) / float(pdone))
    except Exception:
        return -1.0


def _tts_progress(now, gen_start, last_done_at, chars_done, chars_total,
saved_cps=0.0):
    """نسبة التقدم والوقت المتبقي من الإنتاجية الحقيقية بالحروف.

    يرجّع (النسبة ٠..١٠٠، المتبقي بالثواني). الإنتاجية = الحروف المكتملة ÷
    زمن التوليد، والباقي = الحروف الباقية ÷ الإنتاجية. قبل أول مقطع مكتمل
    ما فيش إنتاجية مقاسة، فبنبدأ من متوسط محفوظ (saved_cps) عشان الشريط
    يتحرك من أول لحظة بدل ما النسبة تفضل ٠٪.
    """
    try:
        chars_total = max(1, int(chars_total))
        chars_done = max(0, int(chars_done))
        gen_start = float(gen_start)
        now = float(now)
        if chars_done > 0:
            rate = chars_done / max(0.001, now - gen_start)
        else:
            rate = float(saved_cps or 0)
        if rate <= 0:
            rate = 10.0
        since = max(0.0, now - float(last_done_at or gen_start))
        prog = min(float(chars_total), chars_done + since * rate)
        return (100.0 * prog / chars_total,
        max(0.0, (chars_total - prog) / rate))
    except Exception:
        return 0.0, -1.0


def _unit_ar(n, one, two, few, many):
    """صيغة العدد العربية: واحدة، مثنى، جمع ٣-١٠، ثم المفرد فوق ١٠."""
    n = int(n)
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n <= 10:
        return '%d %s' % (n, few)
    return '%d %s' % (n, many)


def _span_word(secs):
    """مدة بكلام مفهوم: «٤٠ ثانية»، «١٢ دقيقة»، «٣ ساعات و٢٠ دقيقة».

    الصيغة تتبع العدد: ثانية واحدة، ثانيتان، ٥ ثوانٍ، ٤٠ ثانية.
    """
    try:
        total = int(round(float(secs or 0)))
    except Exception:
        return 'غير معروف'
    if total < 0:
        total = 0
    if total < 60:
        return _unit_ar(max(0, total), 'ثانية واحدة', 'ثانيتان', 'ثوانٍ', 'ثانية')
    h, rem = divmod(total, 3600)
    m = rem // 60
    hours = _unit_ar(h, 'ساعة واحدة', 'ساعتان', 'ساعات', 'ساعة') if h else ''
    mins = _unit_ar(m, 'دقيقة واحدة', 'دقيقتان', 'دقائق', 'دقيقة') if m else ''
    if hours and mins:
        return hours + ' و' + mins
    return hours or mins


def run_bookocr(job, prog):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import bookocr
    return bookocr.run(job, prog)


def run_whisper(job, prog):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from alf import stt
    return stt.run(job, prog)


def _split_sentences(text):
    """تقسيم النص لجمل على علامات الترقيم العربية والإنجليزية."""
    import re as _re
    parts = _re.split(r'(?<=[.!؟?\u061F\u06D4])\s+', text)
    return [p.strip() for p in parts if p.strip()]


def _merge_tiny_pieces(pieces, limit=500, min_len=8):
    """١.٢.٣٦: دمج المقاطع الصغيرة (أقل من ٨ حروف) في المقطع اللي جنبها.

    المقطع الصغير بياخد نفس زمن تجهيز المقطع الكبير تقريبًا، فدمجه بيقلّل
    عدد الطلبات من غير ما يتغيّر أي حرف من النص ولا ترتيبه. ولا يُدمج مقطع
    لو الدمج هيعدّي حد المحرك (٥٠٠ حرف).
    """
    out = []
    for p in pieces:
        p = (p or '').strip()
        if not p:
            continue
        if out and len(p) < min_len and len(out[-1]) + 1 + len(p) <= limit:
            out[-1] = out[-1] + ' ' + p
        else:
            out.append(p)
    if len(out) > 1 and len(out[0]) < min_len and len(out[0]) + 1 + len(out[1]) <= limit:
        out[1] = out[0] + ' ' + out[1]
        out.pop(0)
    return out


def _tts_pieces(text, limit=500):
    """تقسيم النص إلى مقاطع، كل مقطع في حدود حد المحرك (٥٠٠ حرف).

    ١.٢.٢١: كان ١٠٠٠ حرف، وأحد المحركات سقفه ٥٠٠ توكن فونيم، فكان كل مقطع
    بيتقسم داخليًا تاني. السقف الموحّد ٥٠٠ حرف ≈ ٥٠٠ فونيم في الفصحى.

    التقسيم بيحصل على حدود الجمل الأول، عشان ما يتقصّش كلام في نص جملة.
    """
    text = ' '.join(text.split())
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    sentences = _split_sentences(text)
    if len(sentences) > 1:
        out, cur = [], ''
        for snt in sentences:
            while len(snt) > limit:
                cut = snt.rfind(' ', 0, limit)
                if cut < limit // 2:
                    cut = limit
                if cur:
                    out.append(cur)
                    cur = ''
                out.append(snt[:cut].strip())
                snt = snt[cut:].strip()
            if not snt:
                continue
            if not cur:
                cur = snt
            elif len(cur) + 1 + len(snt) <= limit:
                cur += ' ' + snt
            else:
                out.append(cur)
                cur = snt
        if cur:
            out.append(cur)
        return _merge_tiny_pieces(out, limit)
    out, cur = [], ''
    for w in text.split(' '):
        while len(w) > limit:
            if cur:
                out.append(cur)
                cur = ''
            out.append(w[:limit])
            w = w[limit:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= limit:
            cur += ' ' + w
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return _merge_tiny_pieces(out, limit)


def _concat_wavs(parts, out, gap=0.0):
    """دمج مقاطع WAV بنفس الترويسة في ملف واحد، بلا إعادة ترميز.

    gap: ثواني صمت تتكتب بين كل مقطعين، عشان الجمل ما تلزقش في بعضها.
    """
    import wave
    with wave.open(parts[0], 'rb') as w0:
        p0 = w0.getparams()
    gap_frames = 0
    try:
        gap_frames = max(0, int(float(gap or 0) * int(p0[2] or 0)))
    except Exception:
        gap_frames = 0
    silence = b''
    if gap_frames:
        silence = b'\x00' * (gap_frames * int(p0[0]) * int(p0[1]))
    with wave.open(out, 'wb') as wo:
        wo.setparams(p0)
        for i, pth in enumerate(parts):
            with wave.open(pth, 'rb') as w:
                if ((w.getnchannels(), w.getsampwidth(), w.getframerate())
                != (p0[0], p0[1], p0[2])):
                    raise ValueError('مقطع بصيغة مختلفة: ' + os.path.basename(pth))
                wo.writeframes(w.readframes(w.getnframes()))
            if silence and i < len(parts) - 1:
                wo.writeframes(silence)


def run_audiobook(job, prog):
    """كتاب كامل إلى ملف صوت واحد: بنجهّز نص الكتاب، وبعدها بنستخدم مسار الأصوات نفسه."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import shutil
    import tempfile
    from alf import textconv
    src = job['input']
    if os.path.isdir(src):
        emit(prog, {'event': 'fatal', 'msg': 'أداة الكتاب تأخذ ملفًا واحدًا، لا مجلدًا'})
        return 6
    ext = os.path.splitext(src)[1].lower()
    tmpdir = tempdirs.make('alfareed-book-', 'وسيط أداة الكتاب')
    txt = os.path.join(tmpdir, os.path.splitext(os.path.basename(src))[0] + '.txt')
    rc = _book_to_text(src, ext, txt, prog)
    if rc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return rc
    try:
        with open(txt, encoding='utf-8-sig', errors='replace') as f:
            chars = len(f.read())
    except Exception:
        chars = 0
    if not chars:
        shutil.rmtree(tmpdir, ignore_errors=True)
        emit(prog, {'event': 'fatal', 'msg': 'ملف الكتاب فارغ أو غير مقروء'})
        return 6
    emit(prog, {'event': 'stage', 'msg': 'حجم الكتاب: %d حرف. التحويل إلى صوت سيستغرق وقتًا.' % chars})
    sub = dict(job)
    sub['input'] = txt
    try:
        return run_tts(sub, prog)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _book_to_text(src, ext, txt, prog):
    """بيجهّز نص الكتاب في ملف UTF-8 واحد. بيرجّع 0 لو تمام، أو كود الخطأ."""
    from alf import textconv
    if ext == '.txt':
    # بنوحّد الترميز: ملف نصي بترميز ويندوز-1256 كان هيطلع طلاسم في الصوت
        emit(prog, {'event': 'stage', 'msg': 'تُقرأ نصوص الكتاب وتُجهَّز'})
    else:
        emit(prog, {'event': 'stage', 'msg': 'يُستخرج نص الكتاب من الملف'})
    ok, why = textconv.book_to_text(src, txt)
    if not ok:
        emit(prog, {'event': 'fatal',
        'msg': 'تعذّر استخراج نص الكتاب: ' + (why or 'صيغة غير مدعومة')})
        return 6
    return 0


def run_tts(job, prog):
    """تحويل نص إلى كلام بالمحرك الوحيد: GGUF عبر مشغّل audiocpp."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import subprocess
    from alf import download, ffmpeg as ff, models, ttsengine
    # ١.٢.٣٢: السجل معرّف قبل أي سطر، لأن استيراده كان تحت أول استخدام له
    # فبقيت أول قراءة لـ_lg ترفع UnboundLocalError وتوقف التحويل كله.
    from alf import logs as _lg
    _eng = ttsengine.current()
    voice = ttsengine.pick_voice(job.get('voice'), _eng)
    if not voice:
        emit(prog, {'event': 'fatal', 'msg': 'لا يوجد صوت في المحرك.'})
        return 4
    _vlabel = ttsengine.voice_label(voice, _eng)
    vdir_use = models.engine_dir(_eng)

    from alf import paths as _paths
    engine = os.path.join(_paths.app_root(), 'alfareed.pyw')
    # ١.٢.٣٦: مجلد المحرك يُجهَّز مرة واحدة هنا (فكّ النموذج من المخزن وربطه)،
    # فما كل عملية محرك تفكّ ٩٥٠ ميجا من جديد. قبل كده كانت كل عملية وكل دفعة
    # تفكّ النموذج لنفسها، والوقت ده بيتكرر بلا فايدة.
    try:
        from alf import tts_gguf as _tg0
        _md, _mdwhy = _tg0.model_dir(vdir_use, voice)
        if _md:
            vdir_use = _md
            _lg.info('مجلد المحرك جاهز مرة واحدة: %s' % _md)
        else:
            _lg.info('تعذّر تجهيز مجلد المحرك: %s' % (_mdwhy or 'غير معروف'))
    except Exception as e:
        _lg.catch(e, 'worker.tts.model_dir')
        # ١.٢.٣١: مفسّر بمخرج قياسي. pythonw.exe ليس له مخرج، فكل سطر يضيع.
    _eng_py = _paths.python_exe() if os.name == 'nt' else sys.executable
    _lg.info('محرك الأصوات: المفسّر=%s | الملف=%s' % (_eng_py, engine))
    src = job['input']
    if os.path.isdir(src):
        files = [os.path.join(src, n) for n in sorted(os.listdir(src)) if n.lower().endswith('.txt')]
    elif src.lower().endswith('.txt'):
        files = [src]
    else:
        files = []
    if not files:
        emit(prog, {'event': 'fatal', 'msg': 'أداة الأصوات تأخذ ملفًا نصيًا بصيغة txt'})
        return 6
    threads = max(1, min(10, os.cpu_count() or 4))
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    total = len(files)
    want_tashkeel = str(job.get('tashkeel') or '0') == '1'
    tash = None
    if want_tashkeel:
        from alf import tashkeel as tash_mod
        tash = tash_mod
        if not tash.ready():
            emit(prog, {'event': 'stage',
            'msg': 'جارٍ التحويل بدون تشكيل.'})
            want_tashkeel = False
    for i, srcf in enumerate(files):
        base = os.path.splitext(os.path.basename(srcf))[0]
        out = os.path.join(job['output'], base + '.wav')
        emit(prog, {'event': 'stage', 'msg': 'يُحوَّل النص إلى كلام: ' + os.path.basename(srcf)})
        try:
            with open(srcf, encoding='utf-8-sig') as f:
                text = f.read()
        except Exception as e:
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر قراءة الملف النصي: %s' % e})
            return 6
        if want_tashkeel and text.strip():
            emit(prog, {'event': 'stage', 'msg': 'بشكّل النص قبل القراءة'})
            shaped, why = tash.diacritize(text)
            if why:
                emit(prog, {'event': 'stage',
                'msg': why + ' يستمر التحويل بدون تشكيل.'})
            else:
                text = shaped
        pieces = _tts_pieces(text)
        if not pieces:
            emit(prog, {'event': 'fatal', 'msg': 'الملف النصي فارغ: ' + os.path.basename(srcf)})
            return 6
        n_pieces = len(pieces)
        _chars_total = sum(len(pp) for pp in pieces)
        _t_file = time.time()
        _chars = len(text)
        parts = []
        # ٢.٣.١٨٦: عملية واحدة لكل مجموعة مقاطع، والنماذج تتحمل مرة واحدة.
        # قبل كده كانت عملية جديدة لكل مقطع، وكل واحدة بتحمّل ٣ نماذج من الأول.
        logical = os.cpu_count() or 2
        # ٢.٣.١٩١: خيوط ORT على الأنوية الفيزيائية، لا على الخيوط المنطقية
        try:
            from alf import win as _win0
            phys = _win0.physical_cores() or 0
        except Exception:
            phys = 0
        cores = phys if phys > 0 else logical
        try:
            from alf import win as _win
            free_mb = _win.free_ram_mb()
        except Exception:
            free_mb = 0
        from alf import ttsspeed as _spd
        # ١.٢.٣٨: قرار المستخدم: عملية واحدة بكل الخيوط المنطقية، وبلا سقف ذاكرة
        # صناعي. العملية الواحدة هي أقل استخدام للذاكرة أصلًا (نسخة واحدة من
        # النموذج). وتهيئة المقارنة (عمليتان بنص الخيوط) تتقاس مرة على نفس
        # الكتاب، والأسرع المقاسة هي اللي تفضل.
        nproc, per_threads, _cfg_src = _spd.plan(cores, logical,
        ttsengine.max_procs(_eng))
        # مفيش قياس تلقائي ولا بند قياس. نقرأ المحفوظ ونستخدمه في صمت.
        try:
            for _ln in _spd.table_lines():
                _lg.info(_ln)
        except Exception as e:
            _lg.catch(e, 'worker.sweep.table')
        _lg0 = ('الذاكرة: الحرة=%s ميجا (بلا سقف) | العمليات=%d | الخيوط لكل عملية=%d'
        ' | التهيئة=%s'
        % (('%.0f' % free_mb) if (free_mb and free_mb > 0) else 'غير معروفة',
        nproc, per_threads, _cfg_src))
        groups = [[k for k in range(g, n_pieces, nproc)] for g in range(nproc)]
        groups = [g for g in groups if g]
        nproc = len(groups)
        # ٢.٣.١٩٦: الخيوط تتحدّد بعد معرفة عدد العمليات الفعلي، لا قبله.
        # قبل كده جملة قصيرة (مقطع واحد) كانت تاخد cores//3 خيوط بس،
        # يعني على جهاز ٨ أنوية تشتغل بخيطين وتضيّع ٦ أنوية.
        # ١.٢.٣٦: الخيوط على الخيوط المنطقية كلها، مش على الأنوية الفيزيائية وحدها،
        # عشان ما تفضلش أنوية عاطلة لما الذاكرة تحدّد عمليات أقل من الأنوية.
        # ١.٢.٣٧: وأربعة على الأقل لكل عملية، والتقليص بيتحسب بعدد العمليات الفعلي.
        per_threads = _spd.threads_for(logical, nproc)
        if _lg0:
            _lg.info(_lg0)
        emit(prog, {'event': 'stage',
        'msg': 'يُحوَّل النص إلى كلام: %d مقطعًا على %d عملية، %d خيطًا لكل عملية'
        ' — الملف: %s'
        % (n_pieces, nproc, per_threads,
        os.path.basename(str(srcf or '')) or '-')})
        _lg.info('تحويل النص: المقاطع=%d | العمليات=%d | الخيوط لكل عملية=%d | الأنوية=%d | الخيوط المنطقية=%d | الخطوات=%s'
        % (n_pieces, nproc, per_threads, cores, logical,
        len(groups)))
        piece_out = {}
        for pi in range(n_pieces):
            piece_out[pi] = (out if n_pieces == 1
            else os.path.join(job['output'], '.alfareed-tts-%d-%d.wav' % (i, pi)))
        plans = []
        for g, group in enumerate(groups):
            plan = {'pieces': [{'text': pieces[pi], 'out': piece_out[pi]} for pi in group]}
            plan.update(ttsengine.plan_fields(job, voice, _eng))
            pp = os.path.join(job['output'], '.alfareed-tts-plan-%d-%d.json' % (i, g))
            with open(pp, 'w', encoding='utf-8') as f:
                json.dump(plan, f, ensure_ascii=False)
            plans.append(pp)
        state = {'pieces_done': [0] * nproc, 'step': [0.0] * nproc,
        'nfe': [0] * nproc, 'mismatch': [],
        # ١.٢.٣٩: لحظة جاهزية المحرك في كل عملية، عشان الوقت المتبقي
        # يتحسب على زمن التوليد الفعلي لا على زمن تحميل النماذج.
        'ready': [0.0] * nproc,
        # ١.٢.٣٠: أول سطور من مخرج المحرك، تظهر في رسالة الفشل نفسها
        'head': [[] for _ in range(nproc)], 'lines': [0] * nproc}
        # ١.٢.٢١: المحرك الجديد بيبعت STEP لكل مقطع، وF5 لكل خطوة NFE.
        _piece_steps = ttsengine.step_unit(_eng) == 'piece'
        lock = threading.Lock()
        procs = []
        readers = []
        engine_jobs = []

        def _reader(g, proc, plan_path, n_in_group):
            try:
                for raw in iter(proc.stdout.readline, b''):
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line:
                        continue
                    with lock:
                        state['lines'][g] += 1
                        if len(state['head'][g]) < 5:
                            state['head'][g].append(line[:160])
                        if line.startswith('NFE '):
                            try:
                                state['nfe'][g] = int(line.split()[1])
                            except Exception:
                                pass
                        elif line.startswith('STEP '):
                            parts_ = line.split()
                            nfe = max(1, n_in_group)
                            try:
                            # ٢.٣.٢٠٦: النسبة من رقم الخطوة على عدد الخطوات،
                            # لا من الزمن على عدد الخطوات (كانت توصل ٩٩٪ عند ١٧/٣٢)
                                state['step'][g] = min(0.99, float(num) / float(nfe))
                            except Exception:
                                pass
                                # ٢.٣.١٩٦: سطر لكل خطوة: رقمها، وزمنها، والمنقضي والمتبقي
                            try:
                                num = int(parts_[1])
                                spent = float(parts_[2])
                                left = spent * (nfe - num) / max(1, num)
                                _lg.info('خطوة المحرك: %d/%d | الخطوة=%.1f ثانية'
                                ' | المنقضي=%.0f ثانية | المتبقي~%.0f ثانية'
                                ' | الخيوط=%d'
                                % (num, nfe, spent / max(1, num), spent, left,
                                per_threads))
                            except Exception as e:
                                _lg.catch(e, 'worker.tts_step_log')
                        elif line.startswith('THREADS '):
                            _lg.info('خيوط محرك الأصوات: ' + line[8:80])
                        elif line.startswith('PIECES '):
                        # ١.٢.٣٢: المشغّل يكتب كل ملف صوت على حدة، فالمحرك
                        # يعدّها ويبلّغ بالعدد الحقيقي أثناء العمل لا بعده.
                            try:
                                _dn = int(line.split()[1])
                            except Exception:
                                _dn = -1
                            if _dn > state['pieces_done'][g]:
                                state['pieces_done'][g] = min(_dn, n_in_group)
                        elif line.startswith('PIECE_DONE '):
                        # العدد مطلق لا تراكمي: واتس مانع للعدّ المزدوج
                            try:
                                _pk = int(line.split()[1])
                            except Exception:
                                _pk = 0
                            if _pk > state['pieces_done'][g]:
                                state['pieces_done'][g] = min(_pk, n_in_group)
                            state['step'][g] = 0.0
                        elif line.startswith('DROPPED'):
                        # ١.٢.٢١: تفاصيل تقنية للسجل فقط، مش سطر حالة
                            _lg.info('محارف ليست في مفردات الصوت: ' + line[8:200])
                        elif line.startswith('NOTES '):
                        # ١.٢.١٤: التشكيل والعلامات اتحوّلوا لتمثيل الصوت بيفهمه
                            _lg.info('تشكيل وعلامات: ' + line[6:400])
                        elif line.startswith('VOCAB_MISMATCH'):
                        # ١.٢.٢١: جدول النص في الملف مش مطابق لخريطة الصوت
                            state['mismatch'].append(line)
                            _lg.info('عدم توافق الصوت: ' + line[:300])
                        elif line.startswith('CLAMPED '):
                            _lg.info('رموز خارج جدول النموذج صُحّحت: ' + line[8:200])
                        elif line.startswith('LIMIT'):
                            _lg.info('حد رموز النموذج: ' + line)
                        elif line.startswith('LOAD ') or line.startswith('READY '):
                            if not state['ready'][g]:
                                state['ready'][g] = time.time()
                            _lg.info('محرك الأصوات: ' + line)
                        elif line.startswith('DONE '):
                            _lg.info('محرك الأصوات انتهى: ' + line)
                        else:
                        # ٢.٣.٢٠٧: أي سطر تاني (ومنه رسالة الخطأ) يتكتب في
                        # السجل، وإلا الفشل يبان كود ٨ من غير سبب.
                            _lg.info('محرك الأصوات: ' + line[:300])
            except Exception as e:
                _lg.catch(e, 'worker.tts_reader')

                # ١.٢.٢١: نفس سطر الحالة في المسارين (نص مفرد وكتاب): جارٍ تحويل النص
                # إلى كلام، والنسبة على الشريط.
        emit(prog, {'event': 'stage', 'msg': 'جارٍ تحويل النص إلى كلام'})
        try:
            for g, group in enumerate(groups):
            # ١.٢.٣١: عملية المحرك تُستدعى من بوابة العامل (--worker) بمفسّر
            # بمخرج (python.exe) لا pythonw.exe، وبملف وظيفة يحمل الوسائط.
                ejob = os.path.join(job['output'],
                '.alfareed-tts-engine-%d-%d.json' % (i, g))
                with open(ejob, 'w', encoding='utf-8') as f:
                    json.dump({'kind': 'tts_engine',
                    'argv': ['--tts-engine', vdir_use, plans[g],
                    str(per_threads), voice]},
                    f, ensure_ascii=False)
                engine_jobs.append(ejob)
                proc = subprocess.Popen([_eng_py, engine, '--worker', ejob],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=flags)
                procs.append(proc)
                th = threading.Thread(target=_reader, args=(g, proc, plans[g], len(group)))
                th.daemon = True
                th.start()
                readers.append(th)
        except Exception as e:
            for proc in procs:
                try:
                    proc.kill()
                except Exception:
                    pass
            emit(prog, {'event': 'fatal', 'msg': 'تعذّر تشغيل محرك الأصوات: %s' % e})
            return 7
            # نسبة التقدم: مجموع ما خلص في كل العمليات على عدد المقاطع
        t_tts0 = time.time()
        last_beat = 0.0
        # ١.٢.٣٩: متوسط محفوظ من تشغيل سابق (حروف/ثانية) يحرّك الشريط من أول
        # لحظة قبل أول مقطع مكتمل، بدل ما النسبة تفضل ٠٪ طول الوقت.
        try:
            _saved_cps = float(_spd.best_cps() or 0)
        except Exception:
            _saved_cps = 0.0
        _last_done_at = 0.0
        _chars_prev = 0
        while any(proc.poll() is None for proc in procs):
            with lock:
                pdone = sum(state['pieces_done'])
                done = pdone + (0.0 if _piece_steps else sum(state['step']))
                # ١.٢.٣٩: الإنتاجية الحقيقية بالحروف: كم حرفًا خلص من إجمالي
                # حروف الكتاب، في زمن التوليد الفعلي بعد جاهزية المحرك.
                _chars_done = 0
                for _g, _grp in enumerate(groups):
                    _k = min(len(_grp), state['pieces_done'][_g])
                    for _pi in _grp[:_k]:
                        _chars_done += len(pieces[_pi])
                _ready = [r for r in state['ready'] if r > 0]
            now = time.time()
            spent = now - t_tts0
            # ١.٢.٣٤: الوقت المتبقي من الإنتاجية المقاسة، لا من النسبة
            # (النسبة كانت صفرًا فأي حساب عليها يطلع غير معروف للآخر).
            # ١.٢.٣٩: الحروف المكتملة ÷ زمن التوليد × الحروف الباقية، وزمن
            # التوليد يبدأ من جاهزية المحرك لا من تشغيل العملية، فتحميل
            # النماذج ما يضخّمش التقدير.
            _gen_start = min(_ready) if _ready else t_tts0
            if _chars_done != _chars_prev:
                _chars_prev = _chars_done
                _last_done_at = now
            if _piece_steps:
            # ١.٢.٣٩: المحرك بيبلّغ عند نهاية المقطع فقط، فالشريط بيتحرك
            # بالإنتاجية المقاسة، ويثبت على الرقم الحقيقي عند كل مقطع.
                pct_all, left = _tts_progress(now, _gen_start, _last_done_at,
                _chars_done, _chars_total, _saved_cps)
                _frac = min(1.0, pct_all / 100.0)
            else:
                pct_all = 100.0 * done / max(1, n_pieces)
                left = _left_seconds(now - _gen_start, _chars_done, _chars_total)
                _frac = min(1.0, done / max(1, n_pieces))
                # ٢.٣.١٩٦: سطر كل ٥ ثواني في السجل، فما يبقاش فيه صمت ولا غموض
            if now - last_beat >= 5.0:
                last_beat = now
                _lg.info('تحويل النص: %s | المقاطع=%d/%d | الحروف=%d/%d'
                ' | المنقضي=%s | المتبقي~%s | الخيوط=%d'
                % (_pct_word(pct_all), pdone, n_pieces,
                _chars_done, _chars_total,
                _span_word(spent),
                _span_word(left) if left >= 0 else 'غير معروف',
                per_threads))
                # النسبة على مستوى الملف كله: كل ملف بياخد شريحة من الشريط
            emit(prog, {'event': 'progress',
            'pct': min(99.0, 100.0 * (i + _frac) / total),
            'left': left,
            'left_word': _span_word(left) if left >= 0 else ''})
            time.sleep(0.5)
        with lock:
            done = sum(state['pieces_done']) + (0.0 if _piece_steps else sum(state['step']))
        emit(prog, {'event': 'progress',
        'pct': min(99.0, 100.0 * (i + min(1.0, done / max(1, n_pieces))) / total),
        'left': 0.0, 'left_word': _span_word(0)})
        # ١.٢.٣٠: ننتظر خيوط القراءة قبل أي شيء، وإلا سطور المحرك تضيع
        # لما العملية تخرج بسرعة، ونشوف كود ٠ بلا أي تفسير.
        for _th in readers:
            try:
                _th.join(10.0)
            except Exception as e:
                from alf import logs as _lgj
                _lgj.catch(e, 'worker.tts_join')
                # ٢.٣.٢٠٧: كود خروج كل عملية يُكتب قبل أي تنظيف
        for _pi, _pr in enumerate(procs):
            _lg.info('محرك الأصوات: عملية %d | كود الخروج=%s' % (_pi + 1, _pr.returncode))
        bad = [proc.returncode for proc in procs if proc.returncode != 0]
        for pp in plans:
            try:
                os.remove(pp)
            except OSError:
                pass
        for _ej in engine_jobs:
            try:
                os.remove(_ej)
            except OSError:
                pass
                # ١.٢.٣١: سجل المحرك في ملف جانبه، يبقى بعد خروج العملية
        _engine_logs = [pp + '.out.txt' for pp in plans]
        _present = [p for p in _engine_logs if os.path.isfile(p)]
        if _present:
            _lg.info('سجل المحرك في ملف: %s' % ' | '.join(_present))
        if bad:
            for pi in range(n_pieces):
                try:
                    os.remove(piece_out[pi])
                except OSError:
                    pass
            if state.get('mismatch'):
                emit(prog, {'event': 'fatal',
                'msg': 'الصوت المنزّل نسخة قديمة وغير متوافق. '
                'احذفه من الإعدادات ثم نزّله مرة أخرى.'})
                return 8
            emit(prog, {'event': 'fatal',
            'msg': 'محرك الأصوات فشل (%s)' % '، '.join(str(b) for b in bad)})
            return 8
        missing = [pi for pi in range(n_pieces)
        if not (os.path.isfile(piece_out[pi]) and os.path.getsize(piece_out[pi]) > 1024)]
        if missing:
            for pi in range(n_pieces):
                try:
                    os.remove(piece_out[pi])
                except OSError:
                    pass
            _head = []
            for _g in range(len(state.get('head') or [])):
                for _ln in (state['head'][_g] or []):
                # ١.٢.٣٦: سطور العقد الداخلي (SPEC/MODEL/REF/INPUTS/THREADS/CLI)
                # ما تظهرش للمستخدم؛ رسالة الفشل تحمل كلام المحرك الحقيقي بس.
                    if not _ln or _ln in _head:
                        continue
                    if _ln.split(' ')[0] in ('SPEC', 'MODEL', 'REF', 'REF_MADE',
                    'INPUTS', 'THREADS', 'CLI', 'CHUNK',
                    'PIECES', 'EXIT'):
                        continue
                    _head.append(_ln)
            if not _head:
            # ١.٢.٣١: الأنبوب الفارغ ليس دليلًا على أن المحرك لم يتكلم.
            # ملف السجل الجانبي هو الشاهد الأخير.
                for _lf in _engine_logs:
                    try:
                        with open(_lf, encoding='utf-8', errors='replace') as _fh:
                            _lns = [x.strip() for x in _fh.read().splitlines() if x.strip()]
                    except OSError:
                        continue
                    for _ln in _lns:
                        if _ln not in _head:
                            _head.append(_ln)
                    if _head:
                        break
            _head = _head[:5]
            _msg = 'انتهى المحرك دون أن يكتب ملف صوت'
            if _head:
                _msg += '. أول سطور من المحرك: ' + ' / '.join(_head)
            else:
                _msg += '. المحرك لم يطبع أي سطر.'
            emit(prog, {'event': 'fatal', 'msg': _msg})
            return 9
        parts = [piece_out[pi] for pi in range(n_pieces)]
        if n_pieces > 1:
        # ١.٢.٣٥: مرحلة معلنة، وبلا نسبة: المقاطع خلصت والباقي تجميع وحفظ.
            emit(prog, {'event': 'stage', 'msg': 'جارٍ تجهيز الملف'})
            _t_cat = time.time()
            try:
                gap = 0.0
                try:
                    gap = float(job.get('gap') or 0)
                except Exception:
                    gap = 0.0
                _concat_wavs(parts, out, gap)
            except Exception as e:
                from alf import logs as _lg
                _lg.catch(e, 'worker.tts_concat')
                emit(prog, {'event': 'fatal', 'msg': 'تعذّر تجهيز الملف: %s' % e})
                return 10
            try:
                _lg.info('تجهيز الملف: %d مقطعًا في %.1f ثانية | الحجم=%d بايت'
                % (len(parts), time.time() - _t_cat,
                os.path.getsize(out) if os.path.isfile(out) else 0))
            except Exception as e:
                _lg.catch(e, 'worker.tts_concat_log')
            for pth in parts:
                try:
                    os.remove(pth)
                except OSError:
                    pass
                    # ١.٢.٢١: السرعة مرة واحدة. المحرك اللي بياخدها كمدخل مش بيتطبق عليها
                    # فلتر ffmpeg كمان، وإلا تتحسب مرتين.
        flt = [] if ttsengine.native_speed(_eng) else _filters(job, for_tts=True)
        if flt:
            emit(prog, {'event': 'stage', 'msg': 'يُضبط سرعة الصوت أو حدّته'})
            _apply(out, flt, prog)
        emit(prog, {'event': 'progress', 'pct': 100.0 * (i + 1) / total, 'done': i + 1, 'total': total})
        # ١.٢.٣٦: قياس السرعة الحقيقي لكل تشغيل: حروف/ثانية مع الإعداد المستخدم
        # ١.٢.٣٧: القياس بيتحفظ، والأسرع على الجهاز بيتستخدم في التشغيل اللي بعده.
        try:
            _el = max(0.001, time.time() - _t_file)
            _cps = _chars / _el
            _best = _spd.record(nproc, per_threads, _chars, _el, n_pieces)
            _lg.info('قياس السرعة: التهيئة=%d عملية × %d خيط | المصدر=%s'
            ' | المقاطع المكتملة=%d/%d | الزمن=%.1f ثانية | الحروف=%d'
            ' | الحروف لكل ثانية=%.2f'
            % (nproc, per_threads, _cfg_src, n_pieces, n_pieces,
            _el, _chars, _cps))
            if _best:
                _lg.info('أفضل تهيئة على هذا الجهاز: العمليات=%d | الخيوط لكل عملية=%d'
                ' | الحروف لكل ثانية=%.2f'
                % (int(_best.get('nproc') or 0), int(_best.get('threads') or 0),
                float(_best.get('cps') or 0)))
            _cmp = _spd.compare()
            if _cmp:
                _lg.info(_cmp)
        except Exception as e:
            _lg.catch(e, 'worker.tts.speed')
            # ١.٢.٣١: بعد النجاح لا حاجة لملف سجل المحرك، ومجلد الناتج يبقى نظيفًا.
        for _lf in _engine_logs:
            try:
                os.remove(_lf)
            except OSError:
                pass
                # ٢.٣.١٩٠: النموذج بيسحب عشوائية جوه ONNX Runtime، فالصوت بيختلف شوية
                # بين تشغيلين بنفس المدخل. السطر ده بيسجّلها عشان ما تتحسبش مشكلة.
        _lg.info('ملاحظة: توليد الصوت يحتوي عشوائية داخلية، فقد يختلف قليلًا بين تشغيلين '
        'بنفس النص والصوت والإعدادات. الملف=%s' % os.path.basename(out))
    return 0


def _gaps_flag():
    """موديول تنظيف الفراغات — ما بيتحمّلش خالص لو الخيار مقفول."""
    from alf import gaps
    return gaps


    # أنواع ما بيخصّهاش النطاق: النص والكتاب مش صوت
_NO_RANGE_KINDS = ('tts', 'audiobook', 'bookocr')


def _cut_range(job, prog):
    """يقص النطاق مرة واحدة لكل الأدوات قبل أي محرك.

    بيرجّع مسار الدخل الجاهز. اسم الملف المقصوص بنفس اسم الأصل، عشان أسماء
    النواتج ما تتغيّرش. ولو مفيش نطاق أو فشل القص، يرجّع الأصل كما هو.
    """
    a = job.get('range_a')
    b = job.get('range_b')
    src = job.get('input') or ''
    if a is None or b is None:
        return src
    if str(job.get('kind') or '') in _NO_RANGE_KINDS:
        return src
    try:
        a = float(a)
        b = float(b)
    except Exception:
        return src
    if b <= a:
        return src
    if os.path.isdir(src):
        _logs.info('النطاق: المدخل مجلد، فلا يُقص هنا')
        return src
    try:
        from alf import ffmpeg as _ff
        d = tempdirs.make('alfareed-range-', 'وسيط النطاق')
        base = os.path.splitext(os.path.basename(src))[0] or 'range'
        cut_path = os.path.join(d, base + '.wav')
        emit(prog, {'event': 'stage',
        'msg': 'النطاق المحدد: من %.0f إلى %.0f ثانية' % (a, b)})
        rc, _o, err = _ff.cut(src, cut_path, a, b)
        if rc == 0 and os.path.isfile(cut_path) and os.path.getsize(cut_path) > 44:
            _logs.info('النطاق: قُص المقطع | من %.1f إلى %.1f | المدة %.1f | الأصل=%s'
            % (a, b, b - a, os.path.basename(src)))
            return cut_path
        _logs.error('النطاق: تعذّر القص، وسيُعالج المقطع كاملًا | %s' % str(err)[:200])
        emit(prog, {'event': 'stage', 'msg': 'تعذّر قص النطاق، وسيُعالج المقطع كاملًا'})
    except Exception as e:
        _logs.catch(e, 'worker.range_cut')
    return src


def _boot_env_line():
    """سطر واحد عند بدء العامل: الأنوية وأي متغير بيئة مؤثر في السرعة.

    الغرض: أي بلاغ عن البطء يتفسّر من السجل نفسه، لا بالتخمين. ممنوع استيراد
    torch هنا: استيراده قبل ضبط الخيوط يثبّت إعدادات وقت التشغيل.
    """
    try:
        from alf import logs as _lg
    except Exception:
        _lg = None
    cores = os.cpu_count() or 0
    keys = ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_THREAD_LIMIT',
    'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'KMP_BLOCKTIME',
    'KMP_AFFINITY', 'ORT_NUM_THREADS')
    env = ' '.join('%s=%s' % (k, os.environ.get(k, '-')) for k in keys)
    line = 'بدء العامل: أنوية المعالج=%d | متغيرات مؤثرة: %s' % (cores, env)
    try:
        if _lg is not None:
            _lg.info(line)
            _lg.timing(line)
    except Exception:
        pass
    return line


def run_job(job_path):
    _boot_env_line()
    with open(job_path, encoding='utf-8') as f:
        job = json.load(f)
    prog = job['progress']
    emit(prog, {'event': 'start', 'time': time.time()})
    kind = job.get('kind', 'pymss')
    # نوبة مستقلة لهذه الوظيفة: مجلد فكّ النماذج الخاص بها، ويُحذف هو وحده في النهاية
    _run_id = ''
    try:
        from alf import modelstore as _ms_run
        _run_id = _ms_run.start_run(job.get('run') or os.path.basename(str(job_path)))
    except Exception as e:
        _run_id = ''
        try:
            from alf import logs as _lg_run
            _lg_run.catch(e, 'worker.start_run')
        except Exception:
            pass
    try:
    # النطاق: قص واحد قبل أي أداة، عشان كل الأدوات تحترمه
        cut = _cut_range(job, prog)
        if cut and cut != job.get('input'):
            job['input'] = cut
            # القص حصل خلاص: ما يتكررش جوه أداة الفصل
            job['range_a'] = None
            job['range_b'] = None
        if kind == 'pymss':
            rc = run_pymss(job, prog)
        elif kind == 'ffmpeg':
            rc = run_ffmpeg(job, prog)
        elif kind == 'deepfilter':
            rc = run_deepfilter(job, prog)
        elif kind == 'audiobook':
            rc = run_audiobook(job, prog)
        elif kind == 'stems6':
            rc = run_stems6(job, prog)
        elif kind == 'mossformer':
            rc = run_mossformer(job, prog)
        elif kind == 'whisper':
            rc = run_whisper(job, prog)
        elif kind == 'recite':
            rc = run_recite(job, prog)
        elif kind == 'tts':
            rc = run_tts(job, prog)
        elif kind == 'bookocr':
            rc = run_bookocr(job, prog)
        else:
            emit(prog, {'event': 'fatal', 'msg': 'نوع أداة غير معروف: ' + str(kind)})
            rc = 2
        if (rc == 0 and str(job.get('gaps') or '') == '1'
        and getattr(_gaps_flag(), 'ENABLED', False)):
        # خيار تنظيف الفراغات: مطفأ افتراضيًا، وبيشتغل على ستيم الصوت بس
            try:
                from alf import gaps as _gaps
                done = _gaps.clean_outputs(
                job.get('output'),
                log=lambda st: _logs.info(
                'تنظيف الفراغات: الفراغات=%d | أقصر=%d مللي | خفض=%d dB'
                % (st['gaps'], st['shortest_ms'], st['cut_db'])))
                if not done:
                    _logs.info('تنظيف الفراغات: لا يوجد ستيم صوت في النواتج — لم يُنفَّذ')
            except Exception as e:
                _logs.catch(e, 'worker.gaps')
        emit(prog, {'event': 'done', 'rc': rc, 'time': time.time()})
        return rc
    except Exception as e:
        emit(prog, {'event': 'fatal', 'msg': '%s: %s' % (type(e).__name__, e),
        'tb': traceback.format_exc()[-2000:]})
        return 9
    finally:
    # النسخ المفكوكة بالاسم الأصلي تتحذف فورًا بعد الوظيفة، نجحت أو فشلت
        try:
            from alf import modelstore as _ms
            # ٢.٣.٢٠٤: القفل يُفتح هنا فقط — بعد ما كل عمليات المحرك ماتت
            # (run_tts بيرجع بعد proc.poll() لكل عملية) — ثم تُحذف النوبة.
            _ent = _ms._RUNS.get(_run_id) if _run_id else None
            if isinstance(_ent, dict):
                _ent['busy'] = False
            _ms.end_run(_run_id)
        except Exception as e:
            _logs.catch(e, 'worker.clear_session')
            # كل مؤقتات الوظيفة تتحذف بمجرد انتهائها، نجحت أو فشلت
        try:
            tempdirs.cleanup('انتهاء العملية')
        except Exception as e:
            _logs.catch(e, 'worker.temps')


def main():
# ١.٢.٣١: عملية المحرك تدخل من بوابة العامل نفسها (--worker)، لا من بوابة
# العلم --tts-engine-gguf. السبب: ملف alfareed.pyw لا يصله تحديث الكود،
# فالنسخة المركّبة من المثبّت لا تعرف ذلك العلم، وكانت عملية المحرك تسقط
# إلى الإقلاع، تجد نسخة شغالة، وتخرج بكود ٠ بلا سطر واحد من المخرج.
    path = sys.argv[1]
    job = None
    try:
        with open(path, encoding='utf-8') as f:
            job = json.load(f)
    except Exception:
        job = None
    if isinstance(job, dict) and job.get('kind') == 'tts_engine':
        return run_tts_engine(job)
    return run_job(path)


def run_tts_engine(job):
    """عملية المحرك: تنفّذ وحدة محرك الأصوات في هذه العملية نفسها.

    مخرجها يمر في الأنبوب كما كان، ويكتب أيضًا في ملف جانبه، فالتشخيص لا يعتمد
    على وجود مخرج قياسي في هذه العملية.
    """
    from alf import tts_gguf
    argv = [str(a) for a in (job.get('argv') or [])]
    try:
        return int(tts_gguf.main(argv) or 0)
    except SystemExit as e:
        try:
            return int(e.code or 0)
        except Exception:
            return 9
    except Exception as e:
        try:
            sys.stderr.write('FAIL تعذّر تشغيل محرك الأصوات: %s: %s\n'
            % (type(e).__name__, e))
            sys.stderr.flush()
        except Exception:
            pass
        return 9


def serve(ready_path, queue_path):
    """العامل الدائم: بيحمّل مكتبات المحرك مرة واحدة، وبعدها بياخد الوظايف من ملف طابور.

    الفايدة: أول عملية بتدفع تمن تحميل torch وpymss، وكل عملية بعدها في نفس
    الجلسة بتبدأ على طول. لو العامل مات، البرنامج بيرجع يشغّل عامل عادي.
    """
    from alf import logs as _logs
    from alf import paths as _paths
    # البيئة لازم تتظبط قبل الاستيراد، وإلا المحرك بيفتح ببيئة فاضية
    try:
        os.environ['PYMSS_USER_MODELS'] = os.path.join(_paths.data_dir(),
        'user_models.json')
    except Exception as e:
        _logs.catch(e, 'worker.serve.env')
    for _v in ('PYMSS_CATALOG_OFFLINE', 'HF_HUB_OFFLINE'):
        os.environ.pop(_v, None)
    _ensure_bin_path()
    t0 = time.time()
    try:
        import torch # noqa: F401 تحميل مرة واحدة بس
        import pymss.cli # noqa: F401
        _logs.info('العامل الدائم: مكتبات المحرك اتحملت في %0.1f ثانية'
        % (time.time() - t0))
    except Exception as e:
        _logs.catch(e, 'worker.serve.preload')
    try:
        with open(ready_path, 'w', encoding='utf-8') as f:
            f.write('ready\n')
    except Exception as e:
        _logs.catch(e, 'worker.serve.ready')
    done = 0
    while True:
        line = ''
        try:
            if os.path.isfile(queue_path):
                with open(queue_path, encoding='utf-8') as f:
                    lines = [x.strip() for x in f if x.strip()]
                if len(lines) > done:
                    line = lines[done]
                    done = len(lines)
        except Exception as e:
            _logs.catch(e, 'worker.serve.queue')
        if line:
            if line == 'quit':
                return 0
            try:
                run_job(line)
            except Exception as e:
                _logs.catch(e, 'worker.serve.job')
            continue
        time.sleep(0.2)


if __name__ == '__main__':
    if '--serve' in sys.argv:
        i = sys.argv.index('--serve')
        sys.exit(serve(sys.argv[i + 1], sys.argv[i + 2]))
    sys.exit(main())
