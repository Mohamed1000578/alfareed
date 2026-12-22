"""نقطة تشغيل الفريد: تفكّ كود البرنامج من كتلة مشفّرة في الذاكرة، ولا يوجد
ملف بايثون مقروء للبرنامج على القرص.

الطريقة: كتلة واحدة (code.dat) مشفّرة AES-256-GCM، جوّاها كل وحدات alf
مضغوطة. المستورد المخصّص تحت بيقرا الكتلة، بيفكّها، وبيترجم الوحدة في الذاكرة
وقت الاستيراد. أي تعديل في الكتلة (ولو بايت) بيمنع الفتح برسالة عربية.
"""
import hashlib
import importlib.abc
import importlib.util
import os
import sys
import time
import traceback
import zlib

HERE = os.path.dirname(os.path.abspath(sys.argv[0]))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

MAGIC = b'ALFCODE1'
MAGIC_PYC = b'\xa7\r\r\n'      # رأس ملف بايثون ٣٫١١ المترجم
CODE_FILE = 'code.dat'
_SEED = ('alfareed-code-v1|' + '|'.join([
    'c7', 'code', 'inner', 'q9', 'alm', 'boot', 'w2z', 'sec',
    'r8', 'moh', 'ayed', 'klf', '31', 'nd', 'cb', 'ult'])).encode('utf-8')
_CACHE = {'blobs': None, 'bad': ''}


def _key():
    return hashlib.sha256(_SEED).digest()


def _aes():
    try:
        from Crypto.Cipher import AES
        return AES
    except Exception:
        return None


def _xor_stream(nonce, n):
    key = _key()
    out = bytearray()
    i = 0
    while len(out) < n:
        out.extend(hashlib.sha256(key + nonce + i.to_bytes(8, 'big')).digest())
        i += 1
    return bytes(out[:n])


def _decrypt(raw):
    """يفكّ كتلة الكود. بيرمي ValueError لو اتعدّلت."""
    aes = _aes()
    if not raw.startswith(MAGIC):
        raise ValueError('كتلة الكود غير صالحة')
    body = raw[len(MAGIC):]
    if len(body) < 32 + 28:
        raise ValueError('كتلة الكود ناقصة')
    want = body[:32]
    nonce, tag = body[32:44], body[-16:]
    ct = body[44:-16]
    if aes is not None:
        c = aes.new(_key(), aes.MODE_GCM, nonce=nonce, mac_len=16)
        try:
            data = c.decrypt_and_verify(ct, tag)
        except ValueError:
            raise ValueError('كتلة الكود معدّلة')
    else:
        # خطة احتياطية بدون مكتبة: البصمة اللي برّه الكتلة هي اللي تكشف التعديل
        data = bytes(a ^ b for a, b in zip(ct, _xor_stream(nonce, len(ct))))
    if hashlib.sha256(data).digest() != want:
        raise ValueError('كتلة الكود معدّلة')
    return data


def _load_blobs():
    """(اسم الوحدة → مصدرها) من الكتلة المشفّرة."""
    if _CACHE['blobs'] is not None:
        return _CACHE['blobs']
    p = os.path.join(HERE, CODE_FILE)
    try:
        with open(p, 'rb') as f:
            raw = f.read()
    except OSError:
        raise ValueError('ملف كود البرنامج غير موجود')
    plain = _decrypt(raw)
    blob = zlib.decompress(plain)
    hlen = int.from_bytes(blob[:4], 'big')
    import json
    header = json.loads(blob[4:4 + hlen].decode('utf-8'))
    body = blob[4 + hlen:]
    out = {}
    for name, ent in header.get('modules', {}).items():
        off, size = int(ent['off']), int(ent['len'])
        out[name] = body[off:off + size]
    _CACHE['blobs'] = out
    return out


def _code_from(data, name):
    """كود قابل للتنفيذ: من ملف مترجم (pyc) أو من نص، في الذاكرة فقط."""
    if data[:4] == MAGIC_PYC:
        import marshal
        return marshal.loads(data[16:])
    return compile(data, '<%s>' % name, 'exec')


class _Loader(importlib.abc.Loader):
    """يحوّل مصدر الوحدة المفكوك إلى كود ويعملّه تنفيذ في الذاكرة."""

    def __init__(self, name, data, is_pkg):
        self.name = name
        self.data = data
        self._is_pkg = is_pkg

    def create_module(self, spec):
        return None

    def is_package(self, fullname):
        return self._is_pkg

    def get_source(self, fullname):
        if self.data[:4] == MAGIC_PYC:
            return None
        return self.data.decode('utf-8', 'replace')

    def get_filename(self, fullname):
        return '<%s>' % fullname

    def get_code(self, fullname):
        return _code_from(self.data, fullname)

    def exec_module(self, module):
        exec(_code_from(self.data, self.name), module.__dict__)


class _Finder(importlib.abc.MetaPathFinder):
    """يبحث عن وحدات alf في الكتلة المشفّرة بدل القرص."""

    def find_spec(self, fullname, path=None, target=None):
        if not (fullname == 'alf' or fullname.startswith('alf.')):
            return None
        try:
            blobs = _load_blobs()
        except ValueError as e:
            _CACHE['bad'] = str(e)
            return None
        data = blobs.get(fullname)
        if data is None:
            return None
        is_pkg = fullname == 'alf' or (fullname + '.__init__') in blobs
        return importlib.util.spec_from_loader(fullname, _Loader(fullname, data, is_pkg),
                                               is_package=is_pkg)


def _install():
    for f in list(sys.meta_path):
        if isinstance(f, _Finder):
            return
    sys.meta_path.insert(0, _Finder())


def _fail(msg):
    """رسالة عربية واضحة قبل أي واجهة، وصفارة فشل."""
    try:
        import ctypes
        ctypes.windll.kernel32.Beep(300, 1500)
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, 'الفريد', 0x00000010)
    except Exception:
        pass


def _enable_crash_log():
    """سجل انهيار native: لو البرنامج مات من غير استثناء بايثون، يتكتب ملف.

    faulthandler بيكتب مسار بايثون لحظة الانهيار، فبيبان آخر خطوة وصلها البرنامج.
    """
    try:
        import faulthandler
        base = os.environ.get('LOCALAPPDATA') or os.environ.get('TEMP') or '.'
        d = os.path.join(base, 'الفريد')
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            d = base
        f = open(os.path.join(d, 'crash.log'), 'a', encoding='utf-8', errors='replace')
        f.write('\n===== تشغيل جديد: %s =====\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
        f.flush()
        faulthandler.enable(file=f, all_threads=True)
        globals()['_CRASH_FILE'] = f
    except Exception:
        pass
    try:
        import threading
        import traceback

        def _hook(args):
            try:
                with open(os.path.join(os.environ.get('LOCALAPPDATA') or '.',
                                       'الفريد', 'crash.log'), 'a',
                          encoding='utf-8', errors='replace') as fh:
                    fh.write('\n=== استثناء في خيط ===\n')
                    traceback.print_exception(args.exc_type, args.exc_value,
                                              args.exc_traceback, file=fh)
            except Exception:
                pass
        threading.excepthook = _hook
    except Exception:
        pass


def _short_fail(msg):
    """رسالة فشل قصيرة على stderr، تظهر في سجل البرنامج بلا استثناء كامل."""
    try:
        sys.stderr.write('FAIL %s\n' % msg)
        sys.stderr.flush()
    except Exception:
        pass


def main():
    _enable_crash_log()
    try:
        _load_blobs()
    except ValueError as e:
        _fail('%s.\n\nالبرنامج لن يعمل ببيانات مغلوطة. ركّب البرنامج من جديد.' % e)
        return 6
    except Exception as e:
        _fail('تعذّر تحميل كود البرنامج: %s' % e)
        return 7
    _install()
    # أوضاع داخلية: العامل ومحرك الأصوات بيشتغلوا من نفس الملف المقروء الوحيد
    if '--worker' in sys.argv:
        # العلم بيتشال قبل التشغيل: العامل بيقرا مسار الوظيفة من argv[1]
        i = sys.argv.index('--worker')
        sys.argv = ['worker'] + sys.argv[i + 1:]
        import runpy
        # ١.٢.٣٠: ممنوع الخروج بنجاح من غير تنفيذ فعلي
        runpy.run_module('alf.worker', run_name='__main__')
        _short_fail('وحدة العامل لم تنفّذ نفسها')
        return 12
    # ١.٢.٣١: أي علم يبدأ بـ--tts-engine (مثل --tts-engine-gguf) يوجّه إلى
    # وحدة محرك الأصوات. العامل
    # نفسه لم يعد يعتمد على هذا العلم (عملية المحرك تمر من --worker)، وهذا
    # المسار باق للتشخيص المباشر وللتوافق مع النسخ التي تعرفه.
    _efl = [a for a in sys.argv if a.startswith('--tts-engine')]
    if _efl:
        # ١.٢.٢٤: محرك الأصوات GGUF وحدة مستقلة، بنفس عقد العملية.
        i = sys.argv.index(_efl[0])
        sys.argv = ['tts_gguf', '--tts-engine'] + sys.argv[i + 1:]
        import runpy
        # ١.٢.٣٠: ممنوع الخروج بنجاح من غير تنفيذ فعلي. الوحدة تنتهي دائمًا
        # بـsys.exit(كود)؛ لو رجعت عادي يبقى ما اتنفذتش، وده فشل صريح بكود ١٢
        # بدل ما يبان «نجاح» بلا ملف صوت.
        runpy.run_module('alf.tts_gguf', run_name='__main__')
        _short_fail('وحدة محرك الأصوات لم تنفّذ نفسها')
        return 12
    try:
        from alf import boot
    except Exception:
        _fail('تعذّر تحميل كود البرنامج.\n\n%s' % traceback.format_exc()[-1200:])
        return 8
    return boot.run()


if __name__ == '__main__':
    sys.exit(main())
