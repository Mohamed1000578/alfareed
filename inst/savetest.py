"""اختبار الحفظ الكامل على مرحلتين: ضبط المجلد في عملية، ثم الحفظ في عملية جديدة.

phase=set   : يضبط مجلد الحفظ في الإعدادات ويطبع مسار الملف ومحتواه.
phase=read  : عملية جديدة تقرأ الإعدادات من الملف، ثم تشغّل دالة الحفظ الحقيقية
              على ٦ ملفات صوت حقيقية، وتتأكد أن الملفات ظهرت في المجلد المخصص.
"""
import os
import sys
import tempfile
import types

os.environ['ALFAREED_NO_BOT'] = '1'
os.environ['ALFAREED_TEST_DEVICE'] = '1'
os.environ.pop('ALF_ALLOW_NET', None)

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

import wx
from alf import ffmpeg as ff
from alf import settings, ui

FAILS = []
PHASE = sys.argv[1] if len(sys.argv) > 1 else 'read'
TARGET = sys.argv[2] if len(sys.argv) > 2 else ''


class _DummyDialog(object):
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return wx.ID_OK

    def Destroy(self):
        pass


class _Stub(object):
    def __init__(self, save_dir):
        self._save_dir = save_dir
        self._dir_picked = True
        self.res_files = []
        self.saved_paths = set()
        self.res_saved = False

    def announce(self, *a, **k):
        print('ANNOUNCE:', ' '.join(str(x) for x in a))

    def set_name(self, *a, **k):
        pass

    def _clean_work_dirs(self, items):
        pass

    def _all_saved(self):
        return True

    def _save_gain(self, path):
        return [], ''

    def _save_args(self, fmt, quality):
        return ['-c:a', 'pcm_s16le']


def settings_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'x')


def main():
    from alf import paths
    sp = os.path.join(paths.data_dir(), 'settings.json')
    print('data_dir=%s' % paths.data_dir())
    print('settings.json=%s' % sp)
    if PHASE == 'set':
        if not TARGET:
            print('FAIL: no target dir')
            return 1
        os.makedirs(TARGET, exist_ok=True)
        settings.set_many({'saveDir': TARGET, 'fmt': 'WAV', 'quality': 'mid'})
        print('wrote saveDir=%r' % TARGET)
        print('file exists=%s' % os.path.isfile(sp))
        try:
            print('file says: %s' % open(sp, encoding='utf-8').read()[:600])
        except Exception as e:
            print('file read failed: %s' % e)
        print('get after write=%r' % settings.get('saveDir'))
        return 0

    # phase=read: عملية جديدة
    print('get from file=%r' % settings.get('saveDir'))
    try:
        print('file says: %s' % open(sp, encoding='utf-8').read()[:600])
    except Exception as e:
        print('file read failed: %s' % e)
    if str(settings.get('saveDir') or '') != TARGET:
        FAILS.append('الإعدادات ما رجعتش المجلد بعد إعادة التشغيل: %r' % settings.get('saveDir'))

    wx.MessageDialog = _DummyDialog
    ui.wx.MessageDialog = _DummyDialog

    save_dir = TARGET or tempfile.mkdtemp(prefix='save-target-')
    work = tempfile.mkdtemp(prefix='work-src-')
    print('save_dir=%s' % save_dir)
    print('work=%s' % work)

    words = ['صوت', 'طبول', 'باص', 'جيتار', 'بيانو', 'بقية الآلات']
    base = 'أغنية تجربة'
    items = []
    for i, w in enumerate(words):
        p = os.path.join(work, '%s - %s.wav' % (base, w))
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-f', 'lavfi',
                             '-i', 'sine=frequency=%d:duration=0.3' % (300 + 40 * i),
                             '-ac', '1', '-ar', '44100', '-c:a', 'pcm_s16le', p])
        if rc != 0 or not os.path.isfile(p):
            FAILS.append('تعذّر تجهيز ملف الاختبار %s: %s' % (w, (se or '')[-200:]))
            continue
        items.append((p, w))
    print('prepared %d real wav files' % len(items))

    stub = _Stub(save_dir)
    stub._save_dir_now = types.MethodType(ui.MainFrame._save_dir_now, stub)
    stub.save_dir = types.MethodType(ui.MainFrame.save_dir, stub)
    stub.show_save_dir = types.MethodType(ui.MainFrame.show_save_dir, stub)
    ui.MainFrame._save_items(stub, items, 'اختبار الحفظ', ask=False, keep_ui=True)

    print('--- files in save dir:')
    got = sorted(os.listdir(save_dir))
    for name in got:
        print('   %s (%d bytes)' % (name, os.path.getsize(os.path.join(save_dir, name))))
    expected = sorted('%s - %s.wav' % (base, w) for w in words)
    if got != expected:
        FAILS.append('المجلد فيه %s والمتوقع %s' % (got, expected))

    print('FAILS=%d' % len(FAILS))
    for f in FAILS:
        print('FAIL ' + f)
    return 1 if FAILS else 0


sys.exit(main())
