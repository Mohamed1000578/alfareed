"""اختبار الحفظ الفعلي: ملفات في مجلد العمل تنتقل إلى مجلد حفظ مخصص.

يشغّل دالة الحفظ الحقيقية (ui._save_items) على ملفات وهمية بأسماء ستيمات
«فصل التراكات»، ويتأكد أن الملفات ظهرت في المجلد المخصص بالاسم الصحيح.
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
from alf import settings, ui

FAILS = []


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
        pass

    def set_name(self, *a, **k):
        pass

    def _clean_work_dirs(self, items):
        pass

    def _all_saved(self):
        return True


def main():
    wx.MessageDialog = _DummyDialog
    ui.wx.MessageDialog = _DummyDialog

    save_dir = tempfile.mkdtemp(prefix='save-target-')
    work = tempfile.mkdtemp(prefix='work-src-')
    print('save_dir=%s' % save_dir)
    print('work=%s' % work)

    settings.set('saveDir', save_dir)
    settings.set('fmt', 'WAV')
    print('settings saveDir=%r' % settings.get('saveDir'))

    words = ['صوت', 'طبول', 'باص', 'جيتار', 'بيانو', 'بقية الآلات']
    base = 'أغنية تجربة'
    items = []
    for w in words:
        p = os.path.join(work, '%s - %s.wav' % (base, w))
        with open(p, 'wb') as f:
            f.write(b'RIFF' + b'\x00' * 100)
        items.append((p, w))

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

    print('--- files left in work dir: %d' % len(os.listdir(work)))
    print('FAILS=%d' % len(FAILS))
    for f in FAILS:
        print('FAIL ' + f)
    return 1 if FAILS else 0


sys.exit(main())
