# -*- coding: utf-8 -*-
"""فحص مسار فتح كل أداة واختيار ملف، بأوضاع مختلفة للوضع الليلي.

ALF_ORDER: before | after | show | off   (مكان نداء apply_appearance)
ALF_THEME: dark | light
كل تشغيل بيكتب ملف خطوات باسم مستقل، فآخر سطر بيقول الخطوة اللي قفلت عندها.
"""
import os
import sys
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ORDER = (os.environ.get('ALF_ORDER') or 'before').strip()
THEME = (os.environ.get('ALF_THEME') or 'dark').strip()
OUT = os.path.join(os.environ.get('TEMP') or '.', 'toolpick-%s-%s.txt' % (ORDER, THEME))


def say(s):
    try:
        with open(OUT, 'a', encoding='utf-8') as f:
            f.write('%s\n' % s)
    except Exception:
        pass
    try:
        print(s)
        sys.stdout.flush()
    except Exception:
        pass


src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(src.split('def main(')[0])
_load_blobs()
_install()

say('START order=%s theme=%s' % (ORDER, THEME))
import wx  # noqa: E402

say('wx.version=%s' % wx.version())
app = wx.App(False)
from alf import ui, tools, settings, logs  # noqa: E402

settings.set('theme', THEME)
say('settings.theme=%s' % settings.get('theme'))
say('app has MSWEnableDarkMode=%s' % hasattr(app, 'MSWEnableDarkMode'))
for name in ('DarkMode_Auto', 'DarkMode_Always', 'DarkMode_Never'):
    say('  %s=%r' % (name, getattr(app, name, 'MISSING')))


def appearance(where):
    say('apply_appearance at %s' % where)
    try:
        ok = ui.apply_appearance(app)
        say('  returned %r' % ok)
    except Exception as e:
        say('  raised %r' % e)
    try:
        ap = app.GetAppearance()
        say('  app.GetAppearance().IsDark()=%r' % ap.IsDark())
    except Exception as e:
        say('  appearance read failed: %r' % e)


if ORDER == 'before':
    appearance('before-frame')
frame = ui.MainFrame()
say('frame built')
if ORDER == 'after':
    appearance('after-frame-before-show')
frame.Show()
say('frame shown | tools=%d' % len(tools.COMBO))
if ORDER == 'show':
    appearance('after-show')
for _ in range(20):
    wx.Yield()
    time.sleep(0.05)

try:
    frame._ask = lambda *a, **k: False
except Exception:
    pass

for i, tool in enumerate(tools.COMBO):
    say('tool %d %s' % (i, tool.get('key')))
    try:
        frame.set_tool(i)
        for _ in range(5):
            wx.Yield()
    except Exception:
        say('EXC tool ' + traceback.format_exc()[-600:])
    say('  alive after %s' % tool.get('key'))

real_dlg = wx.FileDialog


class FakeDlg(object):
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return wx.ID_CANCEL

    def GetPath(self):
        return ''

    def Destroy(self):
        pass


wx.FileDialog = FakeDlg
for i, tool in enumerate(tools.COMBO):
    try:
        frame.set_tool(i)
        for _ in range(3):
            wx.Yield()
        frame.on_pick_any(None)
        for _ in range(3):
            wx.Yield()
    except Exception:
        say('EXC pick ' + traceback.format_exc()[-600:])
    say('  pick-cancel ok %s' % tool.get('key'))
wx.FileDialog = real_dlg

say('real dialog test: opening')
closed = {'n': 0}


def closer():
    for w in wx.GetTopLevelWindows():
        try:
            if isinstance(w, wx.Dialog):
                w.EndModal(wx.ID_CANCEL)
                closed['n'] += 1
                say('closed dialog %r' % w.GetTitle())
        except Exception:
            pass
    if not closed['n']:
        say('no dialog window found to close')


wx.CallLater(4000, closer)
try:
    frame.set_tool(0)
    for _ in range(3):
        wx.Yield()
    frame.on_pick_any(None)
    say('real dialog returned | alive')
except Exception:
    say('EXC real ' + traceback.format_exc()[-800:])
say('DONE closed=%d' % closed['n'])
