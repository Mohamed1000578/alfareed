"""النوافذ الفرعية: بنفس أسماء ونصوص النسخة القديمة، وكلها مقروءة بالأسهم.

درس: كل قائمة تُبنى من بيانات لم تُقرأ بعد = قائمة بعنصر واحد، والفشل صامت.
لذلك لا تُبنى قائمة النطاق إلا بعد معرفة الطول، ويُسجَّل عددها ومصدره.

- نافذة نص للقراءة فقط (دليل الاستخدام، الجديد، عن البرنامج، الإشعارات)
- محرر الاختصارات (قائمة + خانة كتابة + حفظ التغييرات + استعادة + إغلاق)
- إرسال اقتراح، التواصل مع المطور، إيميل المطور، واتساب المطور
- التحديث، ونموذج التفريغ
"""
import os
import tempfile
import threading
import time

import wx

from . import (a11y, bridge, codeupdate, download, engine, errtext, keys, logs,
models, names, settings, tempdirs, texts, ttsengine, updates, win, ux)
from .texts import t

FONT_PT = 13


def _acc(name, fallback=0):
    """اسم ثابت من wx مع بديل آمن لو ليس موجود في النسخة المركّبة."""
    return getattr(wx, name, fallback)


def press_focused(win_obj):
    """الإنتر ينفّذ الزر الذي عليه التركيز في أي نافذة. بيرجع True لو نفّذ شيء."""
    try:
        w = win_obj.FindFocus()
        if w is None:
            return False
        if isinstance(w, wx.Button):
            evt = wx.CommandEvent(wx.wxEVT_BUTTON, w.GetId())
            evt.SetEventObject(w)
            w.GetEventHandler().ProcessEvent(evt)
            return True
        if isinstance(w, (wx.CheckBox, wx.RadioButton)):
            w.SetValue(not w.GetValue())
            evt = wx.CommandEvent(wx.wxEVT_CHECKBOX, w.GetId())
            evt.SetEventObject(w)
            w.GetEventHandler().ProcessEvent(evt)
            return True
    except Exception as e:
        logs.catch(e, 'dialogs.press_focused')
    return False


def _ar_num(n):
    """أرقام عربية للعرض، مثل باقي الواجهة."""
    try:
        return str(int(n)).translate({ord('0'): '\u0660', ord('1'): '\u0661',
        ord('2'): '\u0662', ord('3'): '\u0663',
        ord('4'): '\u0664', ord('5'): '\u0665',
        ord('6'): '\u0666', ord('7'): '\u0667',
        ord('8'): '\u0668', ord('9'): '\u0669'})
    except Exception:
        return str(n)


def _rtl(w):
    try:
        w.SetLayoutDirection(wx.Layout_RightToLeft)
    except Exception as e:
        logs.catch(e, 'dialogs.rtl')


def _font(w, pt=FONT_PT, bold=False):
    try:
        f = w.GetFont()
        f.SetPointSize(pt)
        if bold:
            f.SetWeight(wx.FONTWEIGHT_BOLD)
        w.SetFont(f)
    except Exception as e:
        logs.catch(e, 'dialogs.font')


def back_to_main(dlg):
    """بعد أي إجراء (نسخ/إرسال/إغلاق): الرئيسية ترجع ظاهرة والتركيز عليها."""
    try:
        parent = None
        try:
            parent = dlg.GetParent()
        except Exception as e:
            logs.catch(e, 'dialogs.back.parent')
        fn = getattr(parent, 'after_dialog', None)
        if fn is not None:
            try:
                wx.CallAfter(fn)
            except Exception as e:
                logs.catch(e, 'dialogs.back.callafter')
    except Exception as e:
        logs.catch(e, 'dialogs.back')


def _say_span(win, ms):
    """إعلان موضع بالكلمات لا بصيغة ساعة: «دقيقة و٢٣ ثانية» بدل «1:23».

    صيغة `mm:ss` يقرأها قارئ الشاشة وقتًا في اليوم («الثاني عشر مساءً»).
    """
    try:
        from .ui import span_words
        text = span_words(float(ms or 0) / 1000.0)
    except Exception as e:
        logs.catch(e, 'dialogs.say_span')
        text = ''
    if text:
        try:
            a11y.say(text, win=win)
        except Exception as e:
            logs.catch(e, 'dialogs.say_span.say')
    return text



def _pct_words(pct):
    """سطر النسبة: «النسبة ٤٠ بالمئة»."""
    try:
        return t('النسبة ') + _ar_num(int(pct)) + t(' بالمئة')
    except Exception as e:
        logs.catch(e, 'dialogs.pct_words')
        return t('النسبة ')


def _clock_words(secs):
    """مدة بالكلام: «دقيقة و٥ ثوانٍ»."""
    try:
        from .ui import span_words
        return span_words(max(0, int(round(float(secs)))))
    except Exception as e:
        logs.catch(e, 'dialogs.clock_words')
        return ''


class _FocusText(wx.StaticText):
    """سطر نص ثابت يقبل التركيز بالتاب، فيصل إليه قارئ الشاشة وينطق ما فيه."""

    FORCE_FOCUS = True

    def __init__(self, *a, **k):
        k.pop('style', None)
        wx.StaticText.__init__(self, *a, **k)

    def AcceptsFocus(self):
        return True

    def AcceptsFocusFromKeyboard(self):
        return True


class _Label(wx.StaticText):
    """نص للقراءة فقط بشكل نص عادي، بدون أي إطار حقل كتابة.

    بيقبل SetValue/GetValue زي مربع النص، عشان الكود الذي بيكتب فيه ما يتغيرش،
    لكنه مش حقل إدخال ولا بياخد مؤشر كتابة.
    """

    def __init__(self, *a, **k):
        k.pop('style', None)
        k.pop('value', None)
        wx.StaticText.__init__(self, *a, **k)

    def SetValue(self, text):
        try:
            self.SetLabel(str(text))
        except Exception as e:
            logs.catch(e, 'dialogs.label.set')

    def GetValue(self):
        try:
            return self.GetLabel()
        except Exception:
            return ''

    def SetInsertionPoint(self, *a, **k):
        return None

    def SetInsertionPointEnd(self):
        return None


class TextView(wx.Dialog):
    """نافذة نص للقراءة فقط: الأسهم بتتحرك، والنص بيتحدد ويتنسخ."""

    def __init__(self, parent, title, body, close_label='إغلاق', name=None,
    size=(900, 640), button_name=None, copy_label=None, log_dir=None,
    send_label=None, on_send=None):
        wx.Dialog.__init__(self, parent, title=title, size=size)
        self.SetName(name or title)
        _rtl(self)
        # أي نص طويل بيتعرض: لا يوجد سطور فاضية مكررة ولا في الأول ولا في الآخر
        body = texts.clean(body)
        self.text = wx.TextCtrl(self, pos=(14, 14), size=(size[0] - 44, size[1] - 110),
        value=texts.clean(body), style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        self.text.SetName(name or title)
        self.text.SetHelpText(t('النص للقراءة فقط. بيتنقل بالأسهم، وبيتحدد ويتنسخ بـCtrl+A و Ctrl+C.'))
        _font(self.text)
        self.btn = wx.Button(self, label=close_label, pos=(14, size[1] - 84), size=(240, 40))
        self.btn.SetName(button_name or close_label)
        self.btn.Bind(wx.EVT_BUTTON, self.on_close_btn)
        _copy = copy_label or t('نسخ النص إلى الحافظة')
        self.btn_copy = wx.Button(self, label=_copy,
        pos=(266, size[1] - 84), size=(280, 40))
        self.btn_copy.SetName(_copy)
        self.btn_copy.Bind(wx.EVT_BUTTON, self.on_copy_text)
        self.lbl_note = wx.StaticText(self, pos=(14, size[1] - 40), size=(size[0] - 60, 24),
        label='')
        self.set_name(self.lbl_note, t('حالة النسخ'))
        self.btn_send = None
        if send_label:
        # ٢.٣.٢٠١: إرسال إلى المطور في نفس نافذة الخطأ، لكل الأدوات
            self.btn_send = wx.Button(self, label=send_label,
            pos=(266, size[1] - 40), size=(280, 40))
            self.btn_send.SetName(send_label)
            self.btn_send.Bind(wx.EVT_BUTTON, lambda e: self.on_send_report(on_send))
        self.btn_log = None
        if log_dir:
        # زرار صريح لفتح مجلد السجل من نفس نافذة الخطأ
            self.btn_log = wx.Button(self, label=t('فتح مجلد السجل'),
            pos=(556, size[1] - 84), size=(240, 40))
            self.btn_log.SetName(t('فتح مجلد السجل'))
            self.btn_log.Bind(wx.EVT_BUTTON,
            lambda e, d=log_dir: self.on_open_log(d))
        bind_slots(self, [
        ('dlgclose', self.btn, self.on_close_btn),
        ('copytext', self.btn_copy, lambda: self.on_copy_text(None)),
        ('openlog', self.btn_log, (lambda: self.on_open_log(log_dir)) if log_dir else None),
        ])
        self.Bind(wx.EVT_CHAR_HOOK, self._keys)
        self.text.SetFocus()
        self.text.SetInsertionPoint(0)

    def on_close_btn(self, evt=None):
        """إغلاق النافذة: الرجوع للرئيسية يُطلب قبل التدمير، لا بعده.

        الترتيب القديم كان يُغلق النافذة ثم يقرأ أبها، فكان يلمس نافذة مدمَّرة
        وهذا سبب سقوط البرنامج أحيانًا عند «إغلاق».
        """
        try:
            back_to_main(self)
        except Exception as e:
            logs.catch(e, 'dialogs.textview.close_back')
        try:
            self.Close()
        except Exception as e:
            logs.catch(e, 'dialogs.textview.close')

    def set_name(self, w, text):
        """تسمية عنصر للقارئ، من غير ما نوقف النافذة لو العنصر ليس بيقبل اسم."""
        try:
            w.SetName(str(text))
            return True
        except Exception as e:
            logs.catch(e, 'dialogs.textview.set_name')
            return False

    def on_open_log(self, folder):
        """فتح مجلد السجل من نافذة الخطأ، والتأكيد مكتوب في مربع النص."""
        try:
            from . import logs as _lg, win as _win
            _lg.info('فتح مجلد السجل من نافذة الخطأ: ' + str(folder))
            ok, why = _win.open_path(folder)
            if not ok:
                wx.MessageBox(t('تعذّر فتح مجلد السجل: ') + str(why), t('فتح مجلد السجل'),
                wx.OK | wx.ICON_ERROR, self)
        except Exception as e:
            logs.catch(e, 'dialogs.open_log')

    def on_send_report(self, fn):
        """«إرسال إلى المطور»: ينفّذ ما تمرّره الشاشة الأم (نسخ أو إرسال) ويقول النتيجة."""
        msg = ''
        try:
            if fn is not None:
                res = fn()
                msg = str(res or '')
        except Exception as e:
            logs.catch(e, 'dialogs.send_report')
            msg = t('تعذّر إرسال التقرير.')
        try:
            self.lbl_note.SetLabel(msg)
            self.set_name(self.lbl_note, msg)
        except Exception as e:
            logs.catch(e, 'dialogs.send_report.note')
        if msg:
            try:
                a11y.say(msg, win=self)
            except Exception as e:
                logs.catch(e, 'dialogs.send_report.say')

    def on_copy_text(self, evt=None):
        """نسخ كل النص إلى الحافظة. النافذة تفضل مفتوحة، والتأكيد ليبل على الشاشة."""
        try:
            body = self.text.GetValue()
            if not body.strip():
                self.lbl_note.SetLabel(t('لا يوجد نص لنسخه.'))
                return
            ok = False
            if wx.TheClipboard.Open():
                try:
                    wx.TheClipboard.SetData(wx.TextDataObject(body))
                    ok = True
                finally:
                    wx.TheClipboard.Close()
            if ok:
            # العميل عايز الشاشة تقفل وترجّعه للشاشة الرئيسية بعد أي إجراء
                self.lbl_note.SetLabel(t('تم نسخ النص إلى الحافظة.'))
                self.Close()
                back_to_main(self)
            else:
                self.lbl_note.SetLabel(t('تعذّر فتح الحافظة.'))
        except Exception as e:
            logs.catch(e, 'dialogs.copy_text')

    def _keys(self, evt):
        code = evt.GetKeyCode()
        if code == wx.WXK_ESCAPE:
            self.on_close_btn()
            return
        if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
            if press_focused(self):
                return
        evt.Skip()


def eat_space_on_button(evt):
    """المسافة ما تفعّلش الأزرار في أي شاشة: الإنتر هو الذي يفعّل.

    قرار أبو بدر: المسافة تعمل شيئًا واحدًا فقط، التشغيل والإيقاف في شاشة
    المعاينة. بيرجع True لو المفتاح مسافة والتركيز على زر (اتستهلك).
    """
    try:
        if evt.GetKeyCode() != getattr(wx, 'WXK_SPACE', 32):
            return False
        w = wx.Window.FindFocus()
        if isinstance(w, wx.Button):
            return True
    except Exception as e:
        logs.catch(e, 'dialogs.space_guard')
    return False


def bind_esc_back(dlg, handler=None):
    """Esc في أي نافذة = رجوع، والمسافة ما تضغطش أي زر (قرار أبو بدر ٢.٣.١٩٦)."""
    def on_key(evt):
        try:
            if evt.GetKeyCode() == wx.WXK_ESCAPE:
                if handler is not None:
                    handler()
                else:
                    dlg.Close()
                return
            if eat_space_on_button(evt):
                return
        except Exception as e:
            logs.catch(e, 'dialogs.esc')
        evt.Skip()
    try:
        dlg.Bind(wx.EVT_CHAR_HOOK, on_key)
    except Exception as e:
        logs.catch(e, 'dialogs.esc.bind')


        # ---------------- اختصارات داخل النوافذ ----------------
        # كل زرار في أي نافذة له اختصار: المفتاح بيظهر على الزرار نفسه، وشغال
        # والنافذة مفتوحة بس (جدول اختصارات خاص بالنافذة)، ومسجّل في محرر الاختصارات
        # باسم شاشته. مفاتيح الشاشة الرئيسية مش بتشتغل جوه النوافذ.
_MODS = {'ctrl': None, 'alt': None, 'shift': None}
_NAMED_KEYS = {
'left': 'WXK_LEFT', 'right': 'WXK_RIGHT', 'up': 'WXK_UP', 'down': 'WXK_DOWN',
'home': 'WXK_HOME', 'end': 'WXK_END', 'space': 'WXK_SPACE',
'tab': 'WXK_TAB', 'enter': 'WXK_RETURN', 'esc': 'WXK_ESCAPE',
'delete': 'WXK_DELETE', 'backspace': 'WXK_BACK',
# ٢.٣.٢٠٦: الأسماء العربية اللي بيكتبها المستخدم في محرر الاختصارات
'مسافة': 'WXK_SPACE', 'مسافه': 'WXK_SPACE', 'إنتر': 'WXK_RETURN',
'ادخال': 'WXK_RETURN', 'إدخال': 'WXK_RETURN', 'خروج': 'WXK_ESCAPE',
}


def slot_key(slot):
    """نص الاختصار المسجّل للعنصر، أو '' إذا لم يكن مسجّلًا."""
    try:
        from . import keys
        return str((keys.load() or {}).get(slot) or '')
    except Exception as e:
        logs.catch(e, 'dialogs.slot_key')
        return ''


def key_label(slot, label):
    """اسم الزر مع اختصاره: «حفظ (Ctrl+S)»."""
    spec = slot_key(slot)
    if not spec:
        return label
    return '%s (%s)' % (label, spec)


def parse_spec(spec):
    """'Ctrl+Alt+Left' -> (flags, code) أو None."""
    try:
        parts = [x.strip() for x in str(spec).split('+') if x.strip()]
        if not parts:
            return None
        flags = 0
        for m in parts[:-1]:
            low = m.lower()
            if low == 'ctrl':
                flags |= wx.ACCEL_CTRL
            elif low == 'alt':
                flags |= wx.ACCEL_ALT
            elif low == 'shift':
                flags |= wx.ACCEL_SHIFT
            else:
                return None
        stem = parts[-1].lower()
        if stem in _NAMED_KEYS:
            code = getattr(wx, _NAMED_KEYS[stem], None)
        elif len(stem) == 1 and (stem.isdigit() or ('a' <= stem <= 'z')):
            code = ord(stem.upper()) if stem.isalpha() else ord(stem)
        elif stem.startswith('f') and stem[1:].isdigit():
            code = getattr(wx, 'WXK_F' + stem[1:], None)
        else:
            return None
        return (flags, code) if code else None
    except Exception as e:
        logs.catch(e, 'dialogs.parse_spec')
        return None


def bind_slots(dlg, pairs):
    """يربط أزرار النافذة باختصاراتها: يكتب المفتاح على الزر ويشغّله.

    pairs: [(slot, widget, callable)] — والاختصار يعمل والنافذة مفتوحة فقط.
    """
    entries = []
    handlers = {}
    for item in pairs:
        slot, w, fn = item[0], item[1], item[2]
        if w is None or not slot:
            continue
        spec = slot_key(slot)
        if not spec:
            continue
        try:
            w.SetLabel(key_label(slot, w.GetLabel()))
            w.SetName(w.GetLabel())
        except Exception as e:
            logs.catch(e, 'dialogs.bind_slots.label')
        if spec.strip().lower() == 'esc':
        # مفتاح Esc يعالجه النافذة أصلًا كرجوع، فلا نسجّله مرتين
            continue
        parsed = parse_spec(spec)
        if not parsed:
            logs.info('اختصار غير مفهوم في نافذة: %s = %s' % (slot, spec))
            continue
        flags, code = parsed
        # ٢.٣.٢٠٢: مفاتيح التنقل (Enter والمسافة) لا تُسجَّل كاختصار على النافذة.
        # جدول اختصارات للإنتر كان بينفّذ الموافقة حتى لو التركيز على إلغاء،
        # فكان الإلغاء يبدأ العملية (طلب أبو بدر: كل زر يعمل بدالته).
        if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13),
        getattr(wx, 'WXK_SPACE', 32), getattr(wx, 'WXK_TAB', 9)):
            logs.info('اختصار تنقل لا يُسجَّل على النافذة: %s = %s' % (slot, spec))
            continue
        rid = wx.NewIdRef()
        handlers[rid.GetId()] = fn
        entries.append(wx.AcceleratorEntry(flags, code, rid.GetId()))
    if not entries:
        return 0
    try:
        dlg._slots_accel = wx.AcceleratorTable(entries)
        dlg.SetAcceleratorTable(dlg._slots_accel)
    except Exception as e:
        logs.catch(e, 'dialogs.bind_slots.table')
        return 0
    for wid, fn in handlers.items():
        try:
            dlg.Bind(wx.EVT_MENU, lambda e, f=fn: f(), id=wid)
        except Exception as e:
            logs.catch(e, 'dialogs.bind_slots.menu')
    return len(entries)


    # ---------------- محرر الاختصارات ----------------
_NAMED = {
wx.WXK_ESCAPE: 'Esc', wx.WXK_RETURN: 'Enter', wx.WXK_SPACE: 'مسافة',
wx.WXK_DELETE: 'Delete', wx.WXK_TAB: 'Tab', wx.WXK_BACK: 'Backspace',
wx.WXK_HOME: 'Home', wx.WXK_END: 'End', wx.WXK_PAGEUP: 'PageUp',
wx.WXK_PAGEDOWN: 'PageDown', wx.WXK_LEFT: 'Left', wx.WXK_RIGHT: 'Right',
wx.WXK_UP: 'Up', wx.WXK_DOWN: 'Down', wx.WXK_INSERT: 'Insert',
}
for _i in range(1, 13):
    _NAMED[getattr(wx, 'WXK_F%d' % _i, -1000 - _i)] = 'F%d' % _i


class ShortcutsDialog(wx.Dialog):
    """محرر الاختصارات: كل وظيفة في سطر، واختصارها جنبها، وبيتحفظ مثل ما المستخدم يكتب."""

    def __init__(self, parent, current=None):
        wx.Dialog.__init__(self, parent, title=t('اختصارات البرنامج'), size=(760, 540))
        self.SetName(t('اختصارات البرنامج'))
        _rtl(self)
        self.map = dict(current or keys.load())
        self.changed = False

        help_lbl = wx.StaticText(self, pos=(14, 12), size=(712, 46),
        label=t('اختر الوظيفة من القائمة، واكتب اختصارها في المربع الذي تحتها، ثم حفظ التغييرات.'))
        help_lbl.SetName(t('اختر الوظيفة من القائمة، واكتب اختصارها في المربع الذي تحتها، ثم حفظ التغييرات.'))
        self.lb = wx.ListBox(self, pos=(14, 62), size=(712, 290))
        self.lb.SetName(t('قائمة الاختصارات'))
        self.lb.SetHelpText(t('أسهم لفوق وتحت للتنقل. اختيار الوظيفة بيعرض اختصارها تحت.'))
        self.lbl_sel = wx.StaticText(self, pos=(14, 360), size=(712, 24), label=t('الاختصار المحدد'))
        self.lbl_sel.SetName(t('الاختصار المحدد'))
        self.tb = wx.TextCtrl(self, pos=(14, 386), size=(712, 30))
        self.tb.SetName(t('الاختصار المحدد'))
        self.tb.SetHelpText(t('اضغط الاختصار الذي انت عايزه هنا. بيتسجل مثل ما هو.'))
        self.btn_save = wx.Button(self, label=t('حفظ التغييرات'), pos=(182, 440), size=(148, 36))
        self.btn_save.SetName(t('حفظ التغييرات'))
        self.btn_reset = wx.Button(self, label=t('استعادة الاختصارات الافتراضية'), pos=(342, 440), size=(364, 36))
        self.btn_reset.SetName(t('استعادة الاختصارات الافتراضية'))
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(14, 440), size=(156, 36))
        self.btn_close.SetName(t('إغلاق'))

        self._fill()
        self.lb.Bind(wx.EVT_LISTBOX, self.on_pick)
        self.tb.Bind(wx.EVT_KEY_DOWN, self.on_key)
        self.btn_save.Bind(wx.EVT_BUTTON, self.on_save)
        self.btn_reset.Bind(wx.EVT_BUTTON, self.on_reset)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [
        ('shsave', self.btn_save, lambda: self.on_save(None)),
        ('shreset', self.btn_reset, lambda: self.on_reset(None)),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        self.Bind(wx.EVT_CLOSE, self.on_close)
        bind_esc_back(self)
        if self.lb.GetCount():
            self.lb.SetSelection(0)
            self.on_pick(None)
        self.lb.SetFocus()

    def _slots(self):
        return [row['slot'] for row in keys.DEFAULTS]

    def _fill(self):
        self.lb.Clear()
        for slot in self._slots():
            self.lb.Append('%s: %s' % (keys.label(slot), self.map.get(slot, '')))

    def _selected_slot(self):
        i = self.lb.GetSelection()
        if i < 0:
            return None
        return self._slots()[i]

    def on_pick(self, evt):
        slot = self._selected_slot()
        if slot:
            self.tb.SetValue(self.map.get(slot, ''))
            self.lbl_sel.SetLabel('%s: %s' % (keys.label(slot), self.map.get(slot, '')))

    def on_key(self, evt):
        """Esc يقفل النافذة، وباقي المفاتيح تمر للقارئ."""
        try:
            if evt.GetKeyCode() == wx.WXK_ESCAPE:
                self.Close()
                return
        except Exception as e:
            logs.catch(e, 'dlg.key')
        evt.Skip()

    def on_close(self, evt):
    # التحذير بيظهر بس لو المستخدم عدّل فعلًا، زي ما طلب
        if self.changed:
            d = wx.MessageDialog(self, t('فيه تغييرات ليس محفوظة. تقفل من غير ما تحفظ؟'),
            t('اختصارات البرنامج'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            if d.ShowModal() != wx.ID_YES:
                d.Destroy()
                return
            d.Destroy()
            # ٢.٣.١٨٣: إنهاء الحلقة، والدمار على الذي فتح النافذة
        try:
            self.EndModal(0)
        except Exception as e:
            logs.catch(e, 'shortcuts.end_modal')
            self.Destroy()


            # ---------------- إرسال اقتراح ----------------
class SuggestDialog(wx.Dialog):
    def __init__(self, parent):
        wx.Dialog.__init__(self, parent, title=t('إرسال اقتراح'), size=(780, 330))
        self.SetName(t('إرسال اقتراح'))
        _rtl(self)
        self.box = wx.TextCtrl(self, pos=(16, 12), size=(748, 236), style=wx.TE_MULTILINE)
        self.box.SetName(t('الاقتراح'))
        self.box.SetHelpText(t('اكتب الاقتراح هنا. من حرفين لألفين حرف.'))
        self.btn_send = wx.Button(self, label=t('إرسال الاقتراح'), pos=(16, 262), size=(240, 40))
        self.btn_send.SetName(t('إرسال الاقتراح'))
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(272, 262), size=(240, 40))
        self.btn_close.SetName(t('إغلاق'))
        self.btn_send.Bind(wx.EVT_BUTTON, self.on_send)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [
        ('suggest', self.btn_send, lambda: self.on_send(None)),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        bind_esc_back(self)
        self._pending = '' # مسار نسخة الاقتراح المحفوظة عند فشل الإرسال
        self.box.SetFocus()

    def on_send(self, evt):
        text = self.box.GetValue().strip()
        self.btn_send.Enable(False)
        self.btn_send.SetLabel(t('ببعت الاقتراح الآن.'))
        self.btn_send.SetName(t('ببعت الاقتراح الآن.'))

        def work():
            ok, why, where = bridge.suggest(text)
            wx.CallAfter(self._done, ok, why, where)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, ok, why='', where=''):
        self.btn_send.Enable(True)
        if ok:
            if self._pending:
                bridge.drop_pending(self._pending)
                self._pending = ''
                # قرار المستخدم: بعد النجاح تُغلق النافذة وتعود الشاشة الرئيسية،
                # بلا أي رسالة وبلا أي نافذة أخرى.
            logs.info('إرسال الاقتراح: تم، وتُغلق النافذة')
            self.Close()
            return
            # فشل: النص يبقى كما هو، والنسخة المحفوظة تُمسح عند نجاح المحاولة التالية
        if where:
            self._pending = where
        self.btn_send.SetLabel(t('إعادة المحاولة'))
        self.btn_send.SetName(t('إعادة المحاولة'))
        wx.MessageBox(why, t('إرسال اقتراح'), wx.OK | wx.ICON_ERROR)
        self.box.SetFocus()


class NoticesDialog(wx.Dialog):
    """شاشة الإشعارات: قائمة الرسائل غير المقروءة، وفتح رسالة يعلّمها مقروءة فتختفي."""

    def __init__(self, parent, rows, on_read=None):
        wx.Dialog.__init__(self, parent, title=t('الإشعارات'), size=(760, 520))
        self.SetName(t('الإشعارات'))
        _rtl(self)
        self.rows = [str(x) for x in (rows or [])]
        self.on_read = on_read
        self.lb = wx.ListBox(self, pos=(14, 12), size=(712, 380))
        self.lb.SetName(t('قائمة الإشعارات'))
        self.lb.SetHelpText(t('أسهم للتنقل، والإنتر يفتح الإشعار المحدد.'))
        self.btn_open = wx.Button(self, label=t('عرض الإشعار'), pos=(14, 420), size=(200, 40))
        self.btn_open.SetName(t('عرض الإشعار'))
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(230, 420), size=(160, 40))
        self.btn_close.SetName(t('إغلاق'))
        self.lbl = wx.StaticText(self, pos=(410, 428), size=(316, 26), label='')
        self.set_name(self.lbl, t('حالة الإشعارات'))
        self.lb.Bind(wx.EVT_KEY_DOWN, self.on_key)
        self.btn_open.Bind(wx.EVT_BUTTON, self.on_open)
        self.btn_close.Bind(wx.EVT_BUTTON, self.on_close_btn)
        bind_slots(self, [
        ('noticeopen', self.btn_open, lambda: self.on_open(None)),
        ('dlgclose', self.btn_close, self.on_close_btn),
        ])
        bind_esc_back(self)
        self._fill()
        if self.lb.GetCount():
            self.lb.SetSelection(0)
        self.lb.SetFocus()

    def set_name(self, w, text):
        try:
            w.SetName(str(text))
            return True
        except Exception as e:
            logs.catch(e, 'dialogs.notices.set_name')
            return False

    def _fill(self):
        try:
            self.lb.Clear()
            for one in self.rows:
                first = ' '.join(one.split())
                self.lb.Append(first[:70] + ('…' if len(first) > 70 else ''))
            self.lbl.SetLabel(t('عدد الإشعارات: ') + str(len(self.rows)))
        except Exception as e:
            logs.catch(e, 'dialogs.notices.fill')

    def on_key(self, evt):
        try:
            code = evt.GetKeyCode()
            if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
                self.on_open(None)
                return
        except Exception as e:
            logs.catch(e, 'dialogs.notices.key')
        evt.Skip()

    def on_open(self, evt=None):
        """يفتح الإشعار المحدد، ويعلّمه مقروءًا فيختفي من القائمة."""
        try:
            i = self.lb.GetSelection()
            if i < 0 or i >= len(self.rows):
                self.lbl.SetLabel(t('اختر إشعارًا أولًا.'))
                return
            body = self.rows.pop(i)
            try:
                if self.on_read is not None:
                    self.on_read(body)
            except Exception as e:
                logs.catch(e, 'dialogs.notices.on_read')
            TextView(self, t('الإشعارات'), body, t('إغلاق'), name=t('الإشعارات'),
            size=(760, 460)).ShowModal()
            self._fill()
            if not self.rows:
                self.Close()
                return
            self.lb.SetSelection(min(i, len(self.rows) - 1))
            self.lb.SetFocus()
        except Exception as e:
            logs.catch(e, 'dialogs.notices.open')

    def on_close_btn(self, evt=None):
        try:
            back_to_main(self)
        except Exception as e:
            logs.catch(e, 'dialogs.notices.close_back')
        try:
            self.Close()
        except Exception as e:
            logs.catch(e, 'dialogs.notices.close')


def save_dir_now(dlg, parent=None):
    """مجلد الحفظ وقت الحفظ من الإعدادات، وإلا اختيار مجلد، وإلا لا يوجد حفظ.

    ممنوع أي كتابة في مجلد المستخدم أو في جذر القرص كبديل صامت.
    """
    want = str(settings.get('saveDir') or '').strip()
    if want:
        try:
            os.makedirs(want, exist_ok=True)
        except Exception as e:
            logs.catch(e, 'dlg.save_dir.makedirs')
        if os.path.isdir(want):
            return want
        logs.info('مجلد الحفظ غير متاح وقت الحفظ: %s' % want)
        msg = t('مجلد الحفظ غير متاح: ') + want + ' — ' + t('وصّله أو اختر مجلدًا آخر')
    else:
        msg = t('لا يوجد مجلد حفظ محدد.') + ' ' + t('اختر مجلدًا أولًا.')
    try:
        if parent is not None and hasattr(parent, 'announce'):
            parent.announce(msg, focus=True)
        else:
            wx.MessageBox(msg, t('مجلد الحفظ'), wx.OK | wx.ICON_WARNING, dlg)
    except Exception as e:
        logs.catch(e, 'dlg.save_dir.say')
    try:
        d = wx.DirDialog(dlg, t('اختر مجلد الحفظ'), defaultPath=want or '',
        style=wx.DD_DEFAULT_STYLE)
        if d.ShowModal() != wx.ID_OK:
            d.Destroy()
            logs.info('اختيار مجلد الحفظ: أُلغي — لا يوجد حفظ')
            return ''
        picked = d.GetPath()
        d.Destroy()
    except Exception as e:
        logs.catch(e, 'dlg.save_dir.dialog')
        return ''
    if not picked:
        return ''
        # 2.3.133: المجلد المختار يُستخدم للحفظ ده فقط؛ ما يتثبّتش في الإعدادات
        # من نفسنا. التثبيت عند حفظ الإعدادات بس.
    try:
        settings.set('saveDir', picked)
        logs.info('مجلد الحفظ: اختيار للحفظ الآن وحُفظ في الإعدادات | المسار=%s' % picked)
    except Exception as e:
        logs.catch(e, 'dlg.save_dir.persist')
    if parent is not None and hasattr(parent, 'show_save_dir'):
        try:
            parent.show_save_dir(picked)
        except Exception as e:
            logs.catch(e, 'dlg.save_dir.show')
    logs.info('مجلد الحفظ: اختاره المستخدم الآن | المسار=%s' % picked)
    return picked


class TextSaveDialog(wx.Dialog):
    """نص النتيجة: «نسخ إلى الحافظة» الأول، وبعده «حفظ كملف نصي»، وبعدها النافذة تقفل."""

    def __init__(self, parent, title, body, default_dir, base_name, note='', extra=(),
                 files=None):
        wx.Dialog.__init__(self, parent, title=title, size=(900, 640))
        self.SetName(title)
        _rtl(self)
        self.parent = parent
        self.body = body or ''
        self.default_dir = default_dir or ''
        self.base_name = base_name or 'نص'
        self.saved = ''
        # ملفات إضافية تتحفظ مع النص بنفس الاسم (زي CSV تقرير التلاوة)
        self.extra = list(extra or ())
        # نواتج متعددة (تحويل الكتب: ملف لكل صفحة) تتحفظ بأسمائها هي
        self.files = list(files or ())
        self.text = wx.TextCtrl(self, pos=(14, 14), size=(866, 500), value=texts.clean(self.body),
        style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        self.text.SetName(title)
        self.text.SetHelpText(t('النص للقراءة فقط. بيتنقل بالأسهم، وبيتحدد ويتنسخ بـCtrl+A و Ctrl+C.'))
        _font(self.text)
        self.btn_copy = wx.Button(self, label=t('نسخ إلى الحافظة'), pos=(14, 530), size=(260, 44))
        self.btn_copy.SetName(t('نسخ إلى الحافظة'))
        self.btn_save = wx.Button(self, label=t('حفظ كملف نص'), pos=(290, 530), size=(260, 44))
        self.btn_save.SetName(t('حفظ كملف نص'))
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(566, 530), size=(260, 44))
        self.btn_close.SetName(t('إغلاق'))
        self.lbl_note = wx.StaticText(self, pos=(14, 584), size=(866, 26), label=note or '')
        self.set_name(self.lbl_note, note or t('حالة الحفظ'))
        self.btn_copy.Bind(wx.EVT_BUTTON, self.on_copy)
        self.btn_save.Bind(wx.EVT_BUTTON, self.on_save)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [
        ('copytext', self.btn_copy, lambda: self.on_copy(None)),
        ('savetext', self.btn_save, lambda: self.on_save(None)),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        self.Bind(wx.EVT_CHAR_HOOK, self._keys)
        self.btn_copy.SetFocus()

    def _save_files(self, folder):
        """حفظ نواتج متعددة بأسمائها: ملف لكل صفحة كما خرجت من التحويل."""
        import shutil
        done = 0
        for src in self.files:
            try:
                name = os.path.basename(src)
                dest = os.path.join(folder, name)
                if os.path.exists(dest) and os.path.realpath(dest) != os.path.realpath(src):
                    d = wx.MessageDialog(self, t('الملف موجود بالفعل: ') + name + '\n'
                                         + t('أستبدله؟'), t('الملف موجود'),
                                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                    ans = d.ShowModal()
                    d.Destroy()
                    if ans != wx.ID_YES:
                        continue
                logs.info('كتابة ملف: المسار=%s | المستدعي=TextSaveDialog.files' % dest)
                shutil.copyfile(src, dest)
                done += 1
            except Exception as e:
                logs.catch(e, 'textsave.save_files')
        self.saved = folder if done else ''
        msg = (t('تم حفظ ') + texts.ar_num(done) + t(' ملفًا في مجلد ') + folder)
        logs.info('حفظ نهائي: المجلد=%s | عدد الملفات=%d' % (folder, done))
        win.beep(1)
        wx.MessageBox(msg, t('تم الحفظ'), wx.OK | wx.ICON_INFORMATION)
        self.lbl_note.SetLabel(msg)

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'textsave.set_name')

    def _keys(self, evt):
        code = evt.GetKeyCode()
        try:
            if code == wx.WXK_ESCAPE:
                self.Close()
                return
        except Exception as e:
            logs.catch(e, 'textsave.keys')
        evt.Skip()

    def on_copy(self, evt=None):
        if not self.body.strip():
            self.lbl_note.SetLabel(t('لا يوجد نص يتنسخ.'))
            return
        try:
            ok = False
            if wx.TheClipboard.Open():
                try:
                    wx.TheClipboard.SetData(wx.TextDataObject(self.body))
                    ok = True
                finally:
                    wx.TheClipboard.Close()
            if ok:
                self.lbl_note.SetLabel(t('تم نسخ النص إلى الحافظة.'))
                self.Close()
                back_to_main(self)
            else:
                self.lbl_note.SetLabel(t('تعذّر فتح الحافظة.'))
        except Exception as e:
            logs.catch(e, 'textsave.copy')
            self.lbl_note.SetLabel(t('تعذّر النسخ: ') + str(e))

    def on_save(self, evt=None):
        """حفظ في المجلد التلقائي باسم المقطع، وبعدها النافذة تقفل."""
        try:
        # المجلد: من الإعدادات وقت الحفظ، وبعدها مجلد العمل، وبعدها اختيار
        # مجلد. ممنوع الكتابة في مجلد المستخدم كبديل صامت.
            folder = str(settings.get('saveDir') or '').strip()
            if folder:
                try:
                    os.makedirs(folder, exist_ok=True)
                except Exception as e:
                    logs.catch(e, 'textsave.makedirs')
            if not (folder and os.path.isdir(folder)):
                folder = save_dir_now(self, getattr(self, 'parent', None))
            if not folder:
                self.lbl_note.SetLabel(t('لم يتم الحفظ: لا يوجد مجلد حفظ متاح.'))
                return
            if self.files:
                return self._save_files(folder)
            fname = names.legacy_name(self.base_name, t('نص'), '.txt')
            dest = os.path.join(folder, fname)
            if os.path.exists(dest):
                d = wx.MessageDialog(self, t('الملف موجود بالفعل: ') + fname + '\n'
                + t('أستبدله؟'), t('الملف موجود'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                ans = d.ShowModal()
                d.Destroy()
                if ans != wx.ID_YES:
                    self.lbl_note.SetLabel(t('لم يُحفظ: الملف موجود بالفعل.'))
                    return
            logs.info('كتابة ملف: المسار=%s | المستدعي=TextSaveDialog.on_save | السبب=حفظ نص التفريغ'
            % dest)
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(self.body)
            self.saved = dest
            # الملفات الإضافية (زي CSV) تتحفظ جنب النص بنفس الاسم
            for _src, _kind in self.extra:
                try:
                    _ext = os.path.splitext(_src)[1]
                    _edst = os.path.join(folder, names.legacy_name(self.base_name, t(_kind), _ext))
                    if os.path.exists(_edst) and os.path.realpath(_edst) != os.path.realpath(_src):
                        d = wx.MessageDialog(self, t('الملف موجود بالفعل: ')
                        + os.path.basename(_edst) + '\n'
                        + t('أستبدله؟'), t('الملف موجود'),
                        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                        _ans = d.ShowModal()
                        d.Destroy()
                        if _ans != wx.ID_YES:
                            continue
                    logs.info('كتابة ملف: المسار=%s | المستدعي=TextSaveDialog.extra | السبب=ملف مع النص'
                    % _edst)
                    import shutil
                    shutil.copyfile(_src, _edst)
                except Exception as e:
                    logs.catch(e, 'textsave.extra')
            logs.info('حفظ نهائي: المجلد=%s | الملف=%s'
            % (folder, os.path.basename(dest)))
            logs.info('حفظ: الزر=نص التفريغ | الملف=%s | الحجم=%d'
            % (os.path.basename(dest), os.path.getsize(dest)))
            win.beep(1)
            wx.MessageBox(t('تم الحفظ في مجلد ') + folder + '\n' + os.path.basename(dest),
            t('تم الحفظ'), wx.OK | wx.ICON_INFORMATION)
            # الشاشة تبقى واقفة بعد الحفظ: الإغلاق بقرار المستخدم بزرار إغلاق
            self.lbl_note.SetLabel(t('تم الحفظ في مجلد ') + folder + ' — ' + os.path.basename(dest))
        except Exception as e:
            logs.catch(e, 'textsave.save')
            self.lbl_note.SetLabel(t('فشل الحفظ: ') + str(e))
            wx.MessageBox(t('فشل الحفظ: ') + str(e), t('حفظ كملف نص'), wx.OK | wx.ICON_ERROR)


            # ---------------- التواصل مع المطور ----------------
def open_telegram(parent, dev):
    handle = (dev.get('telegram') or '').strip().lstrip('@')
    if not handle:
        wx.MessageBox(t('بيانات التواصل ليس متسجلة.'), t('التواصل مع المطور'), wx.OK | wx.ICON_INFORMATION)
        return
    url = handle if handle.startswith('http') else 'https://t.me/' + handle
    ok, why = win.open_url(url)
    if not ok:
        wx.MessageBox(t('تعذّر فتح الرابط: ') + why, t('التواصل مع المطور'), wx.OK | wx.ICON_ERROR)


def open_email(parent, dev):
    EmailDialog(parent, dev).ShowModal()


def open_whatsapp(parent, dev):
    WhatsappDialog(parent, dev).ShowModal()


def open_gmail(parent, dev):
    """يفتح نافذة كتابة رسالة في جيميل على بريد المطوّر."""
    addr = (dev.get('gmail') or dev.get('email') or '').strip()
    if not addr:
        wx.MessageBox(t('بيانات التواصل ليس متسجلة.'), t('التواصل مع المطور'),
        wx.OK | wx.ICON_INFORMATION)
        return
    url = 'https://mail.google.com/'
    try:
        from urllib.parse import quote
        url = 'https://mail.google.com/mail/?view=cm&fs=1&to=' + quote(addr, safe='@')
    except Exception as e:
        logs.catch(e, 'dialogs.gmail.url')
    ok, why = win.open_url(url)
    if not ok:
        wx.MessageBox(t('تعذّر فتح الرابط: ') + why, t('التواصل مع المطور'),
        wx.OK | wx.ICON_ERROR)


def open_facebook(parent, dev):
    """يفتح صفحة المطوّر على فيسبوك في المتصفح."""
    url = (dev.get('facebook') or '').strip()
    if not url:
        wx.MessageBox(t('بيانات التواصل ليس متسجلة.'), t('التواصل مع المطور'),
        wx.OK | wx.ICON_INFORMATION)
        return
    if not url.lower().startswith('http'):
        url = 'https://www.facebook.com/' + url.lstrip('@/')
    ok, why = win.open_url(url)
    if not ok:
        wx.MessageBox(t('تعذّر فتح الرابط: ') + why, t('التواصل مع المطور'),
        wx.OK | wx.ICON_ERROR)


class ContactDialog(wx.Dialog):
    def __init__(self, parent, dev):
        wx.Dialog.__init__(self, parent, title=t('التواصل مع المطور'), size=(600, 290))
        self.SetName(t('التواصل مع المطور'))
        _rtl(self)
        self.btn_tg = wx.Button(self, label=t('تيليجرام'), pos=(14, 16), size=(540, 42))
        self.btn_tg.SetName(t('تيليجرام'))
        self.btn_wa = wx.Button(self, label=t('واتساب'), pos=(14, 68), size=(540, 42))
        self.btn_wa.SetName(t('واتساب'))
        self.btn_gm = wx.Button(self, label=t('جيميل'), pos=(14, 120), size=(540, 42))
        self.btn_gm.SetName(t('جيميل'))
        self.btn_fb = wx.Button(self, label=t('فيسبوك'), pos=(14, 172), size=(540, 42))
        self.btn_fb.SetName(t('فيسبوك'))
        self.btn_back = wx.Button(self, label=t('رجوع'), pos=(14, 224), size=(540, 42))
        self.btn_back.SetName(t('رجوع'))
        self.btn_tg.Bind(wx.EVT_BUTTON, lambda e: self.on_telegram(dev))
        self.btn_wa.Bind(wx.EVT_BUTTON, lambda e: self.on_whatsapp(dev))
        self.btn_gm.Bind(wx.EVT_BUTTON, lambda e: self.on_gmail(dev))
        self.btn_fb.Bind(wx.EVT_BUTTON, lambda e: self.on_facebook(dev))
        self.btn_back.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [
        ('telegram', self.btn_tg, lambda: self.on_telegram(dev)),
        ('whatsapp', self.btn_wa, lambda: self.on_whatsapp(dev)),
        ('gmail', self.btn_gm, lambda: self.on_gmail(dev)),
        ('facebook', self.btn_fb, lambda: self.on_facebook(dev)),
        ('dlgclose', self.btn_back, lambda: self.Close()),
        ])
        bind_esc_back(self)
        self.btn_tg.SetFocus()

    def on_telegram(self, dev):
        open_telegram(self, dev)

    def on_email(self, dev):
        open_email(self, dev)

    def on_whatsapp(self, dev):
        open_whatsapp(self, dev)

    def on_gmail(self, dev):
        open_gmail(self, dev)

    def on_facebook(self, dev):
        open_facebook(self, dev)


class EmailDialog(wx.Dialog):
    def __init__(self, parent, dev):
        wx.Dialog.__init__(self, parent, title=t('إيميل المطور'), size=(620, 200))
        self.SetName(t('إيميل المطور'))
        _rtl(self)
        value = (dev.get('email') or '').strip() or t('بيانات التواصل ليس متسجلة.')
        self.et = _Label(self, pos=(14, 20), size=(560, 30), label=value)
        self.et.SetName(t('إيميل المطور'))
        self.eb = wx.Button(self, label=t('رجوع'), pos=(14, 66), size=(200, 38))
        self.eb.SetName(t('رجوع'))
        self.eb.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [('dlgclose', self.eb, lambda: self.Close())])
        bind_esc_back(self)
        if (dev.get('email') or '').strip():
            self.et.SetFocus()
            self.et.SetInsertionPoint(0)
        else:
            self.eb.SetFocus()


class WhatsappDialog(wx.Dialog):
    def __init__(self, parent, dev):
        wx.Dialog.__init__(self, parent, title=t('واتساب المطور'), size=(660, 220))
        self.SetName(t('واتساب المطور'))
        _rtl(self)
        value = (dev.get('whatsapp') or '').strip() or t('بيانات التواصل ليس متسجلة.')
        self.wl = wx.StaticText(self, pos=(14, 54), size=(600, 26),
        label=t('افتح واتساب، وانتقل إلى البحث، واكتب هذا الاسم.'))
        self.wl.SetName(t('افتح واتساب، وانتقل إلى البحث، واكتب هذا الاسم.'))
        self.wt = _Label(self, pos=(14, 18), size=(600, 30), label=value)
        self.wt.SetName(t('واتساب المطور'))
        self.wb = wx.Button(self, label=t('رجوع'), pos=(14, 92), size=(200, 38))
        self.wb.SetName(t('رجوع'))
        self.wb.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [('dlgclose', self.wb, lambda: self.Close())])
        bind_esc_back(self)
        if (dev.get('whatsapp') or '').strip():
            self.wt.SetFocus()
            self.wt.SetInsertionPoint(0)
        else:
            self.wb.SetFocus()


            # ---------------- التحديث ----------------
def combo_key(evt):
    """جوه الكومبو: يمين/شمال ما بيعملوش شيء."""
    try:
        code = evt.GetKeyCode()
        if code in (getattr(wx, 'WXK_LEFT', 314), getattr(wx, 'WXK_RIGHT', 316)):
            return
    except Exception as e:
        logs.catch(e, 'dialogs.combo_key')
    evt.Skip()


def combo_focus(evt):
    """لما التركيز يوصل كومبو: نقول اسمه والعنصر المختار."""
    try:
        w = evt.GetEventObject()
        name = ''
        sel = ''
        try:
            name = w.GetName() or ''
        except Exception:
            name = ''
        try:
            sel = w.GetStringSelection() or ''
        except Exception:
            sel = ''
        msg = (name + (' — ' + sel if sel else '')).strip()
        if msg:
            logs.info('الكومبو: ' + msg)
    except Exception as e:
        logs.catch(e, 'dialogs.combo_focus')
    evt.Skip()


def wire_combo(w):
    try:
        w.Bind(wx.EVT_KEY_DOWN, combo_key)
        w.Bind(wx.EVT_SET_FOCUS, combo_focus)
    except Exception as e:
        logs.catch(e, 'dialogs.wire_combo')


class UpdateInstallDialog(wx.Dialog):
    """تنزيل التحديث من جوه البرنامج بشريط تقدم حقيقي وزر إلغاء، وبعدين تثبيت صامت."""

    def __init__(self, parent, info, mode='code'):
        wx.Dialog.__init__(self, parent, title=t('تحديث الآن'), size=(660, 300))
        self.SetName(t('تحديث الآن'))
        _rtl(self)
        self.parent = parent
        self.info = info or {}
        self.mode = mode if mode in ('code', 'setup') else 'setup'
        self.state = {'done': 0, 'total': 0, 'error': '', 'path': '', 'running': True}
        self._stop = False
        self._said_pct = -10

        self.lbl = wx.StaticText(self, pos=(14, 14), size=(620, 26),
        label=t('الإصدار الجديد: ') + str(self.info.get('version') or ''))
        self.set_name(self.lbl, t('الإصدار الجديد'))
        self.status = wx.StaticText(self, pos=(14, 52), size=(620, 26),
        label=t('جارٍ تجهيز التنزيل...'))
        self.set_name(self.status, t('حالة التحديث'))
        self.gauge = wx.Gauge(self, range=100, pos=(14, 90), size=(620, 24))
        self.set_name(self.gauge, t('شريط تقدم التنزيل'))
        self.lbl_size = wx.StaticText(self, pos=(14, 126), size=(620, 26), label='')
        self.set_name(self.lbl_size, t('حجم التنزيل'))
        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(14, 200), size=(200, 40))
        self.set_name(self.btn_cancel, t('إلغاء التنزيل'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.on_cancel())
        self.btn_fallback = wx.Button(self, label=t('نزّل المثبت الكامل'),
        pos=(446, 200), size=(200, 40))
        self.set_name(self.btn_fallback, t('نزّل المثبت الكامل'))
        self.btn_fallback.Bind(wx.EVT_BUTTON, self.on_fallback)
        self.btn_fallback.Hide()
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(230, 200), size=(200, 40))
        self.set_name(self.btn_close, t('إغلاق'))
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        self.btn_close.Enable(False)
        bind_slots(self, [
        ('updatefull', self.btn_fallback, lambda: self.on_fallback(None)),
        ('confirmcancel', self.btn_cancel, lambda: self.on_cancel()),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])

        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()
        self.timer.Start(300)
        self.btn_cancel.SetFocus()
        self.say(t('جارٍ تجهيز التنزيل...'))

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'updinstall.set_name')

    def say(self, text):
        """إعلان مسموع: نص على الشاشة، وإشعار تغيير للقارئ، وسطر في شريط حالة الرئيسية."""
        text = str(text or '')
        try:
            self.status.SetLabel(text)
            self.set_name(self.status, text)
        except Exception as e:
            logs.catch(e, 'updinstall.say.label')
        try:
            par = getattr(self, 'parent', None)
            if par is not None and hasattr(par, 'announce'):
                par.announce(text)
        except Exception as e:
            logs.catch(e, 'updinstall.say.parent')

    def _progress(self, done, total):
        self.state['done'] = int(done or 0)
        if total:
            self.state['total'] = int(total)

    def _stop_now(self):
        return bool(self._stop)

    def _work(self):
        try:
            if self.mode == 'code':
                path, err = codeupdate.download_package(self.info, progress=self._progress,
                stop=self._stop_now)
            else:
                path, err = updates.download_setup(self.info, progress=self._progress,
                stop=self._stop_now)
        except Exception as e:
            logs.catch(e, 'updinstall.work')
            path, err = '', 'تعذّر التنزيل: %s' % e
        self.state['path'] = path or ''
        self.state['error'] = err or ''
        self.state['running'] = False

    def _mb(self, n):
        return '%.1f' % (float(n) / (1024.0 * 1024.0))

    def fail_message(self, text):
        """أي فشل في التحديث لازم يطلع رسالة عربية فيها السبب، ليس صفارة بس."""
        msg = updates.explain(text)
        try:
            self.status.SetLabel(msg)
            self.set_name(self.status, msg)
        except Exception as e:
            logs.catch(e, 'updinstall.fail_label')
        try:
            show_error_report(self, t('خطأ'), msg,
            log_dir=os.path.dirname(logs.log_path())).ShowModal()
        except Exception as e:
            logs.catch(e, 'updinstall.fail_box')
        logs.info('فشل التحديث: ' + str(msg))

    def on_timer(self, evt=None):
        st = self.state
        if st['running']:
            total = st['total'] or 0
            done = st['done'] or 0
            if total:
                pct = int(min(100, 100.0 * done / total))
                self.gauge.SetValue(pct)
                line = (t('جارٍ تنزيل التحديث. النسبة: ') + '%d' % pct
                + t(' بالمئة.'))
                try:
                    self.lbl_size.SetLabel(t('تم تنزيل ') + self._mb(done) + ' ' + t('من ') +
                    self._mb(total) + ' ' + t('ميجا'))
                except Exception as e:
                    logs.catch(e, 'updinstall.size_label')
                if pct >= self._said_pct + 10:
                    self._said_pct = pct - (pct % 10)
                    self.say(line)
                else:
                    self.status.SetLabel(line)
            else:
                line = t('جارٍ تنزيل التحديث...')
                if self._said_pct < 0:
                    self._said_pct = 0
                    self.say(line)
                else:
                    self.status.SetLabel(line)
                self.lbl_size.SetLabel(self._mb(done) + ' ' + t('ميجا'))
            return
        self.timer.Stop()
        if st['error']:
            self.gauge.SetValue(0)
            self.lbl_size.SetLabel('')
            self.btn_cancel.SetLabel(t('إغلاق'))
            self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.Close())
            self.btn_cancel.Enable(True)
            self.btn_close.Enable(True)
            win.beep_error()
            self.fail_message(st['error'])
            return
        self.gauge.SetValue(100)
        if self.mode == 'code':
            self.say(t('تم تنزيل التحديث، وجارٍ التثبيت.'))
            self.btn_cancel.Enable(False)
            self.btn_close.Enable(False)
            wx.CallAfter(self._apply_code, st['path'])
            return
        self.say(t('تم تنزيل المثبت، وجارٍ التثبيت.'))
        self.btn_cancel.Enable(False)
        self.btn_close.Enable(False)
        wx.CallAfter(self._install, st['path'])

    def _apply_code(self, path):
        """تركيب حزمة الكود في مكان التثبيت، وبعدها إعادة تشغيل البرنامج."""
        # ممنوع التركيب جوه نفس العملية: الملفات ماسكة، فبيفشل بعد ست محاولات.
        # نعلّم التحديث معلّقًا، والعملية المساعدة تركّبه بعد خروج البرنامج.
        try:
            target = str((self.info.get('code') or {}).get('version')
            or self.info.get('version') or '')
            ok, why = codeupdate.mark_pending(target, self.info)
            logs.info('تحديث: عُلِّم معلّقًا للنسخة %s | نجح=%s'
            % (target or '?', ok))
        except Exception as e:
            logs.catch(e, 'updinstall.mark_pending')
            ok, why = False, str(e)
        if not ok:
            logs.info('فشل تركيب حزمة الكود: ' + str(why))
            self.btn_fallback.Enable(True)
            self.btn_fallback.Show(True)
            self.btn_close.Enable(True)
            self.btn_cancel.SetLabel(t('إغلاق'))
            self.btn_cancel.Enable(True)
            self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.Close())
            win.beep_error()
            self.fail_message(t('تعذّر تركيب تحديث الكود: ') + str(why))
            return
            # الفحص الفعلي للعامل بيحصل في العملية الجديدة بعد ما الكود يتستبدل
        wok, wwhy = True, ''
        if not wok:
            logs.error('فحص العامل بعد التحديث فشل: ' + str(wwhy))
            self.status.SetLabel(t('تم تحديث الكود، لكن فحص المحرك فشل: ') + str(wwhy))
            self.btn_close.Enable(True)
            win.beep_error()
            self.fail_message(t('تم تحديث الكود، لكن المحرك ليس هيعرف يشتغل: ') + str(wwhy))
            return
        done_msg = (t('تم تنزيل التحديث إلى النسخة ')
        + str(self.info.get('version') or '')
        + t('. سيُثبَّت بعد إغلاق البرنامج، ثم يفتح البرنامج من جديد.'))
        self.say(done_msg)
        parent = getattr(self, 'parent', None)
        if parent is not None and hasattr(parent, 'restart_after_update'):
        # مهلة قصيرة عشان رسالة النجاح تُسمع قبل ما البرنامج يقفل
            wx.CallLater(2500, parent.restart_after_update)
        else:
            ok2, why2 = codeupdate.restart_app()
            if not ok2:
                self.status.SetLabel(t('اتحدّث الكود، بس تعذّر أعيد تشغيل البرنامج: ') + str(why2))

    def on_fallback(self, evt=None):
        """حزمة الكود فشلت: نكمّل بالمثبت الكامل."""
        self.mode = 'setup'
        self.btn_fallback.Hide()
        self.state.update({'done': 0, 'total': 0, 'error': '', 'path': '', 'running': True})
        self._stop = False
        self.btn_cancel.Enable(True)
        self.btn_cancel.SetLabel(t('إلغاء'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.on_cancel())
        self.status.SetLabel(t('بنزّل المثبت الكامل بدل حزمة الكود...'))
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()
        self.timer.Start(300)

    def _install(self, path):
        try:
            parent = getattr(self, 'parent', None)
            if parent is not None and hasattr(parent, 'install_update_now'):
                parent.install_update_now(path)
            else:
                ok, why = win.install_update(path)
                if not ok:
                    self.status.SetLabel(t('تعذّر تشغيل المثبت: ') + why)
        except Exception as e:
            logs.catch(e, 'updinstall.install')
            self.status.SetLabel(t('تعذّر تشغيل المثبت: ') + str(e))

    def on_cancel(self, evt=None):
    # ٢.٣.١٩٣: الزرار بيبعت حدث، والدالة لازم تقبله وإلا الضغط يرمي TypeError
        if self.state['running']:
            self._stop = True
            self.status.SetLabel(t('جارٍ إيقاف التنزيل...'))
            self.btn_cancel.Enable(False)
            return
        self.Close()

    def on_close(self, evt):
        if self.state['running']:
            d = wx.MessageDialog(self, t('التنزيل قائم. تقفله؟'), t('تأكيد الإغلاق'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            if d.ShowModal() != wx.ID_YES:
                d.Destroy()
                return
            d.Destroy()
            self._stop = True
        try:
            self.timer.Stop()
        except Exception:
            pass
        self.Destroy()


        # ---------------- نماذج التفريغ ----------------


class SttModelsDialog(wx.Dialog):
    """نموذج التفريغ: تنزيل بشريط تقدّم، وبعد ما يخلص الشاشة تقفل لوحدها.

    لا شاشة «إغلاق» ولا «حذف» بعد التنزيل: الشاشة تتقفل أول ما التنزيل
    ينجح، والبرنامج يكمّل على شاشة اختيار الملف من غير أي ضغطة. الحذف مكانه
    قائمة النماذج في الإعدادات. حالتان:
    - ناقص: «تنزيل» و«إغلاق» (إغلاق = رجوع بلا تنزيل).
    - أثناء التنزيل: شريط تقدّم ونسبة وسرعة ووقت متبقٍّ، وزرار «إلغاء» فقط.
    """

    def __init__(self, parent, auto=False):
        wx.Dialog.__init__(self, parent, title=t('ملف التفريغ'), size=(720, 400))
        self.SetName(t('ملف التفريغ'))
        _rtl(self)
        self.job = None
        self.started = 0.0
        self.auto = auto
        self.state = ''
        self._closed_self = False
        self.text = _Label(self, pos=(14, 14), size=(680, 150), label='')
        self.text.SetName(t('حالة ملف التفريغ'))
        self.gauge = wx.Gauge(self, range=100, pos=(14, 176), size=(680, 24))
        self.gauge.SetName(t('شريط تقدم التنزيل'))
        self.gauge.SetValue(0)
        self.gauge.Hide()
        self.btn_get = wx.Button(self, label=t('تنزيل'), pos=(14, 214), size=(200, 40))
        self.btn_get.SetName(t('تنزيل'))
        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(230, 214), size=(200, 40))
        self.btn_cancel.SetName(t('إلغاء'))
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(446, 214), size=(200, 40))
        self.btn_close.SetName(t('إغلاق'))
        self.btn_get.Bind(wx.EVT_BUTTON, self.on_get)
        self.btn_cancel.Bind(wx.EVT_BUTTON, self.on_cancel)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        bind_slots(self, [
        ('modelget', self.btn_get, lambda: self.on_get(None)),
        ('confirmcancel', self.btn_cancel, lambda: self.on_cancel(None)),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.refresh()
        bind_esc_back(self)
        if auto:
            wx.CallAfter(self.on_get, None)

            # ---------- الحالات ----------
    def _state(self, name):
        """كل حالة بأزرارها: لا يظهر زرار بلا لازمة."""
        self.state = name
        for w in (self.btn_get, self.btn_cancel, self.btn_close):
            try:
                w.Hide()
            except Exception as e:
                logs.catch(e, 'stt_models.hide')
        try:
            self.gauge.Hide()
        except Exception as e:
            logs.catch(e, 'stt_models.gauge_hide')
        if name == 'download':
            self.gauge.Show()
            self.btn_cancel.Show()
            focus = self.btn_cancel
        else:
            self.btn_get.Show()
            self.btn_close.Show()
            focus = self.btn_get
        try:
            self.Layout()
        except Exception as e:
            logs.catch(e, 'stt_models.layout')
        try:
            focus.SetFocus()
        except Exception as e:
            logs.catch(e, 'stt_models.focus')
        logs.info('نموذج التفريغ: الحالة=%s | أزرار ظاهرة=[%s]' % (name, self._shown_buttons()))

    def _shown_buttons(self):
        names = []
        for w in (self.btn_get, self.btn_cancel, self.btn_close):
            try:
                if w.IsShown():
                    names.append(w.GetLabel())
            except Exception as e:
                logs.catch(e, 'stt_models.shown')
        return '، '.join(names)

    def refresh(self):
        miss = models.plan_missing('transcribe')
        if not miss:
        # النموذج موجود: لا شاشة تُعرض، تتقفل فورًا ويكمّل لاختيار الملف
            logs.info('نموذج التفريغ: موجود كامل، الشاشة تتقفل وتكمّل لاختيار الملف')
            self._close_self()
        else:
            mb = models.plan_bytes(miss) / (1024.0 * 1024.0)
            self.text.SetValue(t('ملف التفريغ ليس مكتمل. يحتاج تنزيل %.0f ميجا.') % mb)
            self._state('missing')

            # ---------- التنزيل ----------
    def on_get(self, evt):
        if self.job is not None:
            return
        miss = models.plan_missing('transcribe')
        if not miss:
        # لا شيء يتنزّل: تتقفل الشاشة ويكمّل لاختيار الملف
            self._close_self()
            return
        self.job = download.Job(miss, models.stt_dir())
        self.job.start()
        self.started = time.time()
        self.gauge.SetValue(0)
        self.text.SetValue(t('بدأ التنزيل...'))
        self._state('download')
        self.timer.Start(500)
        a11y.say(t('بدأ تنزيل ملف التفريغ.'), win=self)

    def on_cancel(self, evt=None):
        job = self.job
        if job is None:
            self.refresh()
            return
        job.stop()
        self.text.SetValue(t('يُوقف التنزيل...'))
        logs.info('نموذج التفريغ: إلغاء التنزيل بأمر المستخدم')

    def on_timer(self, evt):
        job = self.job
        if job is None:
            self.timer.Stop()
            return
        from .ui import download_progress_text
        done = float(getattr(job, 'done', 0) or 0) / (1024.0 * 1024.0)
        total = float(getattr(job, 'total', 0) or 0) / (1024.0 * 1024.0)
        spent = max(0.0, time.time() - float(self.started or 0))
        left = None
        if job.percent >= 3 and spent > 1:
            left = spent * (100.0 - job.percent) / float(job.percent)
        self.text.SetValue(download_progress_text(done, total, spent, job.percent, left,
        'جارٍ تنزيل نموذج التفريغ: '))
        try:
            self.gauge.SetValue(max(0, min(100, int(job.percent))))
        except Exception as e:
            logs.catch(e, 'stt_models.gauge')
        if not job.finished:
            return
        self.timer.Stop()
        self.job = None
        if job.error:
            self.text.SetValue(t('فشل التنزيل: ') + errtext.arabic(job.error))
            self._state('missing')
        elif job.stopped:
            self.text.SetValue(t('اتوقف التنزيل.'))
            self._state('missing')
        else:
        # نجح: الشاشة تتقفل لوحدها، والبرنامج يكمّل لاختيار الملف
            logs.info('نموذج التفريغ: اكتمل التنزيل، الشاشة تتقفل وكمّل لاختيار الملف')
            self._close_self()

    def _close_self(self):
        """تقفل الشاشة من نفسها: لا ضغطة ولا شاشة في النص بعد التنزيل."""
        self._closed_self = True
        for w in (self.btn_get, self.btn_cancel, self.btn_close):
            try:
                w.Hide()
            except Exception as e:
                logs.catch(e, 'stt_models.close_hide')
        try:
            self.EndModal(wx.ID_OK)
            return
        except Exception as e:
            logs.catch(e, 'stt_models.endmodal')
        try:
            self.Close()
        except Exception as e:
            logs.catch(e, 'stt_models.close_self')

    def on_close(self, evt):
        """ما يتقفلش وهو بينزّل: المخرج الوحيد «إلغاء»، وإلا التنزيل يضيع في الخلفية."""
        if self.job is not None:
            a11y.say(t('التنزيل جارٍ.'), win=self)
            try:
                self.btn_cancel.SetFocus()
            except Exception as e:
                logs.catch(e, 'stt_models.close_focus')
            try:
                evt.Veto()
            except Exception:
                pass
            return
        self.Destroy()

        # ---------------- شاشة النطاق ----------------


class RangeDialog(wx.Dialog):
    """شاشة تحديد الجزء: أربعة عناصر فقط — نطاق البداية، نطاق النهاية، «بدء»، «إلغاء».

    قرار المستخدم: أي زرار أو عنصر تاني في هذه الشاشة يُشال، في كل الأدوات،
    من هذا المصدر الواحد (لا نسخة لكل أداة).
    """

    def __init__(self, parent, path, seconds=0.0):
        wx.Dialog.__init__(self, parent, title=t('نطاق الفصل'), size=(700, 220))
        self.SetName(t('نطاق الفصل'))
        _rtl(self)
        self.parent = parent
        self.path = path or ''
        self.start_now = False
        self._range_secs = {}
        # الطول الحقيقي من ff.duration في ui. لا تُبنى قائمة من طول مجهول.
        self.seconds = float(seconds or 0.0)
        self.length = int(round(self.seconds * 1000.0)) if self.seconds > 0 else 0

        name = os.path.basename(self.path)
        self.lbl_file = wx.StaticText(self, pos=(16, 12), size=(668, 26),
        label=t('المقطع: ') + name)
        self.set_name(self.lbl_file, t('المقطع'))
        self.lbFrom = wx.StaticText(self, pos=(16, 54), size=(140, 26),
        label=t('البداية'))
        self.set_name(self.lbFrom, t('البداية'))
        from .ui import make_combo
        self.cFrom = make_combo(self, (170, 50), (500, 30), [t('بداية الملف')],
        name=t('البداية'), native=True)
        self.lbTo = wx.StaticText(self, pos=(16, 94), size=(140, 26),
        label=t('النهاية'))
        self.set_name(self.lbTo, t('النهاية'))
        self.cTo = make_combo(self, (170, 90), (500, 30), [t('نهاية الملف')],
        name=t('النهاية'), native=True)
        for combo in (self.cFrom, self.cTo):
            combo.Bind(wx.EVT_CHOICE, self.on_range_pick)
            try:
                combo.Bind(wx.EVT_COMBOBOX, self.on_range_pick)
            except Exception as e:
                logs.catch(e, 'range.bind_combobox')
            combo.Bind(wx.EVT_KEY_DOWN, self.on_range_key)

        self.btn_start = wx.Button(self, label=t('بدء'), pos=(16, 150), size=(220, 40))
        self.set_name(self.btn_start, t('بدء'))
        self.btn_start.Bind(wx.EVT_BUTTON, lambda e: self.on_start_here())
        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(252, 150), size=(220, 40))
        self.set_name(self.btn_cancel, t('إلغاء'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        # الاختصارات بعد إنشاء الزرارين: أي نداء قبل كده بيدوّر على سمة مش موجودة
        bind_slots(self, [
        ('confirmok', self.btn_start, lambda: self.on_start_here()),
        ('confirmcancel', self.btn_cancel, lambda: self.Close()),
        ])
        try:
            self.btn_start.SetDefault()
            self.SetDefaultItem(self.btn_start)
        except Exception as e:
            logs.catch(e, 'range.set_default')

        self._fill_range('ui.ff.duration')
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        try:
            accepts = bool(self.cFrom.AcceptsFocusFromKeyboard())
        except Exception:
            accepts = True
        logs.info('شاشة تحديد الجزء: يقبل التركيز=%s' % accepts)
        # التركيز بعد الظهور لا قبله
        wx.CallAfter(self.cFrom.SetFocus)

    def set_duration(self, seconds):
        """الطول وصل بعد ما الشاشة فتحت: نبنى القوائم دلوقتي.

        الشاشة تفتح فورًا بعد اختيار الملف، وقراءة الطول بتحصل في الخلفية،
        فممنوع نستنى القراءة قبل ما نعرض الشاشة.
        """
        try:
            secs = float(seconds or 0.0)
        except Exception:
            secs = 0.0
        if secs <= 0:
            logs.info('شاشة تحديد الجزء: الطول لم يُقرأ، والقوائم تفضل على بداية/نهاية الملف')
            return False
        self.seconds = secs
        self.length = int(round(secs * 1000.0))
        ok = self._fill_range('طول وصل من الخلفية')
        try:
            from .ui import span_words
            logs.info('شاشة تحديد الجزء: الطول وصل=%.1f ثانية | عناصر=%d'
            % (secs, self._count_of(self.cFrom)))
        except Exception as e:
            logs.catch(e, 'range.set_duration.log')
        return ok

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'range.set_name')

    def _count_of(self, combo):
        try:
            return int(combo.GetCount())
        except Exception:
            return 0

    def _step(self, total):
        """عنصر لكل ثانية كما القديم. فوق ٣٠ دقيقة نُكيّف الخطوة لتحت ١٢٠٠ عنصر."""
        if total > 1800:
            import math
            return float(max(1, int(math.ceil(total / 1200.0))))
        return 1.0

    def _fill_range(self, source=''):
        """قائمة نقاط النطاق: عنصر لكل ثانية، وأول/آخر عنصر باسمه.

        درس: كل قائمة تُبنى من بيانات لم تُقرأ بعد = قائمة بعنصر واحد، وفشل صامت.
        """
        try:
            from .ui import _combo_items, span_words
            total = float(self.length or 0) / 1000.0
            logs.info('_fill_range: دخلت | total=%r | عناصر=%d | المصدر=%s'
            % (total, self._count_of(self.cFrom), source or '؟'))
            if total <= 0:
                logs.info('_fill_range: خروج مبكر | السبب=الطول غير معروف | total=%r'
                % (total,))
                return False
            step = self._step(total)
            first, last = t('بداية الملف'), t('نهاية الملف')
            picks = [first]
            secs = {first: 0.0}
            v = step
            while v < total:
                label = span_words(int(round(v)))
                picks.append(label)
                secs[label] = float(v)
                v += step
            picks.append(last)
            secs[last] = total
            self._range_secs = secs
            _combo_items(self.cFrom, picks)
            _combo_items(self.cTo, picks)
            self.cFrom.SetSelection(0)
            self.cTo.SetSelection(len(picks) - 1)
            if step > 1.0:
                logs.info('قائمة النطاق: خطوة مكيّفة=%d ثانية | العدد=%d | الطول=%.1f'
                % (int(step), len(picks), total))
            else:
                logs.info('قائمة النطاق: العدد=%d | الطول=%.1f | المصدر=%s'
                % (len(picks), total, source or '؟'))
            logs.info('_fill_range: خروج | عناصر=%d | العدد=%d'
            % (len(picks), self._count_of(self.cFrom)))
            return True
        except Exception as e:
            logs.catch(e, 'range.fill')
            return False

    def _pick(self, combo):
        try:
            return self._range_secs.get(combo.GetStringSelection())
        except Exception:
            return None

    def current_range(self):
        a = self._pick(self.cFrom) if self.cFrom is not None else None
        b = self._pick(self.cTo) if self.cTo is not None else None
        if a is None or b is None:
            return None, None
        total = float(self.length or 0) / 1000.0
        if b <= a:
            return None, None
        if a <= 0.0 and (total <= 0.0 or b >= total - 0.5):
            return None, None
        return float(a), float(b)

    def _items_per_minute(self):
        """دقيقة كاملة بالعناصر: PageUp/PageDown مثل القديم (±٦٠ ثانية)."""
        try:
            step = self._step(float(self.length or 0) / 1000.0) or 1.0
            return max(1, int(round(60.0 / step)))
        except Exception:
            return 60

    def _move_choice(self, combo, code, evt):
        """ينقل اختيار القائمة حسب المفتاح. يرجّع True لو عالج المفتاح."""
        try:
            cur = int(combo.GetSelection())
            count = int(combo.GetCount())
            try:
                ctrl = bool(evt.ControlDown())
            except Exception:
                ctrl = False
            if code == getattr(wx, 'WXK_UP', 0):
                new = cur - (10 if ctrl else 1)
            elif code == getattr(wx, 'WXK_DOWN', 0):
                new = cur + (10 if ctrl else 1)
            elif code == getattr(wx, 'WXK_PAGEUP', 0):
                new = cur - self._items_per_minute()
            elif code == getattr(wx, 'WXK_PAGEDOWN', 0):
                new = cur + self._items_per_minute()
            elif code == getattr(wx, 'WXK_HOME', 0):
                new = 0
            elif code == getattr(wx, 'WXK_END', 0):
                new = count - 1
            else:
                return False
            new = max(0, min(count - 1, new))
            if new != cur:
                combo.SetSelection(new)
            return True
        except Exception as e:
            logs.catch(e, 'range.move_choice')
            return False

    def on_range_key(self, evt):
        """احتياطي: نفس المعالجة لو وصل الحدث على العنصر مباشرة."""
        try:
            if self._move_choice(evt.GetEventObject(), evt.GetKeyCode(), evt):
                self.on_range_pick(None)
                self._say_pick(evt.GetEventObject())
                return
        except Exception as e:
            logs.catch(e, 'range.key')
        evt.Skip()

    def _range_combo_focus(self):
        """القائمة التي عليها التركيز الآن، أو None."""
        try:
            cur = wx.Window.FindFocus()
        except Exception:
            cur = None
        for combo in (self.cFrom, self.cTo):
            if combo is not None and cur is combo:
                return combo
        return None

    def on_key(self, evt):
        """CHAR_HOOK على النافذة: الأسهم للقائمة، الإنتر «فصل»، Esc «إلغاء»."""
        try:
            code = evt.GetKeyCode()
        except Exception:
            code = None
        if code == getattr(wx, 'WXK_ESCAPE', 27):
            self.Close()
            return
        if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
        # الإنتر ينفّذ الزر الذي عليه التركيز، وإن لم يكن هناك زر فـبدء
            if press_focused(self):
                return
            self.on_start_here()
            return
        if code in (getattr(wx, 'WXK_TAB', 9), 9):
        # Tab وShift+Tab تنقّل بين العناصر: تُمرَّر كما هي ولا تُحسب مفتاحًا غير معالج
            _cb = self._range_combo_focus()
            logs.info('مفتاح=%s | العنصر=%s | تُركِّز=%s | تنقّل'
            % (code, type(_cb).__name__ if _cb is not None else 'لا شيء',
            'True' if _cb is not None else 'False'))
            try:
                evt.Skip(True)
            except TypeError:
                evt.Skip()
            return
        if code in (getattr(wx, 'WXK_TAB', 9), 9):
        # Tab وShift+Tab تنقّل بين العناصر: تُمرَّر كما هي ولا تُحسب مفتاحًا غير معالج
            _cb = self._range_combo_focus()
            logs.info('مفتاح=%s | العنصر=%s | تُركِّز=%s | تنقّل'
            % (code, type(_cb).__name__ if _cb is not None else 'لا شيء',
            'True' if _cb is not None else 'False'))
            try:
                evt.Skip(True)
            except TypeError:
                evt.Skip()
            return
        if code in (getattr(wx, 'WXK_TAB', 9), 9):
        # Tab وShift+Tab تنقّل بين العناصر: تُمرَّر كما هي ولا تُحسب مفتاحًا غير معالج
            _cb = self._range_combo_focus()
            logs.info('مفتاح=%s | العنصر=%s | تُركِّز=%s | تنقّل'
            % (code, type(_cb).__name__ if _cb is not None else 'لا شيء',
            'True' if _cb is not None else 'False'))
            try:
                evt.Skip(True)
            except TypeError:
                evt.Skip()
            return
        combo = self._range_combo_focus()
        if combo is not None:
            try:
                before = int(combo.GetSelection())
            except Exception:
                before = -1
            if self._move_choice(combo, code, evt):
                try:
                    after = int(combo.GetSelection())
                except Exception:
                    after = -1
                logs.info('مفتاح=%s | العنصر=%s | تُركِّز=True | قبل=%d | بعد=%d'
                % (code, type(combo).__name__, before, after))
                self.on_range_pick(None)
                self._say_pick(combo)
                try:
                    evt.Skip(False)
                except TypeError:
                    pass
                return
            logs.info('مفتاح=%s | العنصر=%s | تُركِّز=True | غير معالج'
            % (code, type(combo).__name__))
        elif code in (getattr(wx, 'WXK_UP', 0), getattr(wx, 'WXK_DOWN', 0),
        getattr(wx, 'WXK_PAGEUP', 0), getattr(wx, 'WXK_PAGEDOWN', 0),
        getattr(wx, 'WXK_HOME', 0), getattr(wx, 'WXK_END', 0)):
            logs.info('مفتاح=%s | العنصر=%s | تُركِّز=False' % (code, 'لا شيء'))
            try:
                evt.Skip(False)
            except TypeError:
                pass
            return
        evt.Skip()

    def one_time(self, ms):
        try:
            sec = max(0, int(int(ms) // 1000))
        except Exception:
            sec = 0
        return '%d:%02d' % (sec // 60, sec % 60)

    def _say_pick(self, combo):
        """يعلن القيمة الجديدة بنفس صياغة عنصر القائمة، بلا صيغة ساعة أبدًا.

        القديم كان يعلن `0:12` فيقرأها القارئ «الثاني عشر مساءً» لأنها شكل وقت.
        فالإعلان دلوقتي هو **نص العنصر نفسه** (من `span_words`) بلا بادئة:
        «ثانيتين»، «دقيقة و٢٣ ثانية»، وعند الطرف «بداية الملف» أو «نهاية الملف».
        والضغط المتكرر عند الطرف لا يعيد نفس الكلام.
        """
        try:
            name = combo.GetStringSelection()
            which = t('البداية') if combo is self.cFrom else t('النهاية')
            first, last = t('بداية الملف'), t('نهاية الملف')
            # قرار المستخدم: الرقم وحده بلا اسم الحقل (٢٥ ثانية، لا النهاية ٢٥ ثانية)،
            # ويبقى بداية الملف ونهاية الملف عند الطرف لأنهما ليسا رقمًا.
            text = name
            try:
                idx = int(combo.GetSelection())
            except Exception:
                idx = -1
            key = (id(combo), idx)
            if getattr(self, '_last_said', None) == key:
            # نفس الموضع مرة تانية (الطرف): ما نعيدش الرقم في كل ضغطة
                return
            self._last_said = key
            # الإعلان على الكومبو نفسه (المسار=العنصر)، لا على عنوان النافذة
            if not a11y.say_control(combo, text):
                a11y.say(text, win=self)
            logs.progress('نطاق: %s | العنصر=%d | النص=%s | نطق=%s'
            % (which, idx, name, text))
        except Exception as e:
            logs.catch(e, 'range.say_pick')

    def on_range_pick(self, evt=None):
        try:
            i_from = self.cFrom.GetSelection()
            i_to = self.cTo.GetSelection()
            if i_from >= i_to:
                if evt is not None and evt.GetEventObject() is self.cTo:
                    self.cFrom.SetSelection(max(0, i_from - 1))
                else:
                    self.cTo.SetSelection(i_from + 1)
                a11y.say(t('وهذه آخر نقطة ممكنة.'), win=self)
        except Exception as e:
            logs.catch(e, 'range.pick')
        try:
            if evt is not None:
                evt.Skip()
        except Exception:
            pass

    def on_start_here(self):
        """«بدء»: يبدأ الفصل بالجزء المحدد."""
        self.start_now = True
        self.Close()

    def on_close(self, evt=None):
        try:
            self.Destroy()
        except Exception as e:
            logs.catch(e, 'range.close')


class PreviewDialog(wx.Dialog):
    """نافذة معاينة صوت: مسافة للتشغيل والإيقاف، والأسهم للتنقل، وسطر وقت."""

    def __init__(self, parent, path, on_save=None, quiet=False):
    # ١.٢.١٦: في النص لكلام العنوان والزر الصوت زي أداة الفصل، بلا كلمة معاينة
        wx.Dialog.__init__(self, parent, title=(t('الصوت') if quiet else t('معاينة')),
        size=(560, 400))
        self.SetName(t('الصوت') if quiet else t('معاينة'))
        _rtl(self)
        self.parent = parent
        self.path = path or ''
        self.playing = False
        self.volume = 80
        self.length = 0
        # ١.٢.١٤: معاينة النص لكلام صامتة تمامًا: لا وقت يُعلن ولا نص يتغير
        self.quiet = bool(quiet)

        self.lbl_name = wx.StaticText(self, pos=(14, 12), size=(520, 24),
        label=os.path.basename(self.path))
        # ١.٢.٢١: عنصر اسم الملف كان اسمه الصوت في الوضع الصامت، فالقارئ كان
        # يقول الصوت مرتين: مرة للنص ومرة للزر. اسمه الآن اسم الملف نفسه.
        self.set_name(self.lbl_name,
        (t('اسم الملف: ') + os.path.basename(self.path)) if quiet
        else t('اسم المقطع'))
        # ٢.٣.١٨٦: سطر الوقت هو أول عنصر في التاب، والمسافة عليه تشغّل وتوقف
        self.lbl_time = _FocusText(self, pos=(14, 44), size=(520, 24),
        label=(t('الوقت') if self.quiet
        else self.time_text(0, 0)))
        self.set_name(self.lbl_time, t('الوقت'))
        # ترتيب الإنشاء هو ترتيب التاب: تشغيل، تأخير، تقديم، صوت أعلى، صوت أقل،
        # حفظ، إغلاق. الحفظ بيظهر بس لما الشاشة الذي فتحت المعاينة تدّي دالة حفظ.
        # ٢.٣.١٨٦: الأزرار الخمسة اتشالت من الشاشة ومن ترتيب التاب بقرار المستخدم،
        # ومهامها باقية على المفاتيح: مسافة تشغيل وإيقاف، أسهم تقديم، فوق وتحت صوت.
        self.btn_play = wx.Button(self, label=(t('الصوت') if quiet else t('تشغيل')),
        pos=(14, 112), size=(180, 36))
        self.set_name(self.btn_play, t('الصوت') if quiet else t('تشغيل وإيقاف'))
        self.btn_play.Bind(wx.EVT_BUTTON, lambda e: self.toggle())
        self.btn_rew = wx.Button(self, label=t('تأخير خمس ثوانٍ'), pos=(204, 112), size=(180, 36))
        self.set_name(self.btn_rew, t('تأخير خمس ثوانٍ'))
        self.btn_rew.Bind(wx.EVT_BUTTON, lambda e: self.seek(-5000))
        self.btn_fwd = wx.Button(self, label=t('تقديم خمس ثوانٍ'), pos=(14, 156), size=(180, 36))
        self.set_name(self.btn_fwd, t('تقديم خمس ثوانٍ'))
        self.btn_fwd.Bind(wx.EVT_BUTTON, lambda e: self.seek(5000))
        self.btn_volup = wx.Button(self, label=t('الصوت أعلى'), pos=(204, 156), size=(180, 36))
        self.set_name(self.btn_volup, t('الصوت أعلى'))
        self.btn_volup.Bind(wx.EVT_BUTTON, lambda e: self.set_volume(self.volume + 10))
        self.btn_voldown = wx.Button(self, label=t('الصوت أقل'), pos=(14, 200), size=(180, 36))
        self.set_name(self.btn_voldown, t('الصوت أقل'))
        self.btn_voldown.Bind(wx.EVT_BUTTON, lambda e: self.set_volume(self.volume - 10))
        self.hidden_keys = (self.btn_play, self.btn_rew, self.btn_fwd,
        self.btn_volup, self.btn_voldown)
        for _w in self.hidden_keys:
            _w.Hide()
        self.on_save = on_save
        self.btn_save = None
        self.saved = False
        if on_save is not None:
            self.btn_save = wx.Button(self, label=t('حفظ'), pos=(14, 88), size=(180, 36))
            self.set_name(self.btn_save, t('حفظ'))
            self.btn_save.Bind(wx.EVT_BUTTON, lambda e: self.save())
        self.btn_close = wx.Button(self, label=t('إغلاق'), pos=(204, 88), size=(160, 36))
        self.set_name(self.btn_close, t('إغلاق'))
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        # ٢.٣.٢١١: سطر حالة الحفظ مش عنصر على الشاشة: النتيجة بتتقال بالناطق
        # وبس، فالمعاينة تفضل بنفس عناصر معاينة الفصل.
        self.lbl_save = wx.StaticText(self, pos=(14, 132), size=(540, 44), label='')
        self.lbl_save.Hide()
        bind_slots(self, [
        ('preview', self.btn_play, lambda: self.toggle()),
        ('previewrew', self.btn_rew, lambda: self.seek(-5000)),
        ('previewfwd', self.btn_fwd, lambda: self.seek(5000)),
        ('previewvolup', self.btn_volup, lambda: self.set_volume(self.volume + 10)),
        ('previewvoldown', self.btn_voldown, lambda: self.set_volume(self.volume - 10)),
        ('save1', self.btn_save, lambda: self.save()),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        self.set_name(self.lbl_save, t('حالة الحفظ'))
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._load()
        # ١.٢.١٩: شاشة نتيجة النص لكلام: الصوت وحفظ وإغلاق وسطر حالة نصي،
        # وبلا أي عنصر وقت وبلا أي عنصر متحرك. معاينة الفصل ما اتغيّرتش.
        if self.quiet:
            try:
                self.lbl_time.Hide()
                self.btn_play.Show()
                # ١.٢.٢٠: اسم الزر الصوت بالحرف، بلا (مسافة) وبلا أي كلمة زيادة.
                # والاختصار يفضل شغال، لكن ما يتكتبش على الشاشة.
                for _w, _txt in ((self.btn_play, t('الصوت')),
                (self.btn_save, t('حفظ')),
                (self.btn_close, t('إغلاق'))):
                    if _w is None:
                        continue
                    _w.SetLabel(_txt)
                    self.set_name(_w, _txt)
                    # ١.٢.٢١: عنصر اسم الملف ما يتقراش في المعاينة: المعاينة أربعة
                    # عناصر بس — الصوت وحفظ وإغلاق وسطر الحالة.
                self.lbl_name.Hide()
                self.lbl_save.SetLabel(self._result_line())
                self.set_name(self.lbl_save, self._result_line())
                self.lbl_save.Show()
                self.btn_play.SetFocus()
                self._log_inventory()
            except Exception as e:
                logs.catch(e, 'sound.quiet_layout')
        else:
        # ٢.٣.١٨٦: التركيز على سطر الوقت، والمسافة عليه تشغّل وتوقف
            try:
                self.lbl_time.SetFocus()
            except Exception as e:
                logs.catch(e, 'sound.focus_time')

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'sound.set_name')

    def time_text(self, pos, total):
        """الوقت بالكلام: «١٢ ثانية من ٧ ثوانٍ» — لا صيغة ساعة (٠:١٢) التي
        كان القارئ يقرأها «الثانية عشر مساءً» ويحسبها عنصر تقدم.
        """
        def one(ms):
            try:
                sec = max(0, int(ms // 1000))
            except Exception:
                sec = 0
            try:
                from .ui import span_words
                return span_words(sec)
            except Exception as e:
                logs.catch(e, 'sound.time_words')
                return t('%d ثانية') % sec
        return one(pos) + ' ' + t('من') + ' ' + one(total)

    def one_time(self, ms):
        try:
            sec = max(0, int(int(ms) // 1000))
        except Exception:
            sec = 0
        return '%d:%02d' % (sec // 60, sec % 60)

    def _log_inventory(self):
        """سطر سجل بجرد عناصر شاشة النتيجة: الاسم والصنف والظهور والتركيز.

        سطر سجل فقط، بلا أي تغيير في الشاشة. الفائدة: لو قال المستخدم إن
        زرًا غير موجود، يظهر من ملفه هو ما على شاشته بالحرف.
        """
        try:
            rows = []
            for key in ('lbl_name', 'lbl_time', 'btn_play', 'btn_save', 'btn_close',
            'lbl_save', 'btn_rew', 'btn_fwd', 'btn_volup', 'btn_voldown'):
                w = getattr(self, key, None)
                if w is None:
                    continue
                try:
                    shown = 'ظاهر' if w.IsShown() else 'مخفي'
                except Exception:
                    shown = '؟'
                try:
                    focus = 'يقبل التركيز' if w.AcceptsFocus() else 'لا يقبل التركيز'
                except Exception:
                    focus = '؟'
                try:
                    label = w.GetLabel()
                except Exception:
                    label = ''
                try:
                    name = w.GetName()
                except Exception:
                    name = ''
                rows.append('%s=%s[%s] الاسم=%s %s %s'
                % (key, w.__class__.__name__, label, name, shown, focus))
            logs.info('جرد شاشة النتيجة: النافذة=%s | %s'
            % (self.GetName() or t('الصوت'), ' | '.join(rows)))
        except Exception as e:
            logs.catch(e, 'sound.inventory')

    def _result_line(self):
        """سطر حالة نصي واحد لشاشة النتيجة (النص لكلام): بلا وقت وبلا حركة."""
        try:
            return t('تم التحويل.')
        except Exception as e:
            logs.catch(e, 'sound.result_line')
            return t('تم التحويل.')

    def _load(self):
        """المشغّل المشترك: لا MediaCtrl، فما يوجد فشل صامت."""
        from .player import Player
        self.player = Player(say=self.say, volume=self.volume)
        if not self.quiet:
            self.lbl_time.SetLabel(self.time_text(0, 0))

    def say(self, text):
        try:
            a11y.say(text, win=self)
        except Exception as e:
            logs.catch(e, 'sound.say')

    def toggle(self):
    # ٢.٣.١٨٦: لو التشغيل وصل لآخر الملف، المسافة تبدأ من الأول تاني
        try:
            length = int(self.player.length or self.length or 0)
            pos = int(self.player.pos() or 0)
        except Exception as e:
            logs.catch(e, 'sound.toggle.pos')
            length, pos = 0, 0
        finished = bool(length) and pos >= length - 500
        # ٢.٣.٢٠٦: لو المقطع لسه ما خلصش، التشغيل يكمّل من مكان التوقف
        if (not finished) and pos > 500 and not self.player.playing:
            ok, why = self.player.play(self.path)
            if ok:
                try:
                    self.player.seek_to(pos)
                except Exception as e:
                    logs.catch(e, 'sound.resume.seek')
                logs.info('الصوت: تشغيل من مكان التوقف %.1f ثانية | الملف=%s'
                % (pos / 1000.0, os.path.basename(self.path)))
                self.length = self.player.length or self.length
                if not getattr(self, 'quiet', False):
                    try:
                        self.btn_play.SetLabel(t('إيقاف'))
                    except Exception as e:
                        logs.catch(e, 'sound.resume.label')
                if self.player.playing:
                    self.timer.Start(300)
                self._show_time()
                return
            logs.info('الصوت: تعذّر التشغيل من مكان التوقف | السبب=%s' % why)
        if finished:
            ok, why = self.player.play(self.path)
            if ok:
                logs.info('الصوت: أُعيد التشغيل من البداية بعد النهاية | الملف=%s'
                % os.path.basename(self.path))
            else:
                logs.info('الصوت: تعذّرت إعادة التشغيل من البداية | السبب=%s' % why)
        else:
            ok, _why = self.player.toggle(self.path)
        self.length = self.player.length or self.length
        if not getattr(self, 'quiet', False):
            try:
                self.btn_play.SetLabel(t('إيقاف') if self.player.playing else t('تشغيل'))
            except Exception as e:
                logs.catch(e, 'sound.toggle.label')
        if ok and self.player.playing:
            self.timer.Start(300)
        else:
            self.timer.Stop()
        self._show_time()

    def save(self):
        """حفظ المقطع من شاشة المعاينة: المكان ودالة الحفظ من الشاشة التي فتحتها."""
        if not self.on_save:
            return
        try:
            ok, msg = self.on_save(self.path)
        except Exception as e:
            logs.catch(e, 'sound.save')
            ok, msg = False, str(e)
        try:
            self.lbl_save.SetLabel(msg)
            self.set_name(self.lbl_save, msg)
            if getattr(self, 'quiet', False):
                self.lbl_save.Show()
        except Exception as e:
            logs.catch(e, 'sound.save.label')
        if ok:
            self.saved = True
            # ١.٢.١٤: نجاح الحفظ بصفارة الجاهزية (١٠٠٠ هرتز × ١٥٠)، لا نغمة الخطأ
            win.beep_ready()

    def seek(self, ms):
        if not self.player.path:
            self.toggle()
        if not self.player.seek(ms)[0]:
            return
        self._show_time()
        # ١.٢.١٥: السهم ينطق الموضع مرة واحدة عند الضغط، زي معاينة الفصل
        _say_span(self, self.player.pos())

    def seek_to(self, ms):
        if self.player.seek_to(ms)[0]:
            self._show_time()
            _say_span(self, self.player.pos())

    def set_volume(self, value):
        self.volume = self.player.set_volume(value)

    def _show_time(self):
        """سطر الوقت: زي ما هو تمامًا، ما عدا معاينة النص لكلام (quiet).

        في الوضع الصامت السطر ما بيتلمسش خالص: تغييره كل ٣٠٠ مللي على عنصر
        مركّز كان القارئ ينطقه كل مرة («صفر ثانية من صفر ثانية»)، فيمنع سماع
        المقطع. ومعاينة الفصل ما اتغيّرش فيها سطر واحد.
        """
        if getattr(self, 'quiet', False):
            return
        try:
            total = self.player.length or self.length
            self.lbl_time.SetLabel(self.time_text(self.player.pos(), total))
        except Exception as e:
            logs.catch(e, 'sound.time')

    def on_timer(self, evt):
        if not self.player.playing:
            self.timer.Stop()
            try:
                if not getattr(self, 'quiet', False):
                    self.btn_play.SetLabel(t('تشغيل'))
            except Exception as e:
                logs.catch(e, 'sound.timer.label')
            return
        self._show_time()

    def focus_next(self, back=False):
        try:
            from .ui import _tab_move
            _tab_move(self, None, back=back)
        except Exception as e:
            logs.catch(e, 'sound.focus_next')

    def on_key(self, evt):
        """Esc للإغلاق، والأسهم للتقديم ومستوى الصوت، وباقي المفاتيح للقارئ."""
        try:
            code = evt.GetKeyCode()
            if code == wx.WXK_ESCAPE:
                self.Close()
                return
            if code == getattr(wx, 'WXK_SPACE', 32):
            # على زر: المسافة بتضغطه زي العادة. على أي حاجة تانية: تشغيل وإيقاف.
                focused = None
                try:
                    focused = self.FindFocus()
                except Exception as e:
                    logs.catch(e, 'sound.focus')
                if not isinstance(focused, wx.Button):
                    self.toggle()
                    return
            if code == getattr(wx, 'WXK_LEFT', 0):
                self.seek(-5000)
                return
            if code == getattr(wx, 'WXK_RIGHT', 0):
                self.seek(5000)
                return
            if code == getattr(wx, 'WXK_UP', 0):
                self.set_volume(self.volume + 10)
                return
            if code == getattr(wx, 'WXK_DOWN', 0):
                self.set_volume(self.volume - 10)
                return
            if code == getattr(wx, 'WXK_PAGEUP', 0):
                self.seek(-30000)
                return
            if code == getattr(wx, 'WXK_PAGEDOWN', 0):
                self.seek(30000)
                return
        except Exception as e:
            logs.catch(e, 'sound.key')
        evt.Skip()

    def on_close(self, evt=None):
    # ٢.٣.١٩٩: صوت لم يُحفظ: تحذير قبل الإغلاق، لا ضياع صامت
        try:
            if self.on_save and not getattr(self, 'saved', False):
                d = wx.MessageDialog(self, t('الصوت لم يُحفظ. تقفل الشاشة؟'),
                t('تأكيد الإغلاق'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    d.SetYesNoLabels(t('موافق'), t('إلغاء'))
                    ans = d.ShowModal()
                finally:
                    d.Destroy()
                if ans != wx.ID_YES:
                    return
        except Exception as e:
            logs.catch(e, 'sound.close.warn')
        try:
            self.timer.Stop()
        except Exception as e:
            logs.catch(e, 'sound.close.timer')
        try:
            self.player.close()
        except Exception as e:
            logs.catch(e, 'sound.close.player')
        self.Destroy()



class ConvertDialog(wx.Dialog):
    """تحويل الصيغ: زرار «اختر ملف»، ثم الجودة، ثم تحويل، وبعدها حفظ تلقائي.

    ٢.٣.١٨٩: قرار المستخدم — أول شاشة فيها «اختر ملف» فقط، وبعد الاختيار
    تظهر جودة الفيديو (للفيديو) وجودة الصوت و«تحويل» و«إلغاء». أثناء التحويل
    شريط بنسبة مئوية، وبعد الانتهاء حفظ تلقائي ورسالة «تم الحفظ» مع المجلد.
    لا شاشة معاينة ولا زرار حفظ.
    """

    def __init__(self, parent, path=''):
        wx.Dialog.__init__(self, parent, title=t('تحويل الصيغ'), size=(720, 430))
        self.SetName(t('تحويل الصيغ'))
        _rtl(self)
        self.parent = parent
        self.job = None
        self._given_path = str(path or '')
        # ٢.٣.١٩٦: الملف المختار يتذكر بين فتحات الشاشة: شاشة تحديد الجزء
        # كانت تقفل الشاشة، وترجع تفتحها بلا ملف، فزر تحويل لا يجد شيئًا.
        self.src = ''
        try:
        # ٢.٣.٢٠١: الملف اللي ييجي مع الشاشة من الشاشة الرئيسية بس. استرجاع
        # آخر ملف من الإعدادات كان بيفتح الشاشة على ملف قديم المستخدم
        # مش شايفه، وضغطة Enter تحوّله. مفيش استرجاع صامت.
            _last = self._given_path
            if _last and os.path.isfile(_last):
                self.src = _last
        except Exception as e:
            logs.catch(e, 'convert.restore_src')
        self.video = False
        self.out_kind = 'audio'
        self.tmp_dir = ''
        self.out_path = ''
        self.saved_path = ''
        self.step = ''
        self._t0 = 0.0
        self._said_pct = -1
        self._last_stage = ''
        # ٢.٣.٢٠١: الملف المسترجع من الإعدادات بيتقرا نوعه هنا، وإلا ملف فيديو
        # مسترجع كان يتحوّل بصيغة صوت من غير ما المستخدم يشوف حاجة.
        if self.src:
            try:
                from . import tools as _t0
                self.video = os.path.splitext(self.src)[1].lower() in _t0.VIDEO_INPUT_EXT
            except Exception as e:
                logs.catch(e, 'convert.restore_kind')
        self.out_kind = 'video' if self.video else 'audio'
        from . import tools as _tools
        self.video_targets = [x for x in _tools.CONVERT_TARGETS if x['kind'] == 'video']
        self.audio_targets = [x for x in _tools.CONVERT_TARGETS if x['kind'] == 'audio']

        # ---- خطوة ١: زرار واحد ----
        self.btn_pick = wx.Button(self, label=t('اختر ملف'), pos=(60, 80), size=(280, 56))
        self.set_name(self.btn_pick, t('اختر ملف'))
        self.btn_pick.Bind(wx.EVT_BUTTON, self.on_pick)

        # ---- خطوة ٢: اسم الملف، والجودة، وتحويل وإلغاء ----
        self.lbl_file = wx.StaticText(self, pos=(14, 14), size=(692, 26), label='')
        self.set_name(self.lbl_file, t('الملف المختار'))
        self.lbl_v = wx.StaticText(self, pos=(14, 52), size=(330, 24),
        label=t('صيغة الفيديو الناتج'))
        self.set_name(self.lbl_v, t('صيغة الفيديو الناتج'))
        self.cmb_v = wx.Choice(self, pos=(14, 80), size=(330, 30),
        choices=[t(x['name']) for x in self.video_targets])
        self.set_name(self.cmb_v, t('صيغة الفيديو الناتج'))
        self.cmb_v.SetSelection(0)
        wire_combo(self.cmb_v)
        self.lbl_a = wx.StaticText(self, pos=(14, 118), size=(330, 24),
        label=t('صيغة الصوت الناتج'))
        self.set_name(self.lbl_a, t('صيغة الصوت الناتج'))
        self.cmb_a = wx.Choice(self, pos=(14, 146), size=(330, 30),
        choices=[t(x['name']) for x in self.audio_targets])
        self.set_name(self.cmb_a, t('صيغة الصوت الناتج'))
        self.cmb_a.SetSelection(0)
        wire_combo(self.cmb_a)
        self.btn_go = wx.Button(self, label=t('تحويل'), pos=(360, 146), size=(160, 40))
        try:
            self.btn_go.SetDefault()
        except Exception as e:
            logs.catch(e, 'convert.default')
        self.set_name(self.btn_go, t('تحويل'))
        self.btn_go.Bind(wx.EVT_BUTTON, self.on_go)
        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(540, 146), size=(160, 40))
        self.set_name(self.btn_cancel, t('إلغاء'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        # ٢.٣.٢٠١: سطر واحد يقول الناتج المختار: صوت ولا فيديو، وبأي صيغة.
        # تغيير الصيغة من أي قائمة هو الذي يحدد الناتج، فالفيديو يقدر يطلع صوتًا.
        self.lbl_out = wx.StaticText(self, pos=(14, 184), size=(692, 24), label='')
        self.set_name(self.lbl_out, t('الناتج المختار: '))
        self.cmb_v.Bind(wx.EVT_CHOICE, lambda e: self.on_kind_change('video'))
        self.cmb_a.Bind(wx.EVT_CHOICE, lambda e: self.on_kind_change('audio'))

        # ---- خطوة ٣: أثناء التحويل ----
        # ٢.٣.٢٠٥: سطر الحالة زي شاشة العمل في أدوات الفصل: سطر واحد قصير
        self.status = _Label(self, pos=(14, 14), size=(692, 26), label='')
        self.set_name(self.status, t('حالة التحويل'))
        self.lbl_pct = _FocusText(self, pos=(14, 200), size=(692, 24), label=_pct_words(0))
        self.set_name(self.lbl_pct, _pct_words(0))
        self.gauge = wx.Gauge(self, range=100, pos=(14, 230), size=(692, 22))
        # ٢.٣.٢٠٥: نفس اسم شريط شاشة العمل في أدوات الفصل
        self.set_name(self.gauge, t('شريط التقدم'))
        self.lbl_elapsed = wx.StaticText(self, pos=(14, 262), size=(692, 24),
        label=t('المنقضي: ') + t('جاري التحضير'))
        self.set_name(self.lbl_elapsed, t('المنقضي: ') + t('جاري التحضير'))
        self.lbl_rem = wx.StaticText(self, pos=(14, 292), size=(692, 24),
        label=t('الوقت المتبقي: ') + t('جاري التحضير'))
        self.set_name(self.lbl_rem, t('الوقت المتبقي: ') + t('جاري التحضير'))
        # ٢.٣.٢٠١: زرار إيقاف ظاهر أثناء التحويل، مش Esc بس
        self.btn_stop = wx.Button(self, label=t('إيقاف التحويل'), pos=(14, 326), size=(240, 44))
        self.set_name(self.btn_stop, t('إيقاف التحويل'))
        self.btn_stop.Bind(wx.EVT_BUTTON, lambda e: self.stop_convert())

        # ---- خطوة ٤: تم الحفظ ----
        self.lbl_done = _Label(self, pos=(14, 14), size=(692, 200), label='')
        self.set_name(self.lbl_done, t('حالة الحفظ'))
        # ٢.٣.١٩٩: بعد التحويل الزر موافق، لا إغلاق
        self.btn_close = wx.Button(self, label=t('موافق'), pos=(14, 230), size=(160, 40))
        self.set_name(self.btn_close, t('موافق'))
        # ٢.٣.٢٠٢: موافق يقفل شاشة التحويل ويرجّع للرئيسية، ولا يبدأ أي شيء
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.on_done_ok())
        bind_slots(self, [
        ('pickfile', self.btn_pick, lambda: self.on_pick(None)),
        ('confirmok', self.btn_go, lambda: self.on_go(None)),
        ('confirmcancel', self.btn_cancel, lambda: self.Close()),
        ('dlgclose', self.btn_close, lambda: self.Close()),
        ])
        # زرار الإيقاف في ترتيب التاب، ويعمل بالإنتر والمسافة. Esc يفضل رجوع
        # النافذة (ويسأل عن الإيقاف)، فلا نكرر اختصاره على الزرار.

        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        bind_esc_back(self, self.Close)
        # ٢.٣.٢٠١: لو فيه ملف (من الشاشة الرئيسية أو من الفتحة السابقة) الشاشة
        # تفتح على الخيارات ومعاها اسم الملف، مش على اختر ملف بملف مخفي.
        if self.src:
            self._show_chosen(self.src, quiet=False)
        else:
            self.show_step('choose')

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'convert.set_name')

    def _step_widgets(self):
        return {
        'choose': [self.btn_pick],
        'options': [self.lbl_file, self.lbl_v, self.cmb_v, self.lbl_a, self.cmb_a,
        self.lbl_out, self.btn_go, self.btn_cancel],
        'busy': [self.status, self.lbl_pct, self.gauge, self.lbl_elapsed,
        self.lbl_rem, self.btn_stop],
        'done': [self.lbl_done, self.btn_close],
        }

    def show_step(self, step):
        """كل خطوة تظهر وحدها، ولا يوجد عنصر من خطوة تانية على الشاشة."""
        try:
            self.step = step
            all_w = []
            for one in self._step_widgets().values():
                all_w.extend(one)
            for w in all_w:
                w.Hide()
            for w in self._step_widgets().get(step, []):
                w.Show()
                # ٢.٣.٢٠٢: الزر الافتراضي (الإنتر) يتبع الخطوة: تحويل في الخيارات،
                # موافق بعد النجاح، ولا شيء غيرهما — قبل كده ضغطة موافق بعد
                # النجاح كانت بتنفّذ التحويل من جديد لأن تحويل هو الافتراضي.
            if step == 'options':
                self._set_default(self.btn_go)
            elif step == 'done':
                self._set_default(self.btn_close)
            elif step == 'choose':
                self._set_default(self.btn_pick)
            else:
                self._set_default(None)
            self._focus_step(step)
        except Exception as e:
            logs.catch(e, 'convert.show_step')

    def _set_default(self, btn):
        """يضبط الزر الافتراضي للخطوة الظاهرة، ويلغي افتراضي غيره."""
        try:
            self.SetDefaultItem(btn)
        except Exception as e:
            logs.catch(e, 'convert.default.set')
        try:
            if btn is not None:
                btn.SetDefault()
        except Exception as e:
            logs.catch(e, 'convert.default.btn')

    def _focus_step(self, step):
        try:
            if step == 'choose':
                self.btn_pick.SetFocus()
            elif step == 'options':
                (self.cmb_v if self.video else self.cmb_a).SetFocus()
            elif step == 'busy':
                (self.btn_stop if self.btn_stop.IsShown() else self.lbl_pct).SetFocus()
            elif step == 'done':
                self.btn_close.SetFocus()
        except Exception as e:
            logs.catch(e, 'convert.focus_step')

    def _show_chosen(self, path, quiet=False):
        """يعرض الملف المختار: اسمه في سطر، ونوعه، والناتج المختار، وخطوة الخيارات."""
        try:
            from . import tools as _tools
            self.src = str(path or '')
            self.video = os.path.splitext(self.src)[1].lower() in _tools.VIDEO_INPUT_EXT
            self.out_kind = 'video' if self.video else 'audio'
            line = t('الملف: ') + os.path.basename(self.src)
            self.lbl_file.SetLabel(line)
            self.set_name(self.lbl_file, line)
            self.show_step('options')
            self._apply_kind()
            if not quiet:
            # ٢.٣.٢٠١: اسم الملف يُعلَن بالناطق، ليس سطرًا على الشاشة فقط
                try:
                    a11y.say(line + ' — ' + self._out_line(), win=self)
                except Exception as e:
                    logs.catch(e, 'convert.chosen.say')
        except Exception as e:
            logs.catch(e, 'convert.chosen')

    def _out_line(self):
        """سطر الناتج المختار: نوعه واسم صيغته."""
        try:
            tgt = self.current_target()
            return t('الناتج المختار: ') + t(tgt['name'])
        except Exception as e:
            logs.catch(e, 'convert.out_line')
            return t('الناتج المختار: ')

    def on_kind_change(self, kind):
        """تغيير الصيغة من أي قائمة يحدد نوع الناتج: صوت أو فيديو."""
        try:
            if kind == 'audio' and not self.audio_targets:
                return
            if kind == 'video' and not self.video_targets:
                return
            self.out_kind = str(kind or 'audio')
            self._apply_kind()
            line = self._out_line()
            logs.info('تحويل الصيغ: الناتج المختار=%s' % line)
            try:
                a11y.say(line, win=self)
            except Exception as e:
                logs.catch(e, 'convert.kind.say')
        except Exception as e:
            logs.catch(e, 'convert.kind')

    def on_pick(self, evt=None):
        """«اختر ملف»: ملف صوت أو فيديو، وبعده تظهر الخيارات على طول."""
        if self.job is not None:
        # ٢.٣.٢٠١: ممنوع تغيير الملف والتحويل قائم: الشغل يكمّل على القديم
            try:
                a11y.say(t('التحويل جارٍ.'), win=self)
            except Exception as e:
                logs.catch(e, 'convert.pick.busy')
            return
        try:
            from . import tools as _tools
            exts = sorted(set(_tools.VIDEO_INPUT_EXT) | {'.mp3', '.wav', '.m4a', '.aac',
            '.flac', '.ogg', '.opus', '.wma',
            '.aiff', '.amr', '.m4b'})
            wild = '|'.join(['ملفات الصوت والفيديو (%s)' % ';'.join('*' + e for e in exts),
            ';'.join('*' + e for e in exts),
            t('كل الملفات'), '*.*'])
            dlg = wx.FileDialog(self, t('اختر ملف'), wildcard=wild,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            self.set_name(dlg, t('اختر ملف'))
            ans = dlg.ShowModal()
            path = dlg.GetPath()
            dlg.Destroy()
            if ans != wx.ID_OK or not path:
            # ٢.٣.٢٠١: إلغاء الاختيار فلا يضيع الملف الذي كان مختارًا
                if self.src:
                    self.show_step('options')
                    self._apply_kind()
                else:
                    self.show_step('choose')
                return
            try:
                settings.set('convSrc', path)
            except Exception as e:
                logs.catch(e, 'convert.remember_src')
            self._show_chosen(path)
            logs.info('تحويل الصيغ: الملف=%s | نوع=%s'
            % (os.path.basename(path), 'فيديو' if self.video else 'صوت'))
        except Exception as e:
            logs.catch(e, 'convert.pick')
            if self.src:
                self.show_step('options')
                self._apply_kind()
            else:
                self.show_step('choose')

    def _apply_kind(self):
        """جودة الفيديو تظهر للفيديو وحده، وجودة الصوت في الحالتين."""
        try:
            video = bool(self.video)
            self.lbl_v.Show(video)
            self.cmb_v.Show(video)
            self.lbl_a.Show(True)
            self.cmb_a.Show(True)
            line = self._out_line()
            try:
                self.lbl_out.SetLabel(line)
                self.set_name(self.lbl_out, line)
            except Exception as e:
                logs.catch(e, 'convert.apply_kind.label')
            logs.info('تحويل الصيغ: النوع=%s | كومبو الفيديو=%s | كومبو الصوت=%s | الناتج=%s'
            % ('فيديو' if video else 'صوت',
            'ظاهر' if video else 'مخفي', 'ظاهر', self.out_kind))
        except Exception as e:
            logs.catch(e, 'convert.apply_kind')

    def current_target(self):
        """الصيغة المختارة على حسب نوع الناتج: صوت أو فيديو."""
        try:
            if self.video and self.out_kind == 'video':
                i = self.cmb_v.GetSelection()
                if 0 <= i < len(self.video_targets):
                    return self.video_targets[i]
            i = self.cmb_a.GetSelection()
            if 0 <= i < len(self.audio_targets):
                return self.audio_targets[i]
        except Exception as e:
            logs.catch(e, 'convert.target')
        return self.audio_targets[0]

    def _check_src(self):
        """فحص الملف قبل تشغيل المحرك: موجود، غير فارغ، وصيغته معروفة."""
        try:
            from . import tools as _tools
            if not self.src or not os.path.isfile(self.src):
                return False, t('الملف المختار غير موجود أو فارغ.')
            if os.path.getsize(self.src) <= 0:
                return False, t('الملف المختار غير موجود أو فارغ.')
            ext = os.path.splitext(self.src)[1].lower()
            known = (set(_tools.VIDEO_INPUT_EXT) | {'.mp3', '.wav', '.m4a', '.aac', '.flac',
            '.ogg', '.opus', '.wma', '.aiff', '.amr',
            '.m4b'})
            if ext and ext not in known:
                return False, t('صيغة الملف غير مدعومة في أداة التحويل.')
        except Exception as e:
            logs.catch(e, 'convert.check_src')
        return True, ''

    def _check_save_dir(self):
        """مجلد الحفظ يُفحص قبل البدء، لا بعد ما التحويل يخلص."""
        try:
            out_dir = str(settings.get('saveDir') or '').strip()
            if not out_dir:
                return False, t('مجلد الحفظ غير متاح.')
            if not os.path.isdir(out_dir):
                try:
                    os.makedirs(out_dir, exist_ok=True)
                except Exception:
                    return False, t('مجلد الحفظ غير متاح.')
            probe = os.path.join(out_dir, '.alfareed-write-test')
            with open(probe, 'wb') as f:
                f.write(b'0')
            os.remove(probe)
        except Exception as e:
            logs.catch(e, 'convert.check_save_dir')
            return False, t('مجلد الحفظ غير متاح.')
        return True, ''

    def on_go(self, evt=None):
    # ٢.٣.٢٠١: وظيفة واحدة بس: أي ضغطة تانية والتحويل قائم لا تبدأ شيئًا
        if self.job is not None:
            logs.info('تحويل الصيغ: ضغط تحويل والتحويل قائم، لا شيء يبدأ')
            return
            # ٢.٣.٢٠٢: شاشة النجاح مش مكان بدء تحويل: موافق بس
        if self.step == 'done':
            logs.info('تحويل الصيغ: ضغط تحويل على شاشة النجاح، لا شيء يبدأ')
            return
        if not self.src:
        # ٢.٣.١٩٩: لا خروج صامت: رسالة واضحة والتركيز على اختر ملف
            logs.info('تحويل الصيغ: زر تحويل بلا ملف، لا شيء يبدأ')
            msg = t('اختر ملفًا أولًا بزر «اختر ملف».')
            try:
                a11y.say(msg, win=self)
                self.lbl_file.SetLabel(msg)
                self.set_name(self.lbl_file, msg)
                self.show_step('choose')
                self.btn_pick.SetFocus()
            except Exception as e:
                logs.catch(e, 'convert.no_src')
            return
        ok, why = self._check_src()
        if not ok:
            self._fail(why)
            return
        ok, why = self._check_save_dir()
        if not ok:
            self._fail(why)
            return
            # ٢.٣.١٩٩: نفس الملف بنفس الصيغة: يُسأل قبل إعادة التحويل
        try:
            done = getattr(self, '_converted', None)
            # ٢.٣.٢٠٢: الحارس محفوظ في الإعدادات كذلك، فإغلاق الشاشة وفتحها تاني
            # ما يرجّعش التحويل بلا سؤال.
            try:
                _saved = settings.get('convDone') or {}
                if isinstance(_saved, dict) and _saved.get('path') and not done:
                    done = (_saved.get('path'), str(_saved.get('ext') or ''))
            except Exception as e:
                logs.catch(e, 'convert.repeat.saved')
            if done and done == (self.src, str(self.current_target().get('ext'))):
                d = wx.MessageDialog(self, t('تم تحويل هذا الملف بالفعل. أعيد التحويل؟'),
                t('تحويل الصيغ'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    d.SetYesNoLabels(t('موافق'), t('إلغاء'))
                    ans = d.ShowModal()
                finally:
                    d.Destroy()
                if ans != wx.ID_YES:
                    return
        except Exception as e:
            logs.catch(e, 'convert.repeat')
        logs.info('تحويل الصيغ: ضغط تحويل | الملف=%s' % os.path.basename(self.src))
        try:
            old = getattr(self, 'tmp_dir', '')
            if old:
                tempdirs.drop(old, 'تحويل صيغ جديد')
            tmp = tempdirs.make('alfareed-convert-', 'وسيط تحويل الصيغ')
            self.tmp_dir = tmp
            out = os.path.join(tmp, 'out')
            os.makedirs(out, exist_ok=True)
            tgt = self.current_target()
            extra = {'ext': tgt['ext'], 'args': tgt['args'], 'alt': tgt['alt']}
            self._t0 = time.time()
            self._said_pct = -1
            self._last_stage = t('يُحوَّل الملف')
            self.show_step('busy')
            self.status.SetValue(self._last_stage)
            self.lbl_pct.SetLabel(_pct_words(0))
            self.set_name(self.lbl_pct, _pct_words(0))
            self.gauge.SetValue(0)
            logs.info('تحويل الصيغ: بدء | الصيغة=%s | الامتداد=%s | المجلد=%s'
            % (tgt['name'], tgt['ext'], out))
            self.job = engine.Separation('convert', self.src, out, extra=extra)
            self.job.start()
            self.timer.Start(400)
            logs.info('تحويل الصيغ: العامل اشتغل')
        except Exception as e:
            logs.catch(e, 'convert.go')
            self._fail(t('تعذّر بدء التحويل: ') + errtext.arabic(e))

    def _fail(self, msg):
        """فشل التحويل: تقرير كامل في نافذة تُقرأ (نسخ + إرسال للمطور)، ثم رجوع للخيارات.

        ٢.٣.٢٠١: قبل كده كان سطر قصير في الشاشة بس، ولا يوجد تقرير ولا رجوع.
        """
        try:
            logs.info('تحويل الصيغ: فشل | %s' % msg)
        except Exception as e:
            logs.catch(e, 'convert.fail.log')
        try:
            win.beep_error()
        except Exception as e:
            logs.catch(e, 'convert.fail.beep')
        try:
            show_error_report(self, t('خطأ'), msg,
            log_dir=os.path.dirname(logs.log_path())).ShowModal()
        except Exception as e:
            logs.catch(e, 'convert.fail.report')
        try:
            self.show_step('options')
            self._apply_kind()
        except Exception as e:
            logs.catch(e, 'convert.fail.back')
        return None

    def _arabic_failure(self, text):
        """سبب عربي مقروء لخطأ المحرك، والنص التقني يفضل في التقرير."""
        raw = str(text or '')
        low = raw.lower()
        if 'no space left' in low or 'disk full' in low:
            return t('تعذّر الحفظ: القرص ممتلئ أو المجلد غير متاح.')
        if ('invalid data' in low or 'moov atom' in low or 'could not find codec' in low
        or 'error while decoding' in low or 'invalid argument' in low
        or 'end of file' in low or 'truncat' in low):
            return t('تعذّر التحويل: الملف تالف أو غير مكتمل.')
        if 'unknown encoder' in low or 'encoder not found' in low or 'unrecognized' in low:
            return t('تعذّر التحويل: صيغة الناتج غير مدعومة على هذا الجهاز.')
        return t('تعذّر التحويل: ') + raw[-300:]

    def show_progress(self, pct):
        try:
            pct = max(0, min(100, int(pct)))
            self.gauge.SetValue(pct)
            txt = _pct_words(pct)
            self.lbl_pct.SetLabel(txt)
            self.set_name(self.lbl_pct, txt)
            elapsed = max(0.0, time.time() - (self._t0 or time.time()))
            e_txt = t('المنقضي: ') + _clock_words(elapsed)
            self.lbl_elapsed.SetLabel(e_txt)
            self.set_name(self.lbl_elapsed, e_txt)
            if pct >= 3:
                r_txt = t('الوقت المتبقي: ') + _clock_words(elapsed * (100.0 - pct) / pct)
            else:
                r_txt = t('الوقت المتبقي: ') + t('جاري التحضير')
            self.lbl_rem.SetLabel(r_txt)
            self.set_name(self.lbl_rem, r_txt)
            tens = pct - (pct % 10)
            if tens != self._said_pct:
                self._said_pct = tens
                try:
                    a11y.say(_pct_words(tens), win=self)
                except Exception as e:
                    logs.catch(e, 'convert.pct_say')
        except Exception as e:
            logs.catch(e, 'convert.show_progress')

    def on_timer(self, evt):
        job = self.job
        if job is None:
            self.timer.Stop()
            return
        try:
            for ev in job.poll():
                kind = ev.get('event')
                if kind == 'stage':
                    stage = str(ev.get('msg', ''))
                    self.status.SetValue(stage)
                    # ٢.٣.٢٠١: المرحلة تُعلَن، لا تُكتب في سطر بس
                    if stage and stage != self._last_stage:
                        self._last_stage = stage
                        try:
                            a11y.say(stage, win=self)
                        except Exception as e:
                            logs.catch(e, 'convert.stage_say')
                elif kind == 'progress':
                    self.show_progress(int(ev.get('pct') or 0))
                elif kind == 'fatal':
                    self.status.SetValue(t('فشل: ') + str(ev.get('msg', '')))
            if job.finished:
                self.timer.Stop()
                self._done(job)
        except Exception as e:
            logs.catch(e, 'convert.timer')

    def _done(self, job):
        self.job = None
        if job.error:
            self._fail(self._arabic_failure(job.error) + '\n' + t('التفاصيل: ')
            + str(job.error))
            return
        tgt = self.current_target()
        files = [f for f in job.result_files()
        if f.lower().endswith('.' + str(tgt['ext']).lower())]
        if not files:
            files = list(job.result_files())
        if not files:
            self._fail(t('انتهى المحرك دون أن يكتب ملفًا.') + '\n' + t('السجل: ')
            + str(logs.log_path()))
            return
        self.out_path = files[0]
        self.show_progress(100)
        ok, msg = self.save_output(self.out_path, tgt)
        cancelled = (not ok) and str(msg) == t('لم يُحفظ الملف.')
        if ok:
        # ٢.٣.١٩٩: يُسجَّل الملف المحوَّل، فلا يعيد التحويل بلا طلب
            self._converted = (self.src, str(tgt['ext']))
            try:
                settings.set('convDone', {'path': self.src, 'ext': str(tgt['ext'])})
            except Exception as e:
                logs.catch(e, 'convert.done.save')
        self.show_step('done')
        if ok:
            folder = str(settings.get('saveDir') or '').strip()
            line = t('تم التحويل بنجاح، وتم الحفظ في المجلد التلقائي.')
            line += '\n' + t('المجلد: ') + folder
            line += '\n' + t('المسار: ') + str(self.saved_path or '')
        elif cancelled:
        # ٢.٣.٢٠٢: إلغاء الاستبدال ليس فشلًا: رجوع للخيارات برسالة محايدة
            logs.info('تحويل الصيغ: أُلغي الاستبدال | الملف=%s' % os.path.basename(self.src))
            try:
                self.show_step('options')
                self._apply_kind()
                a11y.say(t('أُلغيت الكتابة. الملف الموجود لم يتغيّر.'), win=self)
            except Exception as e:
                logs.catch(e, 'convert.cancel.back')
            return
        else:
            line = t('تعذّر الحفظ: ') + msg
        self.lbl_done.SetValue(line)
        self.set_name(self.lbl_done, line)
        # ٢.٣.٢٠١: إعلان واحد مسموع، والشاشة تفضل لحد ما يضغط موافق —
        # الرجوع التلقائي كان بيشيل الرسالة قبل ما يقراها.
        # ٢.٣.٢٠٢: الإعلان على مرحلتين وبعد تثبيت التركيز على موافق،
        # لأن إعلانًا واحدًا طويلًا كان بيتقطع عند المسار: D:.
        try:
            a11y.say(t('تم التحويل بنجاح، وتم الحفظ في المجلد التلقائي.'), win=self)
            if ok:
                _path = str(self.saved_path or '')
                wx.CallLater(1200, lambda p=_path: a11y.say(t('المسار: ') + p, win=self))
        except Exception as e:
            logs.catch(e, 'convert.done.say')
        if ok:
        # ٢.٣.٢٠٢: نفس صفارة انتهاء الفصل بالحرف (beep_ready)، لا صوت الخطأ
            win.beep_ready()
        elif not cancelled:
            win.beep_error()
            self._fail(line)

    def save_output(self, path, tgt):
        """حفظ تلقائي في مجلد الحفظ، باسم الأصل والصيغة الجديدة، بلا سؤال مكان."""
        try:
            if not path or not os.path.isfile(path):
                return False, t('لا يوجد ملف ناتج.')
            out_dir = str(settings.get('saveDir') or '').strip()
            if not out_dir:
                return False, t('مجلد الحفظ غير محدد في الإعدادات.')
            os.makedirs(out_dir, exist_ok=True)
            base = names.base_of(self.src) or t('النتيجة')
            ext = '.' + str(tgt['ext'])
            fname = names.clean(base) + ext
            dest = os.path.join(out_dir, fname)
            if os.path.exists(dest):
            # ٢.٣.١٩٩: الاسم الموجود يُسأل عنه، لا نسخة صامتة برقم
                d = wx.MessageDialog(self, t('الملف موجود. أستبدله؟'), t('تحويل الصيغ'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    d.SetYesNoLabels(t('موافق'), t('إلغاء'))
                    ans = d.ShowModal()
                finally:
                    d.Destroy()
                if ans != wx.ID_YES:
                    return False, t('لم يُحفظ الملف.')
                    # ٢.٣.٢٠١: كتابة في ملف مؤقت ثم استبدال: لو القرص امتلأ أو الحفظ
                    # اتقطع، فلا يبقى ملف ناقص بالاسم النهائي.
            part = dest + '.part'
            logs.info('كتابة ملف: المسار=%s | المستدعي=ConvertDialog.save_output | السبب=تحويل صيغة'
            % dest)
            import shutil
            try:
                if os.path.exists(part):
                    os.remove(part)
                shutil.copyfile(path, part)
                if os.path.getsize(part) != os.path.getsize(path):
                    raise IOError('حجم النسخة غير مطابق')
                os.replace(part, dest)
            except Exception:
                try:
                    if os.path.exists(part):
                        os.remove(part)
                except OSError:
                    pass
                raise
            self.saved_path = dest
            logs.info('حفظ: الزر=تلقائي | الملف=%s | الحجم=%d'
            % (os.path.basename(dest), os.path.getsize(dest)))
            return True, t('تم الحفظ في مجلد ') + out_dir + ' — ' + fname
        except Exception as e:
            logs.catch(e, 'convert.save')
            low = str(e).lower()
            if 'no space left' in low or 'disk full' in low or 'errno 28' in low:
                return False, t('تعذّر الحفظ: القرص ممتلئ أو المجلد غير متاح.')
            return False, t('تعذّر الحفظ: القرص ممتلئ أو المجلد غير متاح.') + ' (' + str(e) + ')'

    def on_done_ok(self, evt=None):
        """«موافق» بعد النجاح: إغلاق الشاشة والرجوع للرئيسية بلا أي بدء."""
        logs.info('تحويل الصيغ: موافق على شاشة النجاح | النتيجة=رجوع للرئيسية بلا وظيفة جديدة')
        try:
            self.Close()
        except Exception as e:
            logs.catch(e, 'convert.done.ok')

    def stop_convert(self, evt=None):
        """إيقاف التحويل من زرار ظاهر: يسأل، يوقف، يقول النتيجة، ويرجع للخيارات."""
        job = self.job
        if job is None:
            return
        try:
            d = wx.MessageDialog(self, t('أوقف التحويل؟'), t('تأكيد الإيقاف'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            try:
                d.SetYesNoLabels(t('موافق'), t('إلغاء'))
                ans = d.ShowModal()
            finally:
                d.Destroy()
            if ans != wx.ID_YES:
                return
        except Exception as e:
            logs.catch(e, 'convert.stop.ask')
        try:
            self.timer.Stop()
            job.stop()
        except Exception as e:
            logs.catch(e, 'convert.stop.kill')
        self.job = None
        try:
            tempdirs.drop(getattr(self, 'tmp_dir', ''), 'إيقاف تحويل الصيغ')
            self.tmp_dir = ''
        except Exception as e:
            logs.catch(e, 'convert.stop.tmp')
        logs.info('تحويل الصيغ: أُوقف بأمر المستخدم')
        try:
            self.show_step('options')
            self._apply_kind()
            a11y.say(t('تم إيقاف التحويل.'), win=self)
        except Exception as e:
            logs.catch(e, 'convert.stop.back')

    def on_close(self, evt=None):
        try:
            if self.job is not None and self.job.running:
                d = wx.MessageDialog(self, t('فيه تحويل قائم. تقفل وتوقفه؟'), t('تأكيد الإغلاق'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                if d.ShowModal() != wx.ID_YES:
                    d.Destroy()
                    return
                d.Destroy()
                self.job.stop()
                # ٢.٣.٢٠١: ننتظر موت العملية قبل حذف مجلد النوبة، وإلا الملفات
                # تبقى مقفولة على ويندوز والمجلد يفضل في القرص.
                try:
                    deadline = time.time() + 5.0
                    while self.job is not None and self.job.running and time.time() < deadline:
                        time.sleep(0.1)
                except Exception as e:
                    logs.catch(e, 'convert.close.wait')
        except Exception as e:
            logs.catch(e, 'convert.close')
        self.timer.Stop()
        try:
            if getattr(self, 'tmp_dir', ''):
                tempdirs.drop(self.tmp_dir, 'إغلاق شاشة تحويل الصيغ')
                self.tmp_dir = ''
        except Exception as e:
            logs.catch(e, 'convert.close.tmp')
        self.Destroy()


def show_error_report(parent, title, why='', log_dir=None, on_send=None):
    """مكوّن الخطأ المشترك لكل الأدوات: التقرير نصًا، ونسخ، وإرسال للمطور، ومجلد السجل."""
    try:
        from . import report
        body = (str(why or '') + '\n\n' + report.build(why)).strip()
    except Exception as e:
        logs.catch(e, 'dialogs.error_report.build')
        body = str(why or '')
    d = TextView(parent, title, body, t('إغلاق'), name=title,
    copy_label=t('نسخ إلى الحافظة'), log_dir=log_dir,
    send_label=t('إرسال إلى المطور'), on_send=on_send)
    return d


class OkDialog(wx.Dialog):
    """رسالة تأكيد بزر واحد «موافق» — بلا أي اختيار ثانٍ في الرسالة (طلب أبو بدر)."""

    def __init__(self, parent, message, title):
        wx.Dialog.__init__(self, parent, title=title, size=(600, 240))
        self.SetName(title)
        _rtl(self)
        self.msg = _Label(self, pos=(14, 14), size=(572, 130), label=message)
        self.msg.SetName(message)
        self.btn_ok = wx.Button(self, label=t('موافق'), pos=(200, 156), size=(200, 46))
        self.btn_ok.SetName(t('موافق'))
        self.btn_ok.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_OK))
        self.btn_ok.SetFocus()
        bind_esc_back(self, lambda: self.EndModal(wx.ID_CANCEL))


def ask_ok(parent, message, title):
    """يعرض رسالة تأكيد بزر «موافق» واحد. يرجع True لو ضغطه، وFalse لو خرج بـ Esc."""
    d = OkDialog(parent, message, title)
    try:
        return d.ShowModal() == wx.ID_OK
    finally:
        try:
            d.Destroy()
        except Exception as e:
            logs.catch(e, 'okdialog.destroy')


class TtsDialog(wx.Dialog):
    """تحويل النص إلى كلام: شاشة واحدة زي القديم بالحرف.

    القديم (openVoiceTool في gui.ps1) كان شاشة واحدة: مربع كتابة، وصندوق حالة،
    وشريط تقدم، وأربعة أزرار: «تحويل النص إلى كلام»، «استماع»، «حفظ الصوت»،
    «إغلاق» — وأثناء العمل نفس زر «إغلاق» بيبقى «إيقاف التحويل».
    و٢.٣.١٩٦: «اختر الكتاب» اتشالت من هنا، وتحويل الكتاب أداة مستقلة في الكومبو.
    """

    MAX_CHARS = 1000
    CHARS_PER_SECOND = 15.0
    TIMEOUT_SECONDS = 3600.0

    def __init__(self, parent, step='text', book_path=''):
        wx.Dialog.__init__(self, parent, title=t('الأصوات، تحويل النص إلى كلام'),
        size=(720, 460))
        self.SetName(t('الأصوات، تحويل النص إلى كلام'))
        _rtl(self)
        self.parent = parent
        self.job = None
        self.out_path = ''
        self.book_path = ''
        self.step = ''
        self.saved = False
        self.busy = False
        self._last_stage = ''
        # ٢.٣.١٩٣: الطلب الذي يتنفّذ بعد ما الحوار يقفل (زي بدء تحويل الكتاب)
        self.next_action = None


        # ---- الخطوة ٢: مربع الكتابة، وبعده خانة التشكيل وتحويل وإلغاء ----
        self.box = wx.TextCtrl(self, pos=(14, 14), size=(692, 250), style=wx.TE_MULTILINE)
        self.box.SetName(t('النص'))
        # النص لا يُقصّ أبدًا: فوق الألف يُرفض برسالة واضحة
        self.box.SetHelpText(t('أقصى طول ألف حرف. النص لا يُقص، وفوق الألف يُرفض برسالة.'))
        self.box.Bind(wx.EVT_TEXT, self.on_text)
        self.chk_tashkeel = wx.CheckBox(self, pos=(14, 272), size=(300, 26),
        label=t('تشكيل النص قبل القراءة'))
        self.set_name(self.chk_tashkeel, t('تشكيل النص قبل القراءة'))
        self.chk_tashkeel.SetValue(settings.flag('tashkeel'))
        self.chk_tashkeel.Bind(wx.EVT_CHECKBOX, self.on_tashkeel_toggle)
        # ٢.٣.١٩٧: لا يوجد أي سطر عن نموذج التشكيل. نموذجه بينزل مع الصوت تلقائي.
        # كومبو الصوت: بيظهر بس لما يبقى فيه أكتر من صوت منزّل
        self.voice_lbl = wx.StaticText(self, pos=(330, 276), size=(60, 24), label=t('الصوت'))
        self.set_name(self.voice_lbl, t('الصوت'))
        self.voice = wx.Choice(self, pos=(394, 270), size=(312, 30), choices=[])
        self.set_name(self.voice, t('الصوت'))
        self.voice.Bind(wx.EVT_CHOICE, lambda e: None)
        wire_combo(self.voice)
        # ٢.٣.١٩٧: أول شاشة زرارين وإلغاء وبس: أدخل النص واختر كتاب txt
        self.btn_enter_text = wx.Button(self, label=t('أدخل النص'), pos=(14, 352),
        size=(220, 40))
        self.set_name(self.btn_enter_text, t('أدخل النص'))
        self.btn_enter_text.Bind(wx.EVT_BUTTON, lambda e: self.go_text())
        self.btn_book = wx.Button(self, label=t('اختر كتاب txt'), pos=(246, 352),
        size=(240, 40))
        self.set_name(self.btn_book, t('اختر كتاب txt'))
        self.btn_book.Bind(wx.EVT_BUTTON, self.on_book)
        # بدء مكان تحويل النص إلى كلام: كلمة تحويل لأداة تحويل الصيغ
        self.btn_go = wx.Button(self, label=t('بدء'), pos=(14, 396), size=(220, 40))
        self.set_name(self.btn_go, t('بدء'))
        self.btn_go.Bind(wx.EVT_BUTTON, self.on_generate)
        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(498, 352), size=(120, 40))
        self.set_name(self.btn_cancel, t('إلغاء'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, self.on_cancel_button)
        # ٢.٣.١٩٩: سطر الرسائل في شاشة النص نفسها (لا سطر مخفي)
        self.lbl_hint = wx.StaticText(self, pos=(14, 306), size=(692, 40), label='')
        self.set_name(self.lbl_hint, t('عدد الحروف: ') + texts.ar_num(0))

        # ---- أثناء التحويل: سطر الحالة، والنسبة، والشريط، والمنقضي، والمتبقي ----
        self.status = _Label(self, pos=(14, 14), size=(692, 250), label='')
        self.set_name(self.status, t('حالة تحويل النص إلى كلام'))
        # ٢.٣.١٨٦: سطر النسبة قابل للتركيز بالتاب، فيقرأه القارئ وقت الحاجة
        self.lbl_pct = _FocusText(self, pos=(14, 272), size=(692, 24),
        label=self._pct_text(0))
        self.set_name(self.lbl_pct, self._pct_text(0))
        self.gauge = wx.Gauge(self, range=100, pos=(14, 300), size=(692, 22))
        self.set_name(self.gauge, t('تقدم تحويل النص إلى كلام'))
        self.lbl_elapsed = wx.StaticText(self, pos=(14, 330), size=(692, 24),
        label=t('المنقضي: ') + t('جاري التحضير'))
        self.set_name(self.lbl_elapsed, t('المنقضي: ') + t('جاري التحضير'))
        self.lbl_rem = wx.StaticText(self, pos=(14, 360), size=(692, 24),
        label=t('الوقت المتبقي: ') + t('جاري التحضير'))
        self.set_name(self.lbl_rem, t('الوقت المتبقي: ') + t('جاري التحضير'))
        # ٢.٣.١٩٦: نفس زر إغلاق يصبح إيقاف التحويل أثناء العمل، مثل القديم
        bind_slots(self, [
        ('ttsenter', self.btn_enter_text, lambda: self.go_text()),
        ('ttsbook', self.btn_book, lambda: self.on_book(None)),
        ('voicesay', self.btn_go, lambda: self.on_generate(None)),
        ('confirmcancel', self.btn_cancel, lambda: self.on_close_button()),
        ('stopnow', self.btn_cancel, lambda: self.on_stop(None)),
        ])
        self._t0 = 0.0
        self._said_pct = -1
        self._logged_at = 0.0
        self._busy = False

        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        bind_esc_back(self, self.Close)
        self._fill_voices()
        # ٢.٣.١٩٧: الشاشة تفتح على زرارين وإلغاء: أدخل النص واختر كتاب txt
        self.go_choose()
        # ٢.٣.١٩٦: لا يوجد تنزيل تلقائي عند الفتح، ولا شاشة تنزيل تفاجئ المستخدم
        try:
            wx.CallAfter(self.check_voice_model)
        except Exception as e:
            logs.catch(e, 'tts.check_model.later')
            # ١.٢.٢١: show_book ما بتتندهاش من هنا خالص: الشاشة وقت البناء لسه ما
            # اتعرضتش، فأي سؤال تأكيد أو Close قبل العرض بيسيب الحلقة مفتوحة
            # والشاشة بتظهر بعدها على خطوة أولى — وده كان سبب اختيار الكتاب مرتين.
            # مسار الكتاب بقى من غير شاشة أصوات، وshow_book بتتنده من زرار
            # اختر كتاب txt جوه الشاشة (بعد العرض) بس.
        if book_path:
            logs.info('شاشة الأصوات: مسار كتاب مُمرَّر ولم يُستخدم | %s'
            % os.path.basename(str(book_path)))
        if step == 'text':
        # ١.٢.٢٨: بعد عرض النافذة لا قبلها. التنفيذ قبل العرض كان يترك
        # شاشة choose ظاهرة، فيعود زوج الأزرار مرة ثانية داخل النافذة،
        # ولا يظهر سؤال تنزيل المحرك من أول ضغطة على أدخل النص.
            wx.CallAfter(self.go_text)

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'tts.set_name')

    def end_modal(self, code=0):
        """يقفل الحوار مرة واحدة: إنهاء الحلقة، ثم يدمّره من فتحه."""
        try:
            self.EndModal(code)
        except Exception as e:
            logs.catch(e, 'tts.end_modal')
            try:
                self.Destroy()
            except Exception as e2:
                logs.catch(e2, 'tts.end_modal.destroy')

                # ---------- الخطوات ----------
    def _step_widgets(self):
        return {
        # ٢.٣.١٩٧: أول شاشة: زرارين وإلغاء وبس
        'choose': [self.btn_enter_text, self.btn_book, self.btn_cancel],
        # ٢.٣.٢٠٥: كومبو الصوت وسطره عناصر شاشة النص، فما يظهروش على شاشة
        # العمل — كانوا بيفضلوا ظاهرين فوق شريط التقدم (عنصر زيادة).
        'text': [self.box, self.chk_tashkeel, self.lbl_hint, self.voice_lbl,
        self.voice, self.btn_go, self.btn_cancel],
        'busy': [self.status, self.lbl_pct, self.gauge, self.lbl_elapsed, self.lbl_rem,
        self.btn_cancel],
        # ١.٢.١٩: بعد انتهاء التحويل ما فيهاش أي عنصر: الشاشة اللي بتظهر هي
        # شاشة النتيجة (المعاينة)، مش شاشة الكتابة ومش شاشة العمل بشريطها.
        'result': [],
        }

    def show_step(self, step):
        """كل خطوة تظهر وحدها: لا عنصر من خطوة أخرى على الشاشة."""
        try:
            self.step = step
            all_w = []
            for one in self._step_widgets().values():
                all_w.extend(one)
            for w in all_w:
                w.Hide()
            for w in self._step_widgets().get(step, []):
                w.Show()
            self._focus_step(step)
        except Exception as e:
            logs.catch(e, 'tts.show_step')

    def _focus_step(self, step):
        try:
            if step == 'choose':
                self.btn_enter_text.SetFocus()
            elif step == 'text':
                self.box.SetFocus()
            elif step == 'busy':
                self.lbl_pct.SetFocus()
        except Exception as e:
            logs.catch(e, 'tts.focus_step')

    def _entry_buttons(self, on):
        """إظهار أو إخفاء زرَّي المدخل: «أدخل النص» و«اختر كتاب txt»."""
        for name in ('btn_enter_text', 'btn_book'):
            w = getattr(self, name, None)
            try:
                if w is None:
                    continue
                if on:
                    w.Show()
                else:
                    w.Hide()
            except Exception as e:
                logs.catch(e, 'tts.entry_buttons.' + name)

    def go_choose(self):
        """أول شاشة: «أدخل النص» و«اختر كتاب txt» و«إلغاء»، وكومبو الصوت لو فيه أصوات."""
        self.book_path = ''
        self.show_step('choose')
        # ١.٢.٢٨: زوج الأزرار يرجع مع شاشة الاختيار صريحًا
        self._entry_buttons(True)
        self._show_voice_if_many(True)
        self.apply_voice_state()

    def engine_missing(self):
        """ملفات المحرك الناقصة. التنزيل من داخل الأداة بسؤال واحد."""
        try:
            return ttsengine.plan_all()
        except Exception as e:
            logs.catch(e, 'tts.engine_missing')
            return []

    def need_engine(self, entry='text'):
        """لو المحرك ناقص: يطلب التنزيل من الشاشة الرئيسية ويقفل.

        ١.٢.٢٨: الطلب يُسجَّل بعد الإغلاق، لأن الإغلاق يمر على معالج الإغلاق
        الذي يصفّر الطلب؛ وبهذا لا يبقى طلب قديم بعد الإلغاء.
        وentry يحمل المدخل الذي جاء منه المستخدم، فتعود الشاشة بعده إلى
        نفس المدخل: «أدخل النص» يفتح مربع الكتابة، و«اختر كتاب» يفتح الاختيار.
        """
        if not self.engine_missing():
            return False
        self.Close()
        self.next_action = ('engine', entry)
        return True

    def go_text(self):
        """مربع الكتابة، وخانة التشكيل، و«بدء» و«إلغاء»."""
        if self.need_engine('text'):
            return
        self.book_path = ''
        self.show_step('text')
        # ١.٢.٢٨: الزرّان يختفيان على شاشة الكتابة، لا اعتمادًا على الخطوة وحدها
        self._entry_buttons(False)
        # ٢.٣.١٨٣: التشكيل ظاهر من أول لحظة، مش بعد الكتابة
        self._text_extras(True)
        self.apply_voice_state()

    def hint(self, msg, say=True):
        """رسالة عربية على سطر الشاشة نفسه، ومعاها إعلان واحد للقارئ."""
        try:
            self.lbl_hint.SetLabel(msg)
            self.set_name(self.lbl_hint, msg)
        except Exception as e:
            logs.catch(e, 'tts.hint.label')
        if say:
            try:
                a11y.say(msg, win=self)
            except Exception as e:
                logs.catch(e, 'tts.hint.say')

    def voice_ready(self):
        """هل الصوت جاهز؟ بيتسأل سجل المحركات: F5 يحتاج ملفات منزّلة، غيره لأ."""
        try:
            v, miss = ttsengine.voice_state(self.current_voice())
            return bool(v) and not miss
        except Exception as e:
            logs.catch(e, 'tts.voice_ready')
            return False

    def apply_voice_state(self):
        """لو لا يوجد صوت: زر «بدء» معطّل ورسالة واحدة. لا تنزيل ولا زر تنزيل هنا."""
        ok = self.voice_ready()
        try:
            self.btn_go.Enable(ok)
        except Exception as e:
            logs.catch(e, 'tts.voice_state.enable')
        if not ok:
            msg = t('الصوت غير منزّل.')
            # ٢.٣.١٩٩: الرسالة مرة واحدة، بلا تكرار مع كل انتقال
            if not getattr(self, '_voice_said', False):
                self._voice_said = True
                self.hint(msg)
            logs.info('شاشة الأصوات: لا يوجد صوت منزّل | زر البدء معطّل')
        return ok

        # ١.٢.١٤: مدة الصوت التقديرية من عدد الكلمات (٢٫٥ كلمة في الثانية).
    BOOK_WORDS_PER_SECOND = 2.5

    def book_words(self, path):
        """عدد كلمات الكتاب، أو صفر لو تعذّرت القراءة."""
        try:
            with open(path, encoding='utf-8-sig', errors='replace') as f:
                return len(f.read().split())
        except Exception as e:
            logs.catch(e, 'tts.book.words')
            return 0

    def book_question(self, path, words, size):
        """سؤال واحد لتحويل الكتاب: الاسم، والمدة التقديرية، وتنبيه الحجم الكبير."""
        q = t('هل تريد تحويل الكتاب إلى صوت؟')
        try:
            q += '\n' + os.path.basename(path)
        except Exception:
            pass
        if words > 0:
            secs = words / float(self.BOOK_WORDS_PER_SECOND)
            try:
                from .ui import span_words
                q += '\n' + t('المدة التقديرية للصوت: ') + span_words(secs)
            except Exception as e:
                logs.catch(e, 'tts.book.span')
        if size > self.BOOK_WARN_BYTES:
            mb = size / (1024.0 * 1024.0)
            q += '\n' + t('الملف كبير: ') + texts.ar_num(int(round(mb))) + t(' ميجا')
        q += '\n' + t('التحويل يمكن إيقافه.')
        return q

    def show_book(self, path):
        """وضع الكتاب: سؤال تأكيد واحد بزر «موافق»، وبعدها يبدأ التحويل على طول."""
        try:
            path = str(path or '')
            ok, why = self.check_book_file(path)
            if not ok:
                self.hint(why)
                logs.info('وضع الكتاب: الملف مرفوض | السبب=%s' % why)
                return
            try:
                size = os.path.getsize(path)
            except Exception as e:
                logs.catch(e, 'tts.book.size3')
                size = 0
            words = self.book_words(path)
            logs.info('وضع الكتاب: سؤال واحد | الملف=%s | الكلمات=%d | الحجم=%d'
            % (os.path.basename(path), words, size))
            if not ask_ok(self, self.book_question(path, words, size), t('تأكيد البدء')):
                logs.info('وضع الكتاب: ألغى المستخدم قبل البدء')
                self.hint(t('لم يبدأ التحويل.'))
                return
            self.book_path = path
            # ١.٢.٢٨: الطلب بعد الإغلاق، لأن الإغلاق يصفّر الطلب المعلّق
            self.Close()
            self.next_action = ('book', path)
            logs.info('وضع الكتاب: موافقة، ويبدأ التحويل بعد إغلاق الشاشة')
        except Exception as e:
            logs.catch(e, 'tts.show_book')

    def _text_extras(self, on):
        """خانة التشكيل وكومبو الصوت. لا يوجد أي سطر عن نموذج التشكيل."""
        try:
            on = bool(on)
            # ٢.٣.١٩٩: لو النموذج غير موجود لأي سبب، الخانة تختفي بدل أن تكون شكلية
            self.chk_tashkeel.Show(on and not self._tashkeel_missing())
            self._show_voice_if_many(on)
        except Exception as e:
            logs.catch(e, 'tts.text_extras')

    def check_voice_model(self):
        """٢.٣.١٩٦: لا يوجد تنزيل تلقائي. لو الصوت ناقص تظهر رسالة وزر تنزيل بضغطة منه."""
        try:
            voice, miss = ttsengine.voice_state(self.current_voice())
            if not voice or not miss:
                logs.info('شاشة الأصوات: لا يوجد صوت ناقص')
                return False
                # ٢.٣.١٩٨: لا يوجد أي تنزيل في شاشة الأصوات. التنزيل في الإعدادات بس.
            logs.info('شاشة الأصوات: الصوت غير منزّل (%s) | التنزيل من الإعدادات' % voice)
            self.apply_voice_state()
            return False
        except Exception as e:
            logs.catch(e, 'tts.check_model')
            return False

    def _tashkeel_missing(self):
        """التشكيل ناقص إذا لم تكن ملفات نموذج التشكيل موجودة."""
        try:
            from alf import tashkeel as _tash
            return not _tash.ready()
        except Exception as e:
            logs.catch(e, 'tts.tashkeel_missing')
            return True

    def _fill_voices(self):
        """الأصوات المنزّلة فقط: لا يعرض الكومبو صوتًا غير موجود."""
        self._rows = []
        try:
            for key, label, _gain in ttsengine.voices():
                if ttsengine.voice_missing(key):
                    continue
                self._rows.append(key)
                self.voice.Append(t(label))
            cur = ttsengine.pick_voice(settings.get('voice'))
            if cur in self._rows:
                self.voice.SetSelection(self._rows.index(cur))
            elif self._rows:
                self.voice.SetSelection(0)
        except Exception as e:
            logs.catch(e, 'tts.fill_voices')

    def _show_voice_if_many(self, on=True):
        """الكومبو لا يظهر إلا عند وجود أكثر من صوت منزّل، ولا يدخل ترتيب التاب."""
        try:
            many = bool(on) and self.voice.GetCount() > 1
            self.voice.Show(many)
            self.voice_lbl.Show(many)
        except Exception as e:
            logs.catch(e, 'tts.voice_visibility')

    def on_text(self, evt=None):
        """عدّاد الحروف على الشاشة. النص لا يُقصّ، وفوق الألف يُرفض عند «بدء»."""
        try:
            n = len(self.box.GetValue().strip())
            line = t('عدد الحروف: ') + texts.ar_num(n)
            self.lbl_hint.SetLabel(line)
            self.set_name(self.lbl_hint, line)
        except Exception as e:
            logs.catch(e, 'tts.text_counter')

    def on_tashkeel_toggle(self, evt=None):
        try:
            settings.set('tashkeel', '1' if self.chk_tashkeel.GetValue() else '0')
        except Exception as e:
            logs.catch(e, 'tts.tashkeel_toggle')

            # ---------- الكتاب ----------
    def on_book(self, evt=None):
        """«اختر كتاب txt»: ملف نصي، وبعد الاختيار فلا يبقى على الشاشة غير «بدء» و«إلغاء»."""
        if self.need_engine('book'):
            return
        try:
            dlg = wx.FileDialog(self, t('اختيار كتاب'), wildcard='*.txt',
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            self.set_name(dlg, t('اختيار كتاب'))
            ans = dlg.ShowModal()
            path = dlg.GetPath()
            dlg.Destroy()
            if ans != wx.ID_OK or not path:
                return
            self.show_book(path)
        except Exception as e:
            logs.catch(e, 'tts.book')

    BOOK_WARN_BYTES = 1024 * 1024
    BOOK_MAX_BYTES = 10 * 1024 * 1024

    def check_book_file(self, path):
        """فحص الكتاب قبل البدء: موجود، ونص UTF-8، وحجمه في الحد. يرجع (صح، رسالة)."""
        if not path or not os.path.isfile(path):
            return False, t('الملف غير موجود.')
        try:
            size = os.path.getsize(path)
        except Exception as e:
            logs.catch(e, 'tts.book.size')
            return False, t('تعذّرت قراءة حجم الملف.')
        if size > self.BOOK_MAX_BYTES:
            return False, t('الملف أكبر من الحد المسموح (١٠ ميجا). قسّمه ثم أعد المحاولة.')
        try:
            with open(path, 'rb') as f:
                raw = f.read()
            raw.decode('utf-8-sig')
        except Exception as e:
            logs.catch(e, 'tts.book.encoding')
            return False, t('الملف ليس نصًا بترميز UTF-8. حوّله إلى UTF-8 ثم أعد المحاولة.')
        return True, ''

        # ---------- استماع وحفظ الناتج ----------
    def on_play(self, evt=None):
        """«استماع»: يفتح المعاينة على آخر صوت متولّد."""
        try:
            if not self.out_path or not os.path.isfile(self.out_path):
                a11y.say(t('لا يوجد صوت متولّد بعد.'), win=self)
                return
            self._open_preview(self.out_path)
        except Exception as e:
            logs.catch(e, 'tts.play')

    def on_save(self, evt=None):
        """«حفظ الصوت»: يحفظ في مجلد الحفظ من الإعدادات، ويقول المسار."""
        try:
            if not self.out_path or not os.path.isfile(self.out_path):
                a11y.say(t('لا يوجد صوت متولّد بعد.'), win=self)
                return
            ok, msg = self.save_output(self.out_path)
            self.status.SetValue(msg)
            self.set_name(self.status, msg)
            a11y.say(msg, win=self)
        except Exception as e:
            logs.catch(e, 'tts.save_button')

            # ---------- التحويل ----------
    def on_generate(self, evt=None):
        text = self.box.GetValue().strip()
        if len(text) < 1:
        # ١.٢.٢٠: لو فيه كتاب مختار، بدء يبدأه بدل ما يقول مفيش نص
            if self.book_path:
                self.show_book(self.book_path)
                return
                # ٢.٣.١٩٩: لا خروج صامت
            self.hint(t('لا يوجد نص.'))
            try:
                self.box.SetFocus()
            except Exception as e:
                logs.catch(e, 'tts.empty.focus')
            return
            # النص لا يُقصّ، وفوق ألف حرف يُرفض برسالة على الشاشة نفسها
        if len(text) > self.MAX_CHARS:
            self.hint(t('أدخل نصًا من حرف واحد إلى ألف حرف. لن يُقص النص تلقائيًا.'))
            try:
                self.box.SetFocus()
            except Exception as e:
                logs.catch(e, 'tts.long.focus')
            return
        voice = self.current_voice()
        miss = []
        try:
        # الشرط صوت منزّل بس: التشكيل لو ناقص ما يمنعش التحويل (بينزل مع الصوت في الإعدادات)
            voice, miss = ttsengine.voice_state(voice)
        except Exception as e:
            logs.catch(e, 'tts.generate.plan')
        if not voice:
            self.apply_voice_state()
            return
        if miss:
        # ٢.٣.١٩٨: لا يوجد تنزيل هنا. رسالة واحدة، والتنزيل من الإعدادات.
            logs.info('تحويل النص: الصوت غير منزّل (%s) | لا تنزيل في هذه الشاشة' % voice)
            self.apply_voice_state()
            return
            # ٢.٣.١٩٧: رسالة تأكيد واحدة بزر موافق فقط، وبعدها يبدأ على طول
        if getattr(self, '_confirmed', False):
        # الموافقة اتاخدت قبل التنزيل: ما نسألش تاني
            self._confirmed = False
        else:
            if self.out_path and os.path.isfile(self.out_path):
                ask = t('سيبدأ تحويل النص إلى صوت، وسيُحذف الصوت السابق غير المحفوظ.')
            else:
                ask = t('سيبدأ تحويل النص إلى صوت.')
            if not ask_ok(self, ask, t('تأكيد البدء')):
                return
        self._start_step = 'text'
        old_tmp = getattr(self, 'tmp_dir', '')
        if old_tmp:
            tempdirs.drop(old_tmp, 'توليد صوت جديد')
        tmp = tempdirs.make('alfareed-tts-ui-', 'وسيط توليد الصوت')
        self.tmp_dir = tmp
        txt = os.path.join(tmp, 'text.txt')
        with open(txt, 'w', encoding='utf-8') as f:
            f.write(text)
        out = os.path.join(tmp, 'out')
        os.makedirs(out, exist_ok=True)
        extra = {'voice': self.current_voice()}
        # ٢.٣.١٨٢: التشكيل ما يتبعتش لو النموذج مش منزّل
        extra['tashkeel'] = '1' if (self.chk_tashkeel.GetValue()
        and not self._tashkeel_missing()) else '0'
        try:
            extra['speed'] = str(settings.get('ttsSpeed') or '150')
        except Exception as e:
            logs.catch(e, 'tts.extra')
        try:
            self.saved = False
            self.out_path = ''
            self._last_stage = t('جارٍ تحويل النص إلى كلام')
            try:
                a11y.say(t('بدأ التحويل.'), win=self)
            except Exception as e:
                logs.catch(e, 'tts.start.say')
            self._t0 = time.time()
            self._said_pct = -1
            self.show_step('busy')
            self.status.SetValue(self._last_stage)
            self._set_close_mode(True)
            self.job = engine.Separation('tts', txt, out, extra=extra)
            self.job.start()
            try:
                self.gauge.SetValue(0)
            except Exception:
                pass
            self.timer.Start(500)
        except Exception as e:
            logs.catch(e, 'tts.generate')
            self.show_step('text')
            self._text_extras(True)
            self.status.SetValue(t('تعذّر البدء التحويل: ') + errtext.arabic(e))

    def current_voice(self):
        """الصوت المختار: من الكومبو لو ظاهر، وإلا من الإعدادات. بلا افتراض صامت."""
        try:
            i = self.voice.GetSelection()
            rows = getattr(self, '_rows', [])
            if 0 <= i < len(rows):
                return rows[i]
            return rows[0] if rows else (settings.get('voice') or '')
        except Exception as e:
            logs.catch(e, 'tts.current_voice')
            return ''

    def _set_close_mode(self, busy):
        """زر واحد: «إغلاق» في السكون، و«إيقاف التحويل» أثناء العمل، مثل القديم."""
        try:
            self._busy = bool(busy)
            # ٢.٣.١٩٧: إلغاء في السكون، وإيقاف التحويل أثناء العمل
            label = t('إيقاف التحويل') if busy else t('إلغاء')
            self.btn_cancel.SetLabel(label)
            self.set_name(self.btn_cancel, label)
            self.btn_cancel.Show(True)
        except Exception as e:
            logs.catch(e, 'tts.close_mode')

    def on_cancel_button(self, evt=None):
        """«إلغاء»: أثناء العمل يوقف، وإلا يقفل الشاشة."""
        if getattr(self, '_busy', False):
            self.on_stop()
            return
            # ١.٢.٢٨: الإلغاء يصفّر أي طلب معلّق، فلا يأتي سؤال تنزيل بعد إلغاء
        self.next_action = None
        self.Close()

    def on_close_button(self):
        """ضغطة الزر الواحد: توقف لو فيه تحويل، وإلا تقفل الشاشة."""
        if getattr(self, '_busy', False):
            self.on_stop()
            return
        self.Close()

    def _pct_text(self, pct):
        """سطر النسبة: «النسبة ١٠ بالمئة» — نص واحد يقرأه القارئ كاملًا.

        ١.٢.٢١: تحت العشرة بالمئة بنكتب رقمًا عشريًا (٠٫٤)، لأن الكتاب الطويل
        فيه مئات الخطوات وكل خطوة أقل من واحد بالمئة، فالنسبة كانت تقف على
        «٠» دقايق وتبان كأن البرنامج واقف.
        """
        try:
            p = max(0.0, min(100.0, float(pct)))
            if 0 < p < 10:
                whole = int(p)
                tenth = int(round((p - whole) * 10))
                if tenth >= 10:
                    whole, tenth = whole + 1, 0
                return (t('النسبة ') + _ar_num(whole) + '٫' + _ar_num(tenth)
                + t(' بالمئة'))
            return t('النسبة ') + _ar_num(int(p)) + t(' بالمئة')
        except Exception as e:
            logs.catch(e, 'tts.pct_text')
            return t('النسبة ')

    def _clock(self, secs):
        """مدة بالدقائق والثواني، مثل: «دقيقة و٥ ثوانٍ»."""
        try:
            from .ui import span_words
            return span_words(max(0, int(round(float(secs)))))
        except Exception as e:
            logs.catch(e, 'tts.clock')
            return ''

    def show_progress(self, pct):
        """يعرض النسبة والمنقضي والمتبقي، ويعلن العشرات فقط."""
        try:
            pct = max(0.0, min(100.0, float(pct)))
            self._last_pct = pct
            try:
                self.gauge.SetValue(int(pct)) # مخفي، وبيتحدث بلا أي ظهور
            except Exception:
                pass
            self.lbl_pct.SetLabel(self._pct_text(pct))
            self.set_name(self.lbl_pct, self._pct_text(pct))
            if not self._t0:
                self._t0 = time.time()
            elapsed = max(0.0, time.time() - self._t0)
            txt_e = t('المنقضي: ') + self._clock(elapsed)
            self.lbl_elapsed.SetLabel(txt_e)
            self.set_name(self.lbl_elapsed, txt_e)
            # ١.٢.٢١: التقدير يبدأ من أول خطوة (٠٫١٪) مش من ٣٪ — الكتاب الطويل
            # كان بيفضل جاري التحضير نص ساعة قبل ما يطلع أي وقت متبقٍ.
            if pct >= 0.05:
                left = elapsed * (100.0 - pct) / pct
                txt_r = t('الوقت المتبقي: ') + self._clock(left)
            else:
                txt_r = t('الوقت المتبقي: ') + t('جاري التحضير')
            self.lbl_rem.SetLabel(txt_r)
            self.set_name(self.lbl_rem, txt_r)
            # ٢.٣.٢١١: ممنوع إعلان كل نسبة. الإعلان كان بيروح للعنصر المركّز
            # (زرار الإيقاف) فيعيد تسميته ويقاطع النص. النسبة تتكتب على سطرها
            # بس، زي شريط شاشة العمل في أدوات الفصل.
            self._said_pct = int(pct) - (int(pct) % 10)
            if pct >= 100:
                self.lbl_rem.SetLabel(t('الوقت المتبقي: ') + self._clock(0))
        except Exception as e:
            logs.catch(e, 'tts.show_progress')

    def on_timer(self, evt):
        job = self.job
        if job is None:
            self.timer.Stop()
            return
        try:
            for ev in job.poll():
                kind = ev.get('event')
                if kind == 'stage':
                    self._last_stage = str(ev.get('msg', ''))
                    self.status.SetValue(self._last_stage)
                elif kind == 'progress':
                    pct = max(0, min(100, int(ev.get('pct') or 0)))
                    self.show_progress(pct)
                elif kind == 'fatal':
                    self.status.SetValue(t('فشل: ') + str(ev.get('msg', '')))
            if job.finished:
                self.timer.Stop()
                self._done(job)
                return
                # ٢.٣.١٩٦: مهلة ساعة زي القديم، وسطر في السجل كل ٥ ثواني
            spent = max(0.0, time.time() - (self._t0 or time.time()))
            if spent > self.TIMEOUT_SECONDS:
                logs.info('تحويل النص: تجاوز المهلة | %.0f ثانية' % spent)
                self.on_stop()
                msg = t('تجاوز تحويل النص الوقت المسموح به.')
                self.status.SetValue(msg)
                self.set_name(self.status, msg)
                a11y.say(msg, win=self)
                return
            now = time.time()
            if now - getattr(self, '_logged_at', 0.0) >= 5.0:
                self._logged_at = now
                pct = max(0, min(100, int(getattr(self, '_last_pct', 0) or 0)))
                line = (t('التوليد: ') + texts.ar_num(pct) + t(' في المئة. مضى ')
                + self._clock(spent) + t('، والمتبقي تقديرًا ')
                + (self._clock(spent * (100.0 - pct) / pct) if pct >= 3
                else t('غير معروف')) + '.')
                # ١.٢.٢٠: سطر الحالة يفضل جارٍ تحويل النص إلى كلام — رقم المقطع،
                # وسطر النسبة على عنصره. التفصيل ده للسجل فقط.
                logs.info(line)
        except Exception as e:
            logs.catch(e, 'tts.timer')

    def on_stop(self, evt=None):
        """إيقاف التحويل: يقف فعلًا، ويرجع لشاشة النص، بلا حفظ، ويشيل المؤقت."""
        job = self.job
        try:
            if job is not None and job.running:
                job.stop()
                logs.info('تحويل النص: إيقاف من الزر | الحالة=مطلوب الإيقاف')
        except Exception as e:
            logs.catch(e, 'tts.stop')
        self.timer.Stop()
        self.job = None
        tmp = getattr(self, 'tmp_dir', '')
        if tmp:
        # المؤقت بيتشال بعد لحظة عشان العامل يقفل ملفاته الأول
            self.tmp_dir = ''
            try:
                wx.CallLater(2000, tempdirs.drop, tmp, 'إيقاف تحويل الصوت')
            except Exception as e:
                logs.catch(e, 'tts.stop.later')
                try:
                    tempdirs.drop(tmp, 'إيقاف تحويل الصوت')
                except Exception as e2:
                    logs.catch(e2, 'tts.stop.drop')
        self.out_path = ''
        self.saved = False
        self._set_close_mode(False)
        self.go_choose()
        try:
            a11y.say(t('تم إيقاف التحويل.'), win=self)
        except Exception as e:
            logs.catch(e, 'tts.stop.say')

    def _back_after_failure(self, msg):
        """بعد الفشل: تقرير كامل في نافذة تُقرأ، ثم رجوع لشاشة البداية."""
        try:
        # ٢.٣.٢٠١: نفس مكوّن الخطأ المشترك، مش جملة قصيرة
            show_error_report(self, t('خطأ'), msg,
            log_dir=os.path.dirname(logs.log_path())).ShowModal()
        except Exception as e:
            logs.catch(e, 'tts.error_report')
        try:
            self._set_close_mode(False)
            self.go_choose()
            self.hint(msg)
            win.beep_error()
        except Exception as e:
            logs.catch(e, 'tts.back_after_failure')

    def _done(self, job):
        self.job = None
        if job.error:
            self._back_after_failure(t('فشل التحويل: ') + str(job.error))
            return
        files = [f for f in job.result_files() if f.lower().endswith('.wav')]
        if not files:
            self._back_after_failure(t('المحرك انتهى دون أن يكتب صوتًا.'))
            return
        self.out_path = files[0]
        self.show_progress(100)
        self._set_close_mode(False)
        self.show_step('result')
        # ١.٢.١٤: صفارة انتهاء التحويل زي صفارة انتهاء الفصل بالحرف
        win.beep_ready()
        try:
            a11y.say(t('تم التحويل.'), win=self)
        except Exception as e:
            logs.catch(e, 'tts.done.say')
        self._open_preview(self.out_path)

    def _open_preview(self, path):
        """شاشة النتيجة: «الصوت» و«حفظ» و«إغلاق» وسطر حالة، بلا وقت."""
        opened = False
        try:
            self.Hide()
            dlg = PreviewDialog(self.parent or self, path, on_save=self.save_output,
            quiet=True)
            opened = True
            dlg.ShowModal()
        except Exception as e:
            logs.catch(e, 'tts.preview')
        finally:
            if not opened:
            # ما نسيبهاش على شاشة العمل بشريطها: نرجع لشاشة الكتابة برسالة
                try:
                    self.Show()
                    self.show_step('text')
                    self._text_extras(True)
                    self.hint(t('تعذّر فتح شاشة الصوت. الملف محفوظ في مجلد الوسيط.'))
                except Exception as e2:
                    logs.catch(e2, 'tts.preview.fallback')
            try:
                self.Close()
            except Exception as e:
                logs.catch(e, 'tts.preview.back')

    def _save_base(self):
        """اسم ملف الحفظ: اسم الكتاب، أو أول خمس كلمات من النص بحد أقصى أربعين حرفًا."""
        try:
            if self.book_path and not self.box.GetValue().strip():
                return os.path.splitext(os.path.basename(self.book_path))[0]
            words = self.box.GetValue().split()[:5]
            base = ' '.join(words)[:40].strip()
            return base or t('صوت')
        except Exception as e:
            logs.catch(e, 'tts.save_base')
            return t('صوت')

    def save_output(self, path):
        """حفظ الناتج في مجلد الحفظ من الإعدادات: بلا سؤال عن مكان."""
        try:
            if not path or not os.path.isfile(path):
                return False, t('لا يوجد صوت متولّد بعد.')
            out_dir = str(settings.get('saveDir') or '').strip()
            if not out_dir:
                return False, t('مجلد الحفظ غير محدد في الإعدادات.')
            os.makedirs(out_dir, exist_ok=True)
            fname = names.legacy_name(self._save_base(), t('صوت'), '.wav')
            dest = os.path.join(out_dir, fname)
            # ٢.٣.١٩٩: الاسم الموجود يُسأل عنه، لا نسخة صامتة برقم
            if os.path.exists(dest):
                d = wx.MessageDialog(self, t('الملف موجود. أستبدله؟'),
                t('حفظ الصوت'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    d.SetYesNoLabels(t('موافق'), t('إلغاء'))
                    ans = d.ShowModal()
                finally:
                    d.Destroy()
                if ans != wx.ID_YES:
                    return False, t('لم يُحفظ الصوت.')
                logs.info('الاسم موجود، والمستخدم وافق على الاستبدال: %s' % fname)
            logs.info('كتابة ملف: المسار=%s | المستدعي=TtsDialog.save_output | السبب=حفظ صوت النص'
            % dest)
            # ٢.٣.٢٠٩: كتابة في ملف مؤقت ثم استبدال، فما يفضلش ملف ناقص
            import shutil
            part = dest + '.part'
            try:
                if os.path.exists(part):
                    os.remove(part)
                shutil.copyfile(path, part)
                if os.path.getsize(part) != os.path.getsize(path):
                    raise IOError('حجم النسخة غير مطابق')
                os.replace(part, dest)
            except Exception:
                try:
                    if os.path.exists(part):
                        os.remove(part)
                except OSError:
                    pass
                raise
            logs.info('حفظ نهائي: المجلد=%s | الملف=%s | الحجم=%d'
            % (out_dir, fname, os.path.getsize(dest)))
            logs.info('حفظ: الزر=صوت النص | الملف=%s | الحجم=%d'
            % (fname, os.path.getsize(dest)))
            self.saved = True
            # صوت انتهاء العملية بنجاح (نفس صوت الفصل)، لا نغمة الخطأ
            win.beep_ready()
            line = t('تم الحفظ في مجلد ') + out_dir + ' — ' + fname
            try:
                a11y.say(line, win=self)
                a11y.say(t('المسار: ') + dest, win=self)
            except Exception as e:
                logs.catch(e, 'tts.save.say')
            return True, line + '\n' + t('المسار: ') + dest
        except Exception as e:
            logs.catch(e, 'tts.save')
            low = str(e).lower()
            if 'no space left' in low or 'disk full' in low or 'errno 28' in low:
                return False, t('تعذّر الحفظ: القرص ممتلئ أو المجلد غير متاح.')
            return False, t('تعذّر الحفظ: القرص ممتلئ أو المجلد غير متاح.') + ' (' + str(e) + ')'

    def on_key(self, evt):
    # لا اعتراض لمفاتيح القارئ داخل النافذة: الأسهم والمسافة للعناصر. Esc للإغلاق.
        try:
            if evt.GetKeyCode() == wx.WXK_ESCAPE:
                self.Close()
                return
        except Exception as e:
            logs.catch(e, 'tts.key')
        evt.Skip()

    def on_close(self, evt=None):
        try:
            if self.job is not None and self.job.running:
                d = wx.MessageDialog(self, t('فيه تحويل قائم. تقفل وتوقفه؟'), t('تأكيد الإغلاق'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                if d.ShowModal() != wx.ID_YES:
                    d.Destroy()
                    return
                d.Destroy()
                self.job.stop()
        except Exception as e:
            logs.catch(e, 'tts.close')
        self.timer.Stop()
        try:
            if getattr(self, 'tmp_dir', ''):
                tempdirs.drop(self.tmp_dir, 'إغلاق نافذة الأصوات')
                self.tmp_dir = ''
        except Exception as e:
            logs.catch(e, 'tts.close.temp')
            # ٢.٣.١٨٣: الحوار ينهي حلقة العرض بس، والدمار مسؤولية الذي فتحه.
            # قبل كده كان بيدمّر نفسه، وبعدها open_tts كان بيدمّره تاني → RuntimeError.
            # ١.٢.٢٨: أي إغلاق عادي يصفّر الطلب المعلّق (need_engine يعيد تسجيله بعده).
        self.next_action = None
        self.end_modal()


        # ---------------- محرك الكارت ----------------
class ReciteDialog(wx.Dialog):
    """اختيار السورة ومدى الآيات قبل التصحيح الاسترشادي للتلاوة.

    ٢.٣.١٧٥: أول وآخر آية بقوا كومبو بوكس زي كومبو السورة بالظبط، لا يوجد أي حقل
    كتابة. وكل الرسائل بقت جوه النافذة نفسها بدل صناديق رسائل منفصلة، عشان
    ما يبقاش فيه صندوق مخفي ماسك البرنامج.
    """

    def __init__(self, parent):
        wx.Dialog.__init__(self, parent, title=t('التصحيح الاسترشادي للتلاوة'), size=(640, 320))
        self.SetName(t('التصحيح الاسترشادي للتلاوة'))
        _rtl(self)
        from alf import quran
        self.surahs = quran.surah_list()
        self.result = None
        logs.info('نافذة التلاوة: فُتحت | عدد السور=%d' % len(self.surahs))

        self.lbl = wx.StaticText(self, pos=(14, 12), size=(600, 26),
        label=t('اختار السورة، وأول آية وآخر آية في التلاوة.'))
        self.set_name(self.lbl, t('اختار السورة، وأول آية وآخر آية في التلاوة.'))
        lb_s = wx.StaticText(self, pos=(14, 50), size=(180, 24), label=t('السورة'))
        self.set_name(lb_s, t('السورة'))
        self.cSurah = wx.Choice(self, pos=(200, 48), size=(400, 28),
        choices=[n for _num, n, _c in self.surahs] or [t('لا يوجد بيانات')])
        wire_combo(self.cSurah)
        self.set_name(self.cSurah, t('السورة'))
        self.cSurah.SetHelpText(t('بالأسهم تختار السورة.'))
        if self.surahs:
            self.cSurah.SetSelection(0)
        self.cSurah.Bind(wx.EVT_CHOICE, self.on_surah)

        lb_a = wx.StaticText(self, pos=(14, 92), size=(180, 24), label=t('من آية'))
        self.set_name(lb_a, t('من آية'))
        self.cFirst = wx.Choice(self, pos=(200, 90), size=(120, 28), choices=['1'])
        wire_combo(self.cFirst)
        self.set_name(self.cFirst, t('من آية'))
        self.cFirst.SetHelpText(t('بالأسهم تختار أول آية.'))
        lb_b = wx.StaticText(self, pos=(340, 92), size=(80, 24), label=t('إلى آية'))
        self.set_name(lb_b, t('إلى آية'))
        self.cLast = wx.Choice(self, pos=(420, 90), size=(180, 28), choices=['1'])
        wire_combo(self.cLast)
        self.set_name(self.cLast, t('إلى آية'))
        self.cLast.SetHelpText(t('بالأسهم تختار آخر آية.'))
        self.cFirst.Bind(wx.EVT_CHOICE, self.on_range)
        self.cLast.Bind(wx.EVT_CHOICE, self.on_range)

        self.hint = wx.StaticText(self, pos=(14, 130), size=(600, 46),
        label=t('عدد آيات السورة: ٧'))
        self.set_name(self.hint, t('عدد آيات السورة'))
        # ٢.٣.٢٠٢: معرّفات مستقلة لكل زر، وربط صريح بالدالة الصح — لا اعتماد
        # على معنى ID_OK/ID_CANCEL ولا على ترتيب الأزرار.
        self.ok = wx.Button(self, id=wx.NewIdRef(), label=t('ابدأ'),
        pos=(14, 200), size=(200, 40))
        self.set_name(self.ok, t('ابدأ'))
        self.cancel = wx.Button(self, id=wx.NewIdRef(), label=t('إلغاء'),
        pos=(230, 200), size=(200, 40))
        self.set_name(self.cancel, t('إلغاء'))
        self.ok.Bind(wx.EVT_BUTTON, lambda e: self.on_ok(e))
        self.cancel.Bind(wx.EVT_BUTTON, lambda e: self.on_cancel(e))
        try:
            self.ok.SetDefault()
        except Exception as e:
            logs.catch(e, 'recite_dlg.default')
        bind_slots(self, [
        ('confirmok', self.ok, lambda: self.on_ok(None)),
        ('confirmcancel', self.cancel, lambda: self.on_cancel(None)),
        ])
        # زر الإغلاق (X) لازم ينهي الحوار بـEndModal، مش Destroy أثناء الحلقة
        # النمطية — ده الذي كان بيسيب البرنامج معلّق بلا استجابة.
        self.Bind(wx.EVT_CLOSE, lambda e: self.on_cancel())
        bind_esc_back(self, self.on_cancel)
        self.on_surah(None)
        try:
            if self.surahs:
                self.cSurah.SetFocus()
            else:
                self.cancel.SetFocus()
        except Exception as e:
            logs.catch(e, 'recite_dlg.focus')

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'recite_dlg.set_name')

    def current(self):
        if not self.surahs:
            return None
        i = self.cSurah.GetSelection()
        if i < 0 or i >= len(self.surahs):
            i = 0
        return self.surahs[i]

    def _set_hint(self, txt):
        try:
            self.hint.SetLabel(txt)
            self.set_name(self.hint, txt)
        except Exception as e:
            logs.catch(e, 'recite_dlg.hint')

    def on_surah(self, evt):
        row = self.current()
        if not row:
            self.ok.Enable(False)
            self._set_hint(t('لا يوجد بيانات سور على الجهاز. نزّل بيانات التصحيح الاسترشادي للتلاوة الأول.'))
            logs.info('نافذة التلاوة: لا توجد بيانات سور، زر البدء معطّل')
            return
        num, name, count = row
        vals = [str(i) for i in range(1, int(count) + 1)]
        try:
            self.cFirst.Set(vals)
            self.cLast.Set(vals)
            self.cFirst.SetSelection(0)
            self.cLast.SetSelection(len(vals) - 1)
        except Exception as e:
            logs.catch(e, 'recite_dlg.on_surah')
        self.ok.Enable(True)
        self._set_range_hint()

    def _picked(self, combo, fallback):
        try:
            i = combo.GetSelection()
            if i < 0:
                return fallback
            return int(combo.GetStringSelection())
        except Exception:
            return fallback

    def _set_range_hint(self):
        row = self.current()
        if not row:
            return
        _num, _name, count = row
        first = self._picked(self.cFirst, 1)
        last = self._picked(self.cLast, int(count))
        self._set_hint(t('من الآية ') + str(first) + ' ' + t('إلى الآية ') + str(last)
        + ' — ' + t('عدد آيات السورة: ') + str(count))

    def on_range(self, evt):
        row = self.current()
        if not row:
            return
        count = int(row[2])
        first = self._picked(self.cFirst, 1)
        last = self._picked(self.cLast, count)
        # آخر آية ما تسبقش أول آية: نعدّل بهدوء بدل صندوق رسالة
        if last < first:
            try:
                self.cLast.SetSelection(first - 1)
            except Exception as e:
                logs.catch(e, 'recite_dlg.on_range')
        self._set_range_hint()

    def on_cancel(self, evt=None):
        logs.info('نافذة التلاوة: إلغاء | الزر=إلغاء | النتيجة=لا يبدأ شيء')
        self.result = None
        try:
            self.EndModal(wx.ID_CANCEL)
        except Exception as e:
            logs.catch(e, 'recite_dlg.cancel')

    def on_ok(self, evt=None):
        try:
            row = self.current()
            if not row:
                self._set_hint(t('لا يوجد بيانات سور على الجهاز. نزّل بيانات التصحيح الاسترشادي للتلاوة الأول.'))
                return
            num, name, count = row
            first = self._picked(self.cFirst, 1)
            last = self._picked(self.cLast, int(count))
            if first < 1 or last < 1 or first > count or last > count:
                first, last = 1, int(count)
            if last < first:
                last = first
            self.result = {'surah': num, 'first': first, 'last': last, 'name': name}
            logs.info('نافذة التلاوة: بدء | السورة=%s | من=%d | إلى=%d'
            % (name, first, last))
            self.EndModal(wx.ID_OK)
        except Exception as e:
            logs.catch(e, 'recite_dlg.on_ok')
            self._set_hint(t('تعذّر بدء التصحيح الاسترشادي للتلاوة: ') + errtext.arabic(e))


class BookOcrDialog(wx.Dialog):
    """تحويل الكتب المصوّرة إلى نص: المصدر، ونطاق الصفحات، والمحرك، وصيغة الحفظ.

    الشاشة دي هي التأكيد نفسه: بعد «ابدأ التحويل» تبدأ العملية على طول،
    والتقدم والإيقاف في شاشة العملية المعتادة.
    """

    def __init__(self, parent, path=''):
        wx.Dialog.__init__(self, parent, title=t('تحويل الكتب المصوّرة إلى نص'),
                           size=(760, 470))
        self.SetName(t('تحويل الكتب المصوّرة إلى نص'))
        _rtl(self)
        self.parent = parent
        self.choice = None
        self.src = ''
        self.total = 0
        try:
            if path and os.path.exists(path):
                self.src = str(path)
        except Exception as e:
            logs.catch(e, 'ocr_dlg.src')

        self.lbl_src = _Label(self, pos=(14, 14), size=(730, 26), label='')
        self.set_name(self.lbl_src, t('المصدر'))

        self.btn_pick = wx.Button(self, label=t('اختر ملف PDF'), pos=(14, 48), size=(356, 46))
        self.set_name(self.btn_pick, t('اختر ملف PDF'))
        self.btn_pick.Bind(wx.EVT_BUTTON, self.on_pick_file)

        self.btn_dir = wx.Button(self, label=t('اختر مجلد صور'), pos=(388, 48), size=(356, 46))
        self.set_name(self.btn_dir, t('اختر مجلد صور'))
        self.btn_dir.Bind(wx.EVT_BUTTON, self.on_pick_dir)

        self.lbl_total = _Label(self, pos=(14, 104), size=(730, 24), label='')
        self.set_name(self.lbl_total, t('عدد الصفحات'))

        self.lbl_from = wx.StaticText(self, pos=(560, 138), size=(184, 24),
                                      label=t('من الصفحة'))
        self.set_name(self.lbl_from, t('من الصفحة'))
        self.txt_from = wx.TextCtrl(self, pos=(470, 136), size=(80, 28), value='')
        self.set_name(self.txt_from, t('من الصفحة'))
        self.lbl_to = wx.StaticText(self, pos=(280, 138), size=(184, 24),
                                    label=t('إلى الصفحة'))
        self.set_name(self.lbl_to, t('إلى الصفحة'))
        self.txt_to = wx.TextCtrl(self, pos=(190, 136), size=(80, 28), value='')
        self.set_name(self.txt_to, t('إلى الصفحة'))

        self.lbl_range_hint = _Label(self, pos=(14, 170), size=(730, 24), label='')
        self.set_name(self.lbl_range_hint, t('نطاق الصفحات'))

        self.lbl_fmt = wx.StaticText(self, pos=(14, 208), size=(200, 24),
                                     label=t('صيغة الحفظ'))
        self.set_name(self.lbl_fmt, t('صيغة الحفظ'))
        self.cmb_fmt = wx.Choice(self, pos=(222, 204), size=(522, 30),
                                 choices=[t('ملف نص واحد'),
                                          t('ملف لكل صفحة'), t('Markdown')])
        self.set_name(self.cmb_fmt, t('صيغة الحفظ'))
        self.cmb_fmt.SetSelection(0)
        wire_combo(self.cmb_fmt)

        self.lbl_hint = _Label(self, pos=(14, 248), size=(730, 44), label='')
        self.set_name(self.lbl_hint, t('ملاحظة'))

        self.btn_go = wx.Button(self, label=t('ابدأ التحويل'), pos=(14, 304), size=(356, 48))
        self.set_name(self.btn_go, t('ابدأ التحويل'))
        self.btn_go.Bind(wx.EVT_BUTTON, self.on_ok)
        try:
            self.btn_go.SetDefault()
        except Exception as e:
            logs.catch(e, 'ocr_dlg.default')

        self.btn_cancel = wx.Button(self, label=t('إلغاء'), pos=(388, 304), size=(356, 48))
        self.set_name(self.btn_cancel, t('إلغاء'))
        self.btn_cancel.Bind(wx.EVT_BUTTON, lambda e: self.Close())

        bind_slots(self, [
            ('ocrpickfile', self.btn_pick, lambda: self.on_pick_file(None)),
            ('ocrpickdir', self.btn_dir, lambda: self.on_pick_dir(None)),
            ('ocrstart', self.btn_go, lambda: self.on_ok(None)),
            ('dlgclose', self.btn_cancel, lambda: self.Close()),
        ])
        self.Bind(wx.EVT_CHAR_HOOK, self._keys)
        self._refresh()

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'ocr_dlg.set_name')

    def _keys(self, evt):
        try:
            if evt.GetKeyCode() == wx.WXK_ESCAPE:
                self.Close()
                return
        except Exception as e:
            logs.catch(e, 'ocr_dlg.keys')
        evt.Skip()

    def _refresh(self):
        from . import bookocr
        if self.src:
            name = os.path.basename(os.path.normpath(self.src))
            self.lbl_src.SetLabel(t('المصدر: ') + name)
            self.set_name(self.lbl_src, t('المصدر: ') + name)
            self.total = bookocr.page_total(self.src)
            if self.total:
                line = t('عدد الصفحات: ') + texts.ar_num(self.total)
                self.lbl_total.SetLabel(line)
                self.set_name(self.lbl_total, line)
            else:
                line = t('تعذّر قراءة عدد الصفحات من هذا الملف.')
                self.lbl_total.SetLabel(line)
                self.set_name(self.lbl_total, line)
        else:
            self.lbl_src.SetLabel(t('المصدر: لم يُختر بعد'))
            self.set_name(self.lbl_src, t('المصدر: لم يُختر بعد'))
            self.lbl_total.SetLabel('')
        hint = t('اترك من وإلى فارغين لتحويل الكتاب كله.')
        self.lbl_range_hint.SetLabel(hint)
        self.set_name(self.lbl_range_hint, hint)
        note = t('الحفظ من شاشة النتيجة بعد انتهاء التحويل، ولا يُكتب أي ملف قبل طلبك.')
        self.lbl_hint.SetLabel(note)
        self.set_name(self.lbl_hint, note)

    def on_pick_file(self, evt=None):
        try:
            with wx.FileDialog(self, t('اختر ملف PDF'), wildcard='PDF (*.pdf)|*.pdf',
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as d:
                if d.ShowModal() != wx.ID_OK:
                    return
                self.src = d.GetPath()
            logs.info('تحويل الكتب: ملف PDF مختار | %s' % os.path.basename(self.src))
            self._refresh()
            self.btn_go.SetFocus()
        except Exception as e:
            logs.catch(e, 'ocr_dlg.pick_file')

    def on_pick_dir(self, evt=None):
        try:
            with wx.DirDialog(self, t('اختر مجلد صور'),
                              style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as d:
                if d.ShowModal() != wx.ID_OK:
                    return
                self.src = d.GetPath()
            logs.info('تحويل الكتب: مجلد صور مختار | %s' % os.path.basename(self.src))
            self._refresh()
            self.btn_go.SetFocus()
        except Exception as e:
            logs.catch(e, 'ocr_dlg.pick_dir')

    def _pages(self):
        from . import bookocr
        a = str(self.txt_from.GetValue() or '').strip()
        b = str(self.txt_to.GetValue() or '').strip()
        if not a and not b:
            return ''
        if a and not a.isdigit():
            return None
        if b and not b.isdigit():
            return None
        if a and b and int(b) < int(a):
            a, b = b, a
        return (a or '') + '-' + (b or '')

    def on_ok(self, evt=None):
        try:
            if not self.src:
                self.lbl_total.SetLabel(t('اختر ملف PDF أو مجلد صور أولًا.'))
                self.btn_pick.SetFocus()
                return
            if not self.total:
                self.lbl_total.SetLabel(t('تعذّر قراءة عدد الصفحات من هذا الملف.'))
                return
            pages = self._pages()
            if pages is None:
                self.lbl_total.SetLabel(t('أرقام الصفحات لا تكون إلا أرقامًا.'))
                self.txt_from.SetFocus()
                return
            fmt = ('txt', 'pages', 'md')[max(0, min(2, self.cmb_fmt.GetSelection()))]
            self.choice = {'path': self.src, 'pages': pages, 'fmt': fmt}
            logs.info('تحويل الكتب: بدء | الملف=%s | الصفحات=%s | الصيغة=%s'
                      % (os.path.basename(self.src), pages or 'الكل', fmt))
            self.EndModal(wx.ID_OK)
        except Exception as e:
            logs.catch(e, 'ocr_dlg.on_ok')
            self.lbl_total.SetLabel(t('تعذّر بدء التحويل: ') + errtext.arabic(e))
