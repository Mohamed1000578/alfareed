"""واجهة البرنامج.

درس: استبدال واسع بلا حدود يأكل ما بعده — تحقّق من الجيران بعد كل تعديل.
(بهذا أُكل قاموس `SHORTCUT_SAY` كاملًا في 2.3.101، فصار كل اختصار بلا إعلان.)
واجهة الفريد: نفس تخطيط النسخة القديمة (WinForms) بالحرف.

الرئيسية: جملة إرشادية، كومبو «العملية»، «نوع العملية»، زر اختيار الملف أو المجلد،
صندوق رابط اليوتيوب، شريط تقدم العملية، وصف أزرار الحفظ والإيقاف
والمعاينة والتقرير (بتظهر وقت الحاجة زي القديم)، وزر مسح النسخة القديمة.
الإعدادات: صيغة الحفظ، مجلد الحفظ، الجودة، ثمانية اختيارات + فتح مجلد الحفظ، اللغة،
النماذج وحذفها، الأصوات وتنزيلها، سرعة الصوت وحدّته، ضبط المستوى، وحفظ/إلغاء في الآخر.
كل عنصر له اسم وصول بنفس الاسم القديم، والاختصار بيتقرا مع كل عنصر على حدة.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import wx

try:
    import wx.adv
except Exception as _e: # لو نسخة wx من غير adv، البرنامج يفتح عادي من غير أيقونة
    wx.adv = None

from . import (bridge, codeupdate, dialogs, download, engine, errtext,
ffmpeg as ff, keys, logs, models, paths, report, settings, texts,
tools, ttsengine, updates, version, win, worker)

# لوحة الإعدادات لازم تكون قابلة للتمرير، وإلا آخر الإعدادات مش بتوصل.
# wx.ScrolledWindow لا يعيد حساب الحجم الافتراضي من أبنائه، بخلاف ScrolledPanel
# الذي يستدعي FitInside في كل Layout فيمحو SetVirtualSize ويعيده إلى حجم العميل.
try:
    _ScrolledPanel = wx.ScrolledWindow
except Exception: # نسخة wx من غير ScrolledWindow: بنرجع للوحة العادية
    _ScrolledPanel = wx.Panel
from .texts import t
from . import a11y, gaps, names, net, tempdirs
from . import ux


APP_TITLE = version.APP_NAME
TMP = 'tmpprocs'
SELECTED = {'path': ''}
STATE = {'phase': ''}


def _acc(name, fallback=0):
    return getattr(wx, name, fallback)


TAB_SET = 0
TAB_MAIN = 1

# نمط «قائمة منسدلة للقراءة فقط»: wx.CB_DROPDOWNLIST مش موجود في wxPython (وقّع البرنامج مرة)،
# فبنجمّع النمطين، وأي اسم مش موجود بيرجع صفر (كومبو عادي) بدل ما الإقلاع يقع.
CB_LIST_ONLY = (getattr(wx, 'CB_DROPDOWN', 0) | getattr(wx, 'CB_READONLY', 0))

# ترتيب كومبو العملية بالحرف، ومفتاح ثابت لكل نوع. أي ربط بالمفتاح مش بالرقم،
# عشان لو الترتيب اتغير تاني ما يتلخبطش الاختيار مع الشاشة اللي بتفتح.
SRC_KEYS = ('audio', 'video', 'link', 'folder')



def _safe_destroy(dlg, where):
    """يهدم نافذة مرة واحدة فقط: لو هُدمت سابقًا فلا يفعل شيئًا ولا يكتب شيئًا.

    ٢.٣.١٩٦: سطر «النافذة كانت مقفولة قبل التنظيف» كان يتكتب كل مرة نافذة
    تقفل نفسها، وكان شكله مثل الخطأ. صار مرورًا صامتًا لأنه مسار طبيعي.
    """
    if dlg is None:
        return
    try:
        if dlg.IsBeingDeleted():
            return
    except Exception:
        pass
    try:
        dlg.Destroy()
    except RuntimeError:
        return
    except Exception as e:
        logs.catch(e, where)


def src_key(index):
    """رقم العنصر في كومبو «العملية» -> المفتاح (audio / video / link / folder)."""
    try:
        i = int(index)
    except Exception:
        return SRC_KEYS[0]
    return SRC_KEYS[i] if 0 <= i < len(SRC_KEYS) else SRC_KEYS[0]


def src_index(key):
    """المفتاح -> رقمه في كومبو «العملية»."""
    return SRC_KEYS.index(key) if key in SRC_KEYS else 0


def src_needs_link(key):
    """اليوتيوب مالوش ملف يتختار: يحتاج خانة رابط بس."""
    return key == 'link'


def _rtl(w):
    try:
        w.SetLayoutDirection(wx.Layout_RightToLeft)
    except Exception as e:
        logs.catch(e, 'ui.rtl')


def _skip_focus_types():
    """أنواع ليس بتاخد تركيز (جارد، نص ثابت): تتنطى في التنقل بالتاب."""
    out = []
    for name in ('Gauge', 'StaticText', 'StaticBox', 'StaticLine'):
        cls = getattr(wx, name, None)
        if isinstance(cls, type):
            out.append(cls)
    return tuple(out)


_SKIP_FOCUS = _skip_focus_types()


def _next_index(n, i, back=False):
    """الفهرس التالي في دايرة من n عنصر. i = -1 يعني لا يوجد عنصر مركّز."""
    try:
        n = int(n)
        i = int(i)
    except Exception:
        return -1
    if n <= 0:
        return -1
    return (i - 1) % n if back else (i + 1) % n


def _high_contrast():
    """هل وضع التباين العالي مفعّل في ويندوز؟"""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class _HC(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.UINT), ('dwFlags', wintypes.DWORD),
                        ('lpszDefaultScheme', wintypes.LPWSTR)]

        hc = _HC()
        hc.cbSize = ctypes.sizeof(_HC)
        if not ctypes.windll.user32.SystemParametersInfoW(0x0042, hc.cbSize,
                                                          ctypes.byref(hc), 0):
            return False
        return bool(hc.dwFlags & 0x00000001)
    except Exception as e:
        logs.catch(e, 'ui.high_contrast')
        return False


def apply_appearance(app=None):
    """يطبّق المظهر: الوضع الليلي افتراضيًا، والنهاري إذا اختاره المستخدم.

    الدعم هنا من المكتبة نفسها (wxWidgets 3.3)، فهي ترسم كل العناصر بألوانها
    المتوازنة، ولا نضع لونًا يدويًا على أي عنصر. ووضع التباين العالي في ويندوز
    يبقى هو الحاكم: عند تفعيله نتبع النظام ولا نفرض وضعًا.
    """
    try:
        app = app or wx.GetApp()
        if app is None or not hasattr(app, 'MSWEnableDarkMode'):
            return False
        night = str(settings.get('theme') or 'dark').strip().lower() != 'light'
        hc = _high_contrast()
        if hc:
            mode = app.DarkMode_Auto
        else:
            mode = app.DarkMode_Always if night else app.DarkMode_Never
        ok = bool(app.MSWEnableDarkMode(mode))
        logs.info('المظهر: الوضع=%s | التباين العالي=%s | النتيجة=%s'
                  % ('ليلي' if night else 'نهاري', 'مفعّل' if hc else 'مغلق', ok))
        return ok
    except Exception as e:
        logs.catch(e, 'ui.appearance')
        return False


def _find_focus():
    try:
        return wx.Window.FindFocus()
    except Exception as e:
        logs.catch(e, 'ui.find_focus')
        return None


def _focusable_children(win):
    """العناصر الذي فعلاً تاخد تركيز في نافذة: ظاهرة ومفعّلة ومن نوع بيتنقل له."""
    out = []
    try:
        kids = win.GetChildren()
    except Exception as e:
        logs.catch(e, 'ui.focusable.kids')
        return out
    for w in kids:
        try:
            if (_SKIP_FOCUS and isinstance(w, _SKIP_FOCUS)
            and not getattr(w, 'FORCE_FOCUS', False)):
                continue
            if not w.IsShown() or not w.IsEnabled():
                continue
            if not w.AcceptsFocus():
                continue
            out.append(w)
        except Exception:
            continue
    return out


def _cycle_focus(win, back=False, cur=None):
    """ينقل التركيز للعنصر التالي/السابق الظاهر. بيرجّع True لو اتحرك فعلاً."""
    order = _focusable_children(win)
    if not order:
        return False
    if cur is None:
        cur = _find_focus()
    i = -1
    for j, w in enumerate(order):
        if w is cur:
            i = j
            break
    try:
        order[_next_index(len(order), i, back)].SetFocus()
        return True
    except Exception as e:
        logs.catch(e, 'ui.cycle_focus')
        return False


def _short_say(text):
    """أقصر نص مفيد للإعلان: نسبة، أو مستوى صوت، أو وقت. وإلا فراغ.

    سطر الحالة المركّب («النسبة … — مضى … — الباقي …») ما يُعلنش إطلاقًا.
    """
    s = ' '.join(str(text or '').split())
    if not s:
        return ''
    m = re.search(r'(\d{1,3})\s*[%٪]', s)
    if m:
        return t('النسبة ') + _ar_num(int(m.group(1))) + t(' بالمئة')
    for key in (t('مستوى الصوت '), t('الوقت ')):
        if s.startswith(key):
            return s[:60]
    if len(s) <= 30:
        return s
    return ''


_SPOKEN_TENS = {'value': -1}

_DIGIT_MAP = {'٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4',
'٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9'}


def _reset_pct_announce():
    """يبدأ كل تشغيل من جديد: أول نسبة تُعلن هي ١٠٪."""
    _SPOKEN_TENS['value'] = -1


def _progress_pct(text):
    """النسبة المئوية في نص، أو None. بتقرا الأرقام العربية والإنجليزية."""
    s = ''.join(_DIGIT_MAP.get(ch, ch) for ch in str(text or ''))
    m = re.search(r'(\d{1,3})\s*[%٪]', s)
    if not m:
        return None
    return max(0, min(100, int(m.group(1))))


def _pct_announce_allowed(text):
    """النسبة تُعلن عند العشرات فقط (١٠، ٢٠ … ١٠٠)، وبلا تكرار للنسبة نفسها.

    أي نص مش نسبة يعدّي عادي. النسب بين العشرات ما تُعلنش، والشاشة تتحدث عادي.
    """
    pct = _progress_pct(text)
    if pct is None:
        return True
    tens = (pct // 10) * 10
    if tens <= 0:
        if _SPOKEN_TENS['value'] >= 0:
            return False
        _SPOKEN_TENS['value'] = 0
        return True
    if tens <= _SPOKEN_TENS['value']:
        return False
    _SPOKEN_TENS['value'] = tens
    return True


def _tab_move(win, evt, back=None):
    """تاب داخل نافذة Frame: نجرّب Navigate الأول، ولو مااتحركش ننقل بإيدينا.

    السبب: مربع النص متعدد الأسطر بيبلع Tab، والفريم من غير بانل مش حاوية تنقل.
    """
    try:
        if back is None:
            back = bool(evt.ShiftDown())
    except Exception:
        back = False
    before = _find_focus()
    try:
        win.Navigate(not back)
    except Exception as e:
        logs.catch(e, 'ui.tab.navigate')
    if _find_focus() is before:
        return _cycle_focus(win, back=back, cur=before)
    return True


def _pt(w, size, bold=False):
    try:
        f = w.GetFont()
        f.SetPointSize(size)
        if bold:
            f.SetWeight(wx.FONTWEIGHT_BOLD)
        w.SetFont(f)
    except Exception as e:
        logs.catch(e, 'ui.font')


_AR_DIGITS = '٠١٢٣٤٥٦٧٨٩'


def _ar_num(n):
    """الرقم بأرقام عربية، مثل بقية الواجهة."""
    try:
        return ''.join(_AR_DIGITS[int(c)] for c in str(int(n)))
    except Exception:
        return str(n)


def _ar_unit(n, one, two, few, many):
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n <= 10:
        return '%s %s' % (_ar_num(n), few)
    return '%s %s' % (_ar_num(n), many)


def span_words(secs):
    """مدة بصيغة عربية طبيعية زي ما بنقولها: «٤٥ ثانية»، «دقيقة وخمس ثواني»،
    «ساعة وعشر دقايق». مش صيغة ساعة زي 0:45 اللي القارئ بيقراها وقت."""
    try:
        total = int(round(float(secs or 0)))
    except Exception:
        total = 0
    if total <= 0:
        return 'صفر ثانية'
    h, rem = divmod(total, 3600)
    m, sec = divmod(rem, 60)
    parts = []
    if h:
        parts.append(_ar_unit(h, 'ساعة', 'ساعتين', 'ساعات', 'ساعة'))
    if m:
        parts.append(_ar_unit(m, 'دقيقة', 'دقيقتين', 'دقايق', 'دقيقة'))
    if sec:
        parts.append(_ar_unit(sec, 'ثانية', 'ثانيتين', 'ثواني', 'ثانية'))
    out = parts[0]
    for x in parts[1:]:
        out += ' و' + x
    return out


_WORD_NUMS = [
('خمسة وعشرين', 25), ('خمسة عشر', 15), ('عشرين', 20), ('ثلاثين', 30),
('أربعين', 40), ('خمسين', 50), ('ستين', 60),
('واحد', 1), ('واحدة', 1), ('اثنين', 2), ('اثنتين', 2), ('ثلاثة', 3), ('ثلاث', 3),
('أربعة', 4), ('أربع', 4), ('خمسة', 5), ('خمس', 5), ('ستة', 6), ('ست', 6),
('سبعة', 7), ('سبع', 7), ('ثمانية', 8), ('ثماني', 8), ('تسعة', 9), ('تسع', 9),
('عشرة', 10), ('عشر', 10),
]


def _opacity(win, alpha):
    """شفافية النافذة بدل الإخفاء: 0 مخفية تمامًا، 255 ظاهرة.

    القديم كان بيعمل كده بالحرف: ممنوع Hide وقت السؤال أو شاشة العملية،
    لأن إخفاء الرئيسية بينهي حلقة ShowDialog ويقفل البرنامج.
    """
    if win is None:
        return False
    try:
        if win.IsBeingDeleted():
            return False
    except Exception:
        pass
    try:
    # SetTransparent هي الموجودة على النوافذ العليا في wxPython
        win.SetTransparent(int(alpha))
        return True
    except Exception as e:
        logs.catch(e, 'ui.opacity.transparent')
    return False


def _combo_items(combo, items):
    """تعبئة كومبو بقائمة عناصر: Clear ثم Append — يعمل مع Choice وComboBox معًا.

    مهم: `wx.ComboBox.Set(x)` تضبط **نص** العنصر لا قائمته، فمن يستخدمها مع
    كومبو للقراءة فقط يجد قائمة بعنصر واحد ويظنها ممتلئة.
    """
    items = [str(x) for x in (items or [])]
    try:
        combo.Clear()
    except Exception as e:
        logs.catch(e, 'ui.combo_items.clear')
    added = 0
    for one in items:
        try:
            combo.Append(one)
            added += 1
        except Exception as e:
            logs.catch(e, 'ui.combo_items.append')
    try:
        count = int(combo.GetCount())
    except Exception:
        count = -1
    if count != len(items):
    # احتياطي أخير: SetItems لو Append ما امتلأتش لأي سبب
        setter = getattr(combo, 'SetItems', None)
        if setter is not None:
            try:
                setter(items)
                count = int(combo.GetCount())
            except Exception as e:
                logs.catch(e, 'ui.combo_items.setitems')
    logs.info('تعبئة قائمة: أُضيف=%d | المطلوب=%d | العدد=%d'
    % (added, len(items), count))
    return count == len(items)

def combo_focus_announce(evt):
    """لما التركيز يوصل أي كومبو: مفيش نطق — القارئ بينطق اسمه والقيمة بنفسه.

    الحدث يمر للقارئ (Skip) عشان هو اللي يعلن العنصر المركَّز مرة واحدة،
    وأي إعلان من البرنامج هنا كان بيطلع تكرارًا (حالة + نطق + MSAA).
    """
    try:
        evt.Skip()
    except Exception:
        pass


def make_combo(parent, pos, size, choices, name='', native=False):
    """يبني كومبو واحد لكل البرنامج: نفس الستايل ونفس التركيز والإعلان.

    كل الكومبوهات بتتبني من هنا، فلا يوجد كومبو بنسخة ثانية ولا سلوك مختلف.
    native=True يبني wx.ComboBox الأصلي (يقرأه قارئ الشاشة بنفسه عند تغيير
    الاختيار)، وهو مطلوب لكومبو البداية والنهاية في لوحة النطاق فقط.
    """
    if native:
        combo = wx.ComboBox(parent, pos=pos, size=size, choices=list(choices or []),
        style=wx.CB_DROPDOWN | wx.CB_READONLY)
    else:
        combo = wx.Choice(parent, pos=pos, size=size, choices=list(choices or []))
    nm = str(name or '')
    try:
        if nm:
            combo.SetName(nm)
        combo.SetHelpText(nm or t('قائمة اختيار. الأسهم تغيّر الاختيار.'))
        combo.Bind(wx.EVT_SET_FOCUS, combo_focus_announce)
    except Exception as e:
        logs.catch(e, 'ui.make_combo')
    return combo


def make_row(parent, y, label_text, choices, name, width=420, height=26, native=False):
    """صف واحد لكل كومبو: عنوان على الشمال والكومبو جنبه على اليمين.

    الشاشة الرئيسية ولوحة النطاق بيستخدموا الدالة دي نفسها، فمفيش صف
    عنوانه فوق الكومبو في مكان وصف عنوانه على الشمال في مكان تاني.
    لو مفيش عنوان، الكومبو بياخد مكانه من أول الصف زي «العملية».
    """
    label = None
    x = 14
    txt = str(label_text or '')
    if txt:
        label = wx.StaticText(parent, pos=(14, y), size=(110, height), label=txt)
        try:
            label.SetName(txt)
        except Exception as e:
            logs.catch(e, 'ui.make_row.name')
        x = 14 + 110 + 4
    combo = make_combo(parent, (x, y), (width, height), choices, name=name,
    native=native)
    return label, combo


def download_progress_text(done_mb, total_mb, spent, pct, left, label):
    """نص تقدّم واحد لكل التنزيلات: النسبة، الحجم من الإجمالي، المنقضي، المتبقي."""
    txt = t(label) + _ar_num(int(pct)) + '٪'
    if total_mb > 0:
        txt += (t(' — ') + ('%.1f' % done_mb) + t(' من ') + ('%.1f' % total_mb)
        + t(' ميجابايت'))
    txt += t(' — مضى ') + span_words(int(spent))
    if left is not None:
        txt += t(' — الوقت المتبقي: ') + span_words(int(round(left)))
        # السرعة: رقم يسمعه المستخدم ويحكم بيه على التنزيل
    if spent > 1.0 and done_mb > 0:
        txt += t(' — السرعة: ') + ('%.1f' % (done_mb / spent)) + t(' ميجابايت في الثانية')
    return txt


AUDIO_EXTS = ('.wav', '.mp3', '.flac', '.m4a', '.opus', '.aiff')
DOC_EXTS = ('.txt', '.docx', '.pdf', '.csv', '.srt')

# الأدوات اللي شاشة نتيجتها بالشكل الكلاسيكي: صوت، أصل، ناتج + أربعة أزرار.
# فصل التراكات والتفريغ وإزالة الأنفاس والصمت لهم شكلهم الحالي بقرار المستخدم.
# الأدوات اللي نتيجتها نص: زرار الحفظ اسمه حفظ كملف نص في كلها
TEXT_RESULT_TOOLS = ('transcribe', 'recite')

CLASSIC_RESULT_TOOLS = ('fast', 'dereverb', 'dereverb2', 'denoise',
'breath', 'silence', 'convert', 'tts', 'audiobook')

def _path_bytes(path):
    """حجم ملف أو مجلد كامل بالبايت (مجلدات النماذج بتتحذف مرة واحدة)."""
    try:
        if os.path.isdir(path):
            tot = 0
            for root, _dirs, files in os.walk(path):
                for name in files:
                    try:
                        tot += os.path.getsize(os.path.join(root, name))
                    except OSError:
                        pass
            return tot
        return os.path.getsize(path)
    except OSError:
        return 0


KIND_LABELS = {'vocals': 'صوت', 'music': 'موسيقى', 'noise': 'الضجيج',
'second': 'الناتج الثاني', 'original': 'الأصل', 'text': 'النص',
'drums': 'طبول', 'bass': 'باص', 'guitar': 'جيتار',
'piano': 'بيانو', 'other': 'بقية الآلات', '': 'ناتج'}

# أسماء العرض على الشاشة (بـال التعريف) — لا تُستخدم في أسماء الملفات المحفوظة
KIND_DISPLAY = {'vocals': 'الصوت', 'music': 'الموسيقى', 'noise': 'الضجيج',
'second': 'الناتج الثاني', 'original': 'الأصل', 'text': 'النص',
'drums': 'الطبول', 'bass': 'الباص', 'guitar': 'الجيتار',
'piano': 'البيانو', 'other': 'بقية الآلات', '': 'ناتج'}


def _bare_word(word):
    """الكلمة بلا «ال» التعريف، لكي تُحسب «ضجيج» و«الضجيج» لاحقة واحدة."""
    w = str(word or '').strip()
    if w.startswith('ال') and len(w) > 3:
        w = w[2:]
    return w


def _strip_kind_tail(base):
    """يشيل لاحقة نوع الناتج من آخر الاسم، أي لاحقة معروفة ولو كانت القديمة.

    لازمة لكي لا يصير «X - بدون صوت.wav» اسمه «X - بدون صوت - موسيقى.wav»
    بعد تغيير اسم الناتج، ولكي لا يصير «X - ضجيج.wav» اسمه
    «X - ضجيج - الضجيج.wav». تُشال لاحقة واحدة فقط، من آخر الاسم.
    """
    base = str(base or '')
    known = set(_bare_word(v) for v in KIND_LABELS.values())
    known.update(['بدون صوت', 'أنفاس', 'تردد', 'صدى', 'ضجيج', 'نص', 'تقرير',
    'موسيقى'])
    if ' - ' in base:
        head, tail = base.rsplit(' - ', 1)
        if _bare_word(tail) in known and head.strip():
            return head.strip()
    return base


def kind_label(key, tool_key=None):
    """نوع الناتج بالعربي كما يُستخدم في اسم الملف المحفوظ (بلا «ال»)."""
    key = key or ''
    if key == 'second' and tool_key:
        lab = TOOL_SECOND_LABEL.get(tool_key)
        if lab:
            return t(lab)
    return t(KIND_LABELS.get(key, 'ناتج'))


def kind_display(key, tool_key=None):
    """اسم الناتج كما يُقرأ على الشاشة: «الصوت»، «الصدى»، «الأصل»."""
    key = key or ''
    if key == 'second' and tool_key:
        lab = TOOL_SECOND_DISPLAY.get(tool_key)
        if lab:
            return t(lab)
    return t(KIND_DISPLAY.get(key, 'ناتج'))


    # اسم الناتج الثاني لكل أداة — لا أداة تورّث اسم أداة أخرى
TOOL_SECOND_LABEL = {
'fast': 'موسيقى',
'dereverb': 'صدى',
'dereverb2': 'تردد',
'breath': 'أنفاس',
'denoise': 'ضجيج',
'silence': 'صوت بدون صمت',
'transcribe': '',
}

# اسم ناتج الأداة على الشاشة (بـال)، وأسماء الملفات تفضل من TOOL_SECOND_LABEL
TOOL_SECOND_DISPLAY = {
'fast': 'الموسيقى',
'dereverb': 'الصدى',
'dereverb2': 'التردد',
'breath': 'الأنفاس',
'denoise': 'الضجيج',
'silence': 'الصوت بدون صمت',
}


TOOL_STEM_KEYS = {
'fast': ('vocals', 'music'),
'dereverb': ('vocals', 'second'),
'breath': ('vocals', 'second'),
'dereverb2': ('vocals', 'second'),
'denoise': ('vocals', 'noise'),
'silence': ('second',),
'stems6': ('vocals', 'drums', 'bass', 'guitar', 'piano', 'other'),
'convert': ('vocals',),
'tts': ('vocals',),
'audiobook': ('vocals',),
'transcribe': ('text',),
}


# ثوابت ويندوز لحيلة التركيز الأمامي (وحدة، لا صف: تُستخدم داخل دوال الاختبار أيضًا)
SW_RESTORE = 9
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_FLAGS = 0x0043 # NOSIZE | NOMOVE | SHOWWINDOW
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
SPI_GETFOREGROUNDLOCKTIMEOUT = 0x2000
SPI_SETFOREGROUNDLOCKTIMEOUT = 0x2001
ASFW_ANY = -1



def inbox_fresh(items, seen, limit=100):
    """يعيد العناصر الجديدة فقط وبصماتها المحدَّثة، فلا يتكرر إعلان شيء.

    seen قائمة بصمات ما عُرض سابقًا، ويُبقي آخر limit بصمة فقط.
    """
    out = []
    keys = [str(x) for x in (seen or [])]
    for one in (items or []):
        key = inbox_key(one)
        if not key or key in keys:
            continue
        out.append(one)
        keys.append(key)
    return out, keys[-limit:]


def inbox_key(text):
    """بصمة قصيرة لنص الإشعار، لمعرفة ما عُرض سابقًا."""
    try:
        import hashlib
        body = ' '.join(str(text or '').split())
        return hashlib.sha1(body.encode('utf-8')).hexdigest()[:16]
    except Exception:
        return ''


def _abort_quit(frame):
    """تراجع المستخدم عن الإغلاق: كل علامات الخروج تعود كما كانت."""
    frame._quit_requested = False
    frame._quitting = False


def _cleanup_before_exit(frame):
    """التنظيف وقتل العمليات الفرعية: مرة واحدة، وبعد تأكيد الإغلاق بس."""
    if getattr(frame, '_cleanup_done', False):
        return
    frame._cleanup_done = True
    try:
        names = frame._visible_button_names()
        logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
        % ('قبل الخروج مباشرة', '، '.join(names) if names else ''))
    except Exception as e:
        logs.catch(e, 'ui.close.final_log')

    def _kids():
        n = win.kill_children()
        logs.info('إغلاق البرنامج: أُغلقت %d عملية فرعية، والباقي %s'
        % (n, win.children_alive() or 'لا يوجد'))

    steps = ((lambda: tempdirs.cleanup('إغلاق البرنامج'), 'ui.close.temps'),
    (lambda: a11y.cancel_timers(), 'ui.close.a11y.timers'),
    (lambda: a11y.release(), 'ui.close.a11y'),
    (_kids, 'ui.close.children'))
    for fn, where in steps:
        try:
            fn()
        except Exception as e:
            logs.catch(e, where)

def _ensure_exit():
    """يضمن إن العملية تخرج فعلًا بعد تدمير النافذة الرئيسية."""
    try:
        wx.CallAfter(lambda: wx.GetApp().ExitMainLoop())
    except Exception as e:
        logs.catch(e, 'ui.close.exit_after')



        # علامات في رسالة الفشل معناها إن السبب نموذج ناقص، مش خطأ في الصوت نفسه
_MODEL_FAIL_HINTS = ('ناقصة بعد الفك', 'غير مكتمل على الجهاز',
'ملفات النموذج غير موجودة', 'أعد تنزيل النموذج')


def _model_reason(text):
    """رسالة الفشل سببها نموذج ناقص؟ (علامات ثابتة من رسائلنا نحن)"""
    return any(h in str(text or '') for h in _MODEL_FAIL_HINTS)


class _AskDialog(wx.Dialog):
    """سؤال بزرّين، مرسوم بالبرنامج نفسه بدل صندوق رسائل ويندوز الأصلي.

    صندوق الرسائل الأصلي (wx.MessageDialog) مع الوضع الليلي كان بيقفل البرنامج
    بانهيار أصلي عند المستخدمين اللي نماذجهم مش على الجهاز، لأن سؤال التنزيل
    أول حاجة تظهرلهم. النافذة دي من عندنا: قارئ الشاشة بيقرا نصها، والزرارين
    واضحين، ومفيش أي اعتماد على صندوق ويندوز.
    """

    def __init__(self, parent, title, text, yes_label, no_label):
        wx.Dialog.__init__(self, parent, title=title)
        box = wx.BoxSizer(wx.VERTICAL)
        self.lbl_text = wx.StaticText(self, label=text)
        try:
            self.lbl_text.Wrap(560)
        except Exception:
            pass
        box.Add(self.lbl_text, 0, wx.ALL, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_yes = wx.Button(self, wx.ID_OK, yes_label)
        self.btn_no = wx.Button(self, wx.ID_CANCEL, no_label)
        row.Add(self.btn_yes, 0, wx.RIGHT, 10)
        row.Add(self.btn_no, 0)
        box.Add(row, 0, wx.ALIGN_CENTER | wx.ALL, 12)
        self.SetSizerAndFit(box)
        self.CentreOnScreen()
        try:
            self.btn_yes.SetDefault()
            self.btn_yes.SetFocus()
        except Exception:
            pass


class MainFrame(wx.Frame):
    _focus_done = False
    _front_done = False

    def _mark(self, name):
        """توقيت مرحلة من الإقلاع: يطبع فقط ما يستغرق وقتًا محسوسًا."""
        try:
            now = time.time()
            prev = getattr(self, '_tprev', now)
            self._tprev = now
            step = now - prev
            marks = getattr(self, '_marks', None)
            if marks is None:
                marks = []
                self._marks = marks
            marks.append((name, step))
            if step >= 0.2:
                logs.info('إقلاع: %s=%.2f ثانية' % (name, step))
            return step
        except Exception as e:
            logs.catch(e, 'ui.mark')
            return 0.0

    def __init__(self):
        wx.Frame.__init__(self, None, title='%s %s' % (APP_TITLE, version.APP_VERSION),
        size=(760, 560))
        self.SetName(APP_TITLE)
        self.SetClientSize((760, 560))
        self._tprev = time.time()
        self._marks = []
        self._mark('بداية')
        self.K = keys.load()
        self._mark('keys')
        try:
            pass
        except Exception as e:
            logs.catch(e, 'ui.logs_prune')
        self.job = None
        self.dl = None
        self.pv = None
        self.pending = None
        self.pending_pick = False
        self.pv_pending = None
        self.last_pct = -1
        self.last_spoken = -1
        self.res_files = []
        self.res_saved = False
        self.last_log_ts = 0.0
        self.started_at = 0.0
        self.last_update_info = {}
        self.recite_choice = None
        self.clip_seconds = 0.0
        self.range_choice = (None, None)
        # حالة النطاق الحقيقية (ثوانٍ): مصدر الحقيقة عند البدء، بدل نص الكومبو
        self.proc_win = None
        self.overlay = None
        self.tray = None
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.beep_timer = wx.Timer(self)
        # ١.٢.١٥: مؤقت طلب الإظهار من نسخة تانية (اختصار سطح المكتب والبرنامج شغال)
        self.show_timer = wx.Timer(self)
        try:
            self.Bind(wx.EVT_TIMER, self.on_show_request, self.show_timer)
            self.show_timer.Start(400)
        except Exception as e:
            logs.catch(e, 'ui.show_timer')
        self.Bind(wx.EVT_TIMER, self.on_beep, self.beep_timer)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._shown_once = False
        self.Bind(wx.EVT_SHOW, self.on_show)
        self._ready_said = False
        self._build()
        self._mark('build')
        self._apply_settings()
        self._mark('settings')
        # العامل الدائم: بيحمّل مكتبات المحرك مرة واحدة في الخلفية، فكل عملية
        # في الجلسة دي تبدأ بسرعة. لو فشل، التشغيل بيرجع لعامل عادي.
        engine.host_start()
        self._mark('host')
        try:
            marks = getattr(self, '_marks', [])
            slow = max(marks, key=lambda m: m[1]) if marks else ('?', 0.0)
            logs.info('بناء الواجهة: %s | أبطأ=%s (%.2f) | الإجمالي=%.2f'
            % (' | '.join('%s=%.2f' % (n, d) for n, d in marks),
            slow[0], slow[1], sum(d for _, d in marks)))
        except Exception as e:
            logs.catch(e, 'ui.build_summary')
        self._startup_checks()
        logs.info('الواجهة فتحت')

    def on_right_click(self, evt=None):
        """كليك يمين بيرجع للشاشة الرئيسية مثل ما طلب المستخدم."""
        try:
            self.notebook.SetSelection(TAB_MAIN)
        except Exception as e:
            logs.catch(e, 'ui.right_click')

    def _keep_hidden(self):
        """وقت السؤال: الشاشة الرئيسية تفضل مخفية مهما حصل، وترجع بعد القرار."""
        try:
            if getattr(self, '_modal_open', False) and self.IsShown():
                _opacity(self, 0)
                if not getattr(self, '_keep_logged', False):
                    self._keep_logged = True
                    logs.info('أُعيد جعل الشاشة الرئيسية شفافة وقت السؤال')
        except Exception as e:
            logs.catch(e, 'ui.keep_hidden')

    def _a11y_status(self, text):
        """سطر الحالة لمكتبة قارئ الشاشة: يظهر ولا يُقاطع، بلا نافذة ولا إعلان."""
        def show():
            try:
                self.lSel.SetLabel(text)
                self.set_name(self.lSel, text)
                self.lSel.Show()
                self.pg_main.Layout()
            except Exception as e:
                logs.catch(e, 'ui.a11y_status')
        try:
            wx.CallAfter(show)
        except Exception as e:
            logs.catch(e, 'ui.a11y_status.call')

    def _fg_state(self, u32, tag):
        """يسجّل مين واخد التركيز فعلًا: المقبض، العملية، العنوان، والعنصر المركَّز."""
        try:
            import ctypes
            fg = int(u32.GetForegroundWindow() or 0)
            pid = ctypes.c_ulong(0)
            tid = int(u32.GetWindowThreadProcessId(fg, ctypes.byref(pid)) or 0) if fg else 0
            buf = ctypes.create_unicode_buffer(256)
            title = ''
            if fg:
                try:
                    u32.GetWindowTextW(fg, buf, 256)
                    title = buf.value
                except Exception:
                    title = ''
            focus = 0
            try:
                focus = int(u32.GetFocus() or 0)
            except Exception:
                focus = 0
            logs.info('التركيز الأمامي [%s]: الأمامية=%s | العملية=%s | الخيط=%s | العنوان=%s | '
            'العنصر المركَّز=%s'
            % (tag, fg, pid.value if fg else 0, tid, title[:40] or '—', focus))
            return {'fg': fg, 'pid': pid.value if fg else 0, 'tid': tid,
            'title': title, 'focus': focus}
        except Exception as e:
            logs.catch(e, 'ui.fg_state')
            return {'fg': 0, 'pid': 0, 'tid': 0, 'title': '', 'focus': 0}

    def _force_foreground(self):
        """يأخذ التركيز الأمامي من ويندوز بكل الطرق المعروفة، خطوة بخطوة وبسجل لكل خطوة.

        `Raise()` و`SetFocus` لا يكفيان: ويندوز لا يمنح لوحة المفاتيح لنافذة غير نشطة،
        و`SetForegroundWindow` تفشل بلا إذن. الترتيب: استعادة، ثم أعلى، ثم ليس أعلى،
        ثم ضغطة Alt ورفعها (تفكّ قفل التركيز)، ثم `SetForegroundWindow`، ثم ربط خيط
        الإدخال، ثم `SwitchToThisWindow`، وأخيرًا تصفير مهلة قفل التركيز وإرجاعها.
        """
        info = {'ok': False, 'before': 0, 'after': 0, 'steps': []}
        try:
            import ctypes
            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            hwnd = int(self.GetHandle())

            def step(name, fn):
                try:
                    got = fn()
                    info['steps'].append((name, bool(got)))
                    logs.info('التركيز الأمامي: %s | النتيجة=%s' % (name, got))
                    return got
                except Exception as e:
                    info['steps'].append((name, False))
                    logs.catch(e, 'ui.fg.' + name)
                    return False

            _fs = getattr(self, '_fg_state', None)
            before = _fs(u32, 'قبل') if _fs else {'fg': 0}
            info['before'] = before['fg']

            # ٠) إذن صريح للعملية الحالية
            step('AllowSetForegroundWindow', lambda: u32.AllowSetForegroundWindow(ASFW_ANY))
            # ١) استعادة النافذة إن كانت مصغّرة أو مخفية
            step('ShowWindow(SW_RESTORE)', lambda: u32.ShowWindow(hwnd, SW_RESTORE))
            # ٢) أعلى نافذة، ثم ليس أعلى: يخرجها من الخلف بلا أن تبقى دائمًا فوق
            step('SetWindowPos(TOPMOST)',
            lambda: u32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS))
            step('SetWindowPos(NOTOPMOST)',
            lambda: u32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_FLAGS))
            # ٣) لا ضغطات مفاتيح: ضغطة Alt وحدها كانت تفتح شريط القوائم عند المستخدم.
            # النافذة أمامية بلا هذا (مطابقة=True)، فلا حاجة لأي مفتاح.
            # ٤) المحاولة المباشرة
            step('SetForegroundWindow', lambda: u32.SetForegroundWindow(hwnd))
            # ٥) ربط خيط الإدخال بخيط النافذة الأمامية ثم الرفع والتركيز
            fg = int(u32.GetForegroundWindow() or 0)
            fg_tid = int(u32.GetWindowThreadProcessId(fg, None) or 0) if fg else 0
            my_tid = int(k32.GetCurrentThreadId() or 0)
            attached = False
            if fg_tid and my_tid and fg_tid != my_tid:
                attached = step('AttachThreadInput',
                lambda: u32.AttachThreadInput(my_tid, fg_tid, True))
            step('BringWindowToTop', lambda: u32.BringWindowToTop(hwnd))
            step('SetForegroundWindow(بعد الربط)', lambda: u32.SetForegroundWindow(hwnd))
            if attached:
                step('AttachThreadInput(فكّ)',
                lambda: u32.AttachThreadInput(my_tid, fg_tid, False))
                # ٦) البديل غير الموثّق لكنه فعّال
            step('SwitchToThisWindow', lambda: u32.SwitchToThisWindow(hwnd, True))
            # ٧) الحل الجذري: تصفير مهلة قفل التركيز لحظيًا وإرجاعها فورًا
            try:
                val = ctypes.c_ulong(0)
                ok_get = u32.SystemParametersInfoW(SPI_GETFOREGROUNDLOCKTIMEOUT, 0,
                ctypes.byref(val), 0)
                logs.info('التركيز الأمامي: مهلة قفل التركيز قبل=%s | قرأها=%s'
                % (val.value, ok_get))
                if ok_get:
                    old_val = ctypes.c_ulong(val.value)
                    zero = ctypes.c_ulong(0)
                    u32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0,
                    ctypes.byref(zero), 0x0003)
                    step('SetForegroundWindow(بعد تصفير المهلة)',
                    lambda: u32.SetForegroundWindow(hwnd))
                    u32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0,
                    ctypes.byref(old_val), 0x0003)
                    logs.info('التركيز الأمامي: أُعيدت مهلة قفل التركيز=%s' % old_val.value)
            except Exception as e:
                logs.catch(e, 'ui.fg.locktimeout')

            after = _fs(u32, 'بعد') if _fs else {'fg': 0}
            info['after'] = after['fg']
            info['ok'] = bool(hwnd and after['fg'] == hwnd)
            logs.info('النافذة الأمامية: مطابقة=%s | قبل=%s | بعد=%s | أنا=%s '
            '(المطابقة وحدها ليست نجاحًا: النجاح أن يأخذ طفل التركيز)'
            % (info['ok'], info['before'], info['after'], hwnd))
        except Exception as e:
            logs.catch(e, 'ui.force_foreground')
        return info

    def _focus_candidates(self):
        """أهداف التركيز المحتملة بالترتيب: التبويبات، ثم عناصر الرئيسية."""
        out = []
        for attr, label in (('notebook', t('التبويبات')), ('btnGo', t('بدء')),
        ('cMode', t('نوع العملية')), ('btnPreview', t('سماع')),
        ('btnSaveAs', t('حفظ'))):
            w = getattr(self, attr, None)
            if w is not None:
                out.append((attr, w, label))
        return out

    def _target_handle(self, w):
        try:
            return int(w.GetHandle())
        except Exception:
            return 0

    def _is_child_of_frame(self, w):
        """هل العنصر ابن حقيقي للإطار؟ (IsChild من ويندوز). ترجّع (bool, known)."""
        def _h(win):
            try:
                return int(win.GetHandle())
            except Exception:
                return 0

        _th = getattr(self, '_target_handle', None)
        hwnd = _th(self) if _th else _h(self)
        th = _th(w) if _th else _h(w)
        if not th or th == hwnd:
            return False, True
        try:
            import ctypes
            u32 = ctypes.windll.user32
            return bool(u32.IsChild(hwnd, th)), True
        except Exception:
        # بلا ويندوز (فحص): نكتفي بأنه عنصر غير الإطار
            return True, False

    def _focus_first(self, why='بداية', tries=0):
        """يسلّم التركيز لطفل حقيقي داخل النافذة — بنفس دالة الاختصار، وبلا احتياط للإطار.

        سبب العطل الذي أثبته السجل: الهدف كان الإطار نفسه (`العنصر=الإطار` و`IsChild=False`)،
        فكل `SetFocus` تذهب إلى الإطار. فلا احتياط للإطار أبدًا: إما هدف ابن حقيقي،
        أو تأجيل، أو تسجيل فشل صريح.
        """
        try:
            if getattr(self, '_modal_open', False):
                logs.info('التركيز الأولي: مؤجَّل (%s) — توجد نافذة مفتوحة' % why)
                return None
            if tries == 0 and getattr(self, '_focus_done', False):
                logs.info('تسليم التركيز: تم مسبقًا — تم التجاهل | المصدر=%s' % why)
                return None
                # لو النافذة أمامية والطفل واخد التركيز: ممنوع نلمس أي حاجة
            try:
                import ctypes as _ct
                _u32 = _ct.windll.user32
                _hw = int(self.GetHandle())
                _fg = int(_u32.GetForegroundWindow() or 0)
                _fo = int(_u32.GetFocus() or 0)
                if _fg == _hw and _fo and _fo != _hw:
                    logs.info('تسليم التركيز: النافذة أمامية والطفل %s يملك التركيز — لا شيء مطلوب | '
                    'المصدر=%s' % (_fo, why))
                    self._focus_done = True
                    return None
            except Exception as e:
                logs.catch(e, 'ui.focus_first.already')
            _th = getattr(self, '_target_handle', None)
            hwnd = _th(self) if _th else 0
            target = None
            name = ''
            _cands = getattr(self, '_focus_candidates', None)
            if _cands is not None:
                pairs = _cands()
            else:
                pairs = [(a, getattr(self, a, None), l)
                for a, l in (('notebook', t('التبويبات')), ('btnGo', t('بدء')),
                ('cMode', t('نوع العملية')), ('btnPreview', t('سماع')),
                ('btnSaveAs', t('حفظ'))) if getattr(self, a, None) is not None]
            for attr, w, label in pairs:
                _ic = getattr(self, '_is_child_of_frame', None)
                ok_child, known = _ic(w) if _ic else (True, False)
                if not ok_child:
                    logs.info('هدف مرفوض: ليس ابنًا للإطار | العنصر=%s | المقبض=%s | الإطار=%s'
                    % (label, (_th(w) if _th else 0), hwnd))
                    continue
                try:
                    usable = bool(w.IsShown() and w.IsEnabled() and w.CanFocus())
                except Exception:
                    usable = True
                if not usable:
                    logs.info('هدف مرفوض: غير ظاهر أو غير متاح | العنصر=%s | المقبض=%s'
                    % (label, (_th(w) if _th else 0)))
                    continue
                target, name = w, label
                break
            if target is None:
                if tries < 6:
                    logs.info('التركيز الأولي: تأجيل (%s) — لا هدف سليم بعد (%d)' % (why, tries + 1))
                    wx.CallLater(300, lambda: self._focus_first(why, tries + 1))
                else:
                    logs.info('التركيز الأولي: فشل — لا هدف سليم بعد %d محاولات' % tries)
                return None
            try:
                self.Raise()
            except Exception:
                pass
            _ff = getattr(self, '_force_foreground', None)
            fg = _ff() if _ff else {}
            if not (fg or {}).get('ok'):
                try:
                    win.force_foreground(self)
                except Exception as e:
                    logs.catch(e, 'ui.focus_first.second')
                    # طريقة واحدة فقط: نفس دالة الاختصار التي تنتج تركيز على كومبو: العملية
            _ho = getattr(self, '_hand_over_focus', None)
            if _ho is not None:
                _ho(target)
            else:
                try:
                    target.SetFocus()
                except Exception as e:
                    logs.catch(e, 'ui.focus_first.set')
            logs.info('تسليم التركيز: الدالة=focus_main | العنصر=%s | المقبض=%s | الإطار=%s | '
            'المصدر=%s' % (name, (_th(target) if _th else 0), hwnd, why))
            self._focus_done = True
            _ck = getattr(self, '_check_child_focus', None)
            if _ck is not None:
                _ck(target, name, why, 0)
            return target
        except Exception as e:
            logs.catch(e, 'ui.focus_first')
            return None

    def _hand_over_focus(self, target):
        """تسليم التركيز بنفس دالة الاختصار (`focus_main`) — لا مسار جديد."""
        try:
            fm = getattr(self, 'focus_main', None)
            if fm is not None:
                fm(target)
            else:
                target.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.hand_over_focus')
            try:
                target.SetFocus()
            except Exception as e2:
                logs.catch(e2, 'ui.hand_over_focus.set')

    def _focus_snapshot(self, u32, target, hwnd):
        """حالة التركيز كاملة: مقبض العنصر، ابنه، ظهوره، GetFocus، وما يراه wx."""
        snap = {'target': 0, 'child': False, 'visible': False, 'focus': 0,
        'wx': 0, 'frame': hwnd, 'fg': 0}
        try:
            snap['fg'] = int(u32.GetForegroundWindow() or 0)
            snap['focus'] = int(u32.GetFocus() or 0)
            snap['target'] = self._target_handle(target)
            if snap['target']:
                snap['child'] = bool(u32.IsChild(hwnd, snap['target']))
                snap['visible'] = bool(u32.IsWindowVisible(snap['target']))
            try:
                cur = wx.Window.FindFocus()
                snap['wx'] = self._target_handle(cur) if cur is not None else 0
            except Exception:
                snap['wx'] = 0
        except Exception as e:
            logs.catch(e, 'ui.focus_snapshot')
        return snap

    def _check_child_focus(self, target, name, why, tries=0):
        """يتأكد أن الطفل أخذ التركيز فعلًا، ويعيد التسليم بنفس الدالة عند اللزوم."""
        delays = (150, 300, 600)

        def check():
            try:
                import ctypes
                u32 = ctypes.windll.user32
                hwnd = self._target_handle(self)
                snap = self._focus_snapshot(u32, target, hwnd)
                ok = bool(snap['focus']) and snap['focus'] != hwnd
                logs.info('تركيز العنصر: العنصر=%s | الدالة=focus_main | مقبضه=%s | IsChild=%s | '
                'مرئي=%s | GetFocus=%s | wxFindFocus=%s | الإطار=%s | أمامي=%s | نجح=%s'
                % (name, snap['target'], snap['child'], snap['visible'],
                snap['focus'], snap['wx'], hwnd, snap['fg'] == hwnd, ok))
                if ok or tries >= len(delays):
                    if not ok:
                        logs.info('تركيز العنصر: فشل نهائي — التركيز على الإطار لا على طفل')
                    return
                self._hand_over_focus(target)
                delay = delays[tries]
                logs.info('تركيز العنصر: إعادة التسليم بـfocus_main بعد %d مللي (المحاولة %d)'
                % (delay, tries + 2))
                wx.CallLater(delay, lambda: self._check_child_focus(
                target, name, why, tries + 1))
            except Exception as e:
                logs.catch(e, 'ui.check_child_focus')
        try:
            wx.CallAfter(check)
        except Exception as e:
            logs.catch(e, 'ui.check_child_focus.call')

    def _bring_front(self, why='إقلاع', attempt=0):
        """يطالع النافذة قدام أي برنامج آخر عند الإقلاع: العلامة بعد نجاح حقيقي فقط."""

        try:
            if getattr(self, '_modal_open', False) or not self.IsShown():
                logs.info('أحضرت النافذة إلى المقدمة: تأجيل | المصدر=%s' % why)
                win.retry_later(why, attempt, self._bring_front)
                return
            if getattr(self, '_front_done', False):
                logs.info('أحضرت النافذة إلى المقدمة: تم مسبقًا — تم التجاهل | المصدر=%s' % why)
                return
            try:
                import ctypes as _ct
                if int(_ct.windll.user32.GetForegroundWindow() or 0) == int(self.GetHandle()):
                    self._front_done = True
                    logs.info('أحضرت النافذة إلى المقدمة: هي أمامية بالفعل | المصدر=%s' % why)
                    return
            except Exception as e:
                logs.catch(e, 'ui.bring_front.check')
            if win.bring_front(self, getattr(self, '_force_foreground', None)):
                self._front_done = True
                logs.info('أحضرت النافذة إلى المقدمة: نُفِّذت | المصدر=%s | المحاولة=%d'
                % (why, int(attempt) + 1))
                try:
                    self._focus_first('مقدمة النافذة', 0)
                except Exception as e:
                    logs.catch(e, 'ui.bring_front.focus')
                return
            logs.info('أحضرت النافذة إلى المقدمة: لم تنجح بعد | المصدر=%s | المحاولة=%d'
            % (why, int(attempt) + 1))
            win.retry_later(why, attempt, self._bring_front)
        except Exception as e:
            logs.catch(e, 'ui.bring_front')

    def _esc_while_running(self):
        """Esc وقت الشغل: يسأل: ترجع للشاشة الرئيسية، توقف العملية، ولا تفضل في الشاشة.

        إيقاف العملية لازم يبقى متاح في أي وقت، حتى لو التركيز محبوس أو الشاشة مش مستجيبة.
        """
        try:
            d = wx.MessageDialog(
            self,
            t('فيه عملية قائمة. تحب ترجع للشاشة الرئيسية، ولا توقف العملية؟')
            + '\n' + t('ولو رجعت، ما تنساش تحفظ النتيجة لما تخلص لكي ما تضيعش.'),
            t('فيه عملية قائمة'),
            wx.YES_NO | wx.CANCEL | wx.ICON_INFORMATION)
            self.set_name(d, t('فيه عملية قائمة'))
            try:
                d.SetYesNoCancelLabels(t('إيقاف العملية'), t('رجوع'), t('البقاء في الشاشة'))
            except Exception as e:
                logs.catch(e, 'ui.esc.labels')
            ans = d.ShowModal()
            d.Destroy()
            if ans == wx.ID_YES:
                self.on_stop()
                return
            if ans != wx.ID_NO:
                return
            self._back_from_proc()
        except Exception as e:
            logs.catch(e, 'ui.esc_while_running')

    def _back_from_proc(self):
        """رجوع من شاشة العملية للشاشة الرئيسية، والعملية مكملة في الخلفية."""
        try:
            panel = getattr(self, 'proc_win', None)
            # المرجع يتفضّى قبل التدمير، والتدمير فعلي: مفيش لوحة مخفية عالقة
            self.proc_win = None
            if getattr(self, 'overlay', None) is panel:
                self.overlay = None
            if panel is not None:
                self._destroy_panel(panel)
            self.notebook.Show(True)
            self.notebook.Layout()
            self.notebook.SetSelection(TAB_MAIN)
            if not self.IsShown():
                self.Show()
            self.Raise()
            left = sum(1 for attr in ('proc_win', 'result_win', 'overlay')
            if getattr(self, attr, None) is not None)
            logs.info('رجوع: دُمِّرت شاشة العملية=True | المراجع المتبقية=%d' % left)
            # الشغل لسه شغال في الخلفية: زرار الإيقاف بس هو اللي يظهر، لا حفظ ولا معاينة
            try:
                self._show_actions(running=True)
            except Exception as e:
                logs.catch(e, 'ui.back.actions')
            _names = self._visible_button_names()
            logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
            % ('رجوع من شاشة العملية',
            '، '.join(_names) if _names else ''))
            self.announce(t('رجعت للشاشة الرئيسية. العملية لم قائمة.'), focus=True)
        except Exception as e:
            logs.catch(e, 'ui.back_from_proc')

    def on_show(self, evt):
        """صفارة الجاهزية مرة واحدة أول ما النافذة تظهر فعلًا (مثل Add_Shown القديم)."""
        try:
            if not self._shown_once and evt.IsShown():
                self._shown_once = True
                # الصفارة الطويلة بتاعة البرنامج فتح: من طابور صفارات الفتح لو موجود
                hook = getattr(self, 'startup_tone', None)
                if hook is not None:
                    try:
                        hook('ready')
                    except Exception as e:
                        logs.catch(e, 'ui.startup_tone')
                else:
                    win.beep_ready()
                    # مكتبة NVDA تُجهَّز بعد ظهور النافذة فقط، وفي خيط خلفي:
                    # أي فشل فيها لا يمنع الفتح ولا يوقف الواجهة.
                try:
                    a11y.set_status_hook(self._a11y_status)
                except Exception as e:
                    logs.catch(e, 'ui.status_hook')
                try:
                    a11y.warm_up()
                except Exception as e:
                    logs.catch(e, 'ui.a11y.warm_up')
                wx.CallLater(250, self._bring_front, 'إقلاع 250')
                wx.CallLater(260, self._focus_first)
                wx.CallLater(700, self._say_ready)
                wx.CallLater(1600, self._bring_front, 'إقلاع 1600')
                # مرة أخيرة بعد كل الإشعارات المجدولة: أي نافذة أخذت التركيز ترجّعه
                wx.CallLater(1800, self._focus_first)
                # وبعض الأنظمة تتأخر في منح التركيز بعد الإقلاع: محاولتان أخريان
                wx.CallLater(2000, self._focus_first)
                wx.CallLater(5000, self._focus_first)
                # بعد التسطيب المثبت بيفتح البرنامج، وممكن نافذته تاخد التركيز
                # قبل ما المثبت يقفل: محاولات متأخرة تضمن إن نافذة البرنامج قدام
                wx.CallLater(3200, self._bring_front, 'إقلاع 3200')
                wx.CallLater(6000, self._bring_front, 'إقلاع 6000')
        except Exception as e:
            logs.catch(e, 'ui.on_show')
        try:
            evt.Skip()
        except Exception:
            pass

    def k(self, label, slots):
        """الاسم مع اختصاره جنبه، مثل القديم: «حفظ (Ctrl+S)»."""
        out = []
        for s in slots:
            v = self.K.get(s)
            if v:
                out.append(v)
        if not out:
            return t(label)
        return '%s (%s)' % (t(label), '، '.join(out))

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except AttributeError:
        # القوائم مفيهاش SetName، وده طبيعي مش خطأ
            pass
        except Exception as e:
            logs.catch(e, 'ui.set_name')

    def SetStatus(self, text):
        """آخر رسالة بتتحفظ للنَّسخ والسجل. الشاشة الرئيسية لا يوجد فيها مربع حالة.

        السطر يُكتب في السجل مرة واحدة: النص المتكرر بلا تغيير ما بيتكتبش تاني.
        """
        text = str(text)
        changed = text != getattr(self, '_last_status', None)
        self._last_status = text
        if changed:
            logs.info('حالة: ' + text.replace('\n', ' | ')[:400])

    def _combo_label(self, w):
        """اسم الكومبو والقيمة المختارة، لسطر السجل بس (بلا أي نطق)."""
        name = ''
        sel = ''
        try:
            name = str(w.GetName() or '')
        except Exception:
            name = ''
        try:
            sel = str(w.GetStringSelection() or '')
        except Exception:
            sel = ''
        return (name + (' — ' + sel if sel else '')).strip() or '?'

    def _mute_combo_announce(self, w, why='تركيز كومبو'):
        """الكومبو بيتعلن مرة واحدة من قارئ الشاشة نفسه، فأي إعلان زيادة بيتكبّت.

        الكبت بيتسجل بالاسم والسبب، عشان نعرف من السجل إنه اشتغل فعلًا.
        """
        try:
            logs.info('إعلان مكبوت: العنصر=%s | السبب=%s' % (self._combo_label(w), why))
        except Exception as e:
            logs.catch(e, 'ui.mute_combo.log')
        return False

    def _note_focus(self, evt):
        """أي عنصر يأخذ تركيزًا يُسجَّل، ليكون مرجع الإعلان (بلا نطق)."""
        try:
            a11y.note_focus(evt.GetEventObject())
        except Exception as e:
            logs.catch(e, 'ui.note_focus')
        try:
            evt.Skip()
        except Exception:
            pass

    def announce_silent(self, text):
        """تحديث الشاشة وشريط الحالة بلا أي نطق (النطق حصل في مكان تاني)."""
        self._announced = True
        try:
            self.SetStatus(text)
        except Exception as e:
            logs.catch(e, 'ui.silent.status')
        try:
            if getattr(self, '_sb', None) is None:
                self._sb = self.CreateStatusBar()
            self._sb.SetStatusText(str(text))
        except Exception as e:
            logs.catch(e, 'ui.silent.sb')

    def _say_reader(self, text):
        """إعلان للقارئ عبر المسار الوحيد `a11y.say`: نص قصير، وإعلان واحد بلا تكرار.

        أثناء العملية شاشة العملية هي التي تعلن، فلا نعلن من هنا مرة ثانية.
        """
        short = _short_say(text)
        if not short or short == getattr(self, '_said_last', ''):
            return False
        if not _pct_announce_allowed(text):
            return False
        pw = getattr(self, 'proc_win', None)
        try:
            if pw is not None and pw.IsShown():
                return False
        except Exception:
            pass
        self._said_last = short
        try:
            return a11y.say(short, win=self)
        except Exception as e:
            logs.catch(e, 'ui.say_reader')
            return False

    def announce(self, text, focus=False):
        self._announced = True
        self.SetStatus(text)
        self._say_reader(text)
        # شريط الحالة الرفيع في آخر الشاشة: نص يقراه القارئ لو وصله
        try:
            if getattr(self, '_sb', None) is None:
                self._sb = self.CreateStatusBar()
            self._sb.SetStatusText(str(text))
        except Exception as e:
            logs.catch(e, 'ui.announce.sb')
        if getattr(self, 'proc_win', None) is not None and not getattr(self, '_in_proc_say', False):
        # _in_proc_say: إعلان جاي من شاشة العملية نفسها، فلا نرجّعه لها تاني
            try:
                self.proc_win.push(str(text))
            except Exception as e:
                logs.catch(e, 'ui.announce.proc')
        box = getattr(self, 'status', None)
        if box is not None:
            try:
                box.SetValue(str(text))
                box.SetInsertionPointEnd()
            except Exception as e:
                logs.catch(e, 'ui.announce.set')
                # النطق كله عبر `a11y.say` وحدها (انظر `_say_reader`): الشاشة تبقى نص،
                # والقارئ ينطق النص القصير مرة واحدة.
        if focus:
        # أثناء العملية مفيش أي خطف للتركيز: النص بيتكتب وإشعار الوصول بيتبعت،
        # والتركيز بيفضل مكانه عشان التاب يشتغل ومحدش يتحبس في مربع الحالة.
            pw = getattr(self, 'proc_win', None)
            in_proc = False
            try:
                in_proc = pw is not None and pw.IsShown()
            except Exception:
                in_proc = False
            if (not in_proc) and box is not None:
                try:
                    box.SetFocus()
                    box.SetInsertionPointEnd()
                except Exception:
                    pass

    def _build(self):
        self.notebook = wx.Notebook(self)
        self.set_name(self.notebook, self.k('تبويبات البرنامج', ['tabs', 'zoom']))
        self.notebook.SetHelpText(t('تبويب الرئيسية وتبويب الإعدادات. التنقل بالاختصار المذكور.'))
        self.pg_main = wx.Panel(self.notebook)
        # صفحة الإعدادات: حاوية ثابتة، جواها منطقة محتوى قابلة للتمرير رأسيًا،
        # وتحتها شريط ثابت بزرّي حفظ الإعدادات وإلغاء يفضل ظاهرًا مهما كان
        # الارتفاع. الأزرار كانت آخر عنصر في منطقة التمرير فتختفي تحت الشاشة.
        self.pg_set_host = wx.Panel(self.notebook)
        self.pg_set = _ScrolledPanel(self.pg_set_host)
        self.pg_set_bottom = wx.Panel(self.pg_set_host)
        # الترتيب البصري زي القديم: الإعدادات على الشمال والرئيسية على اليمين،
        # والتبويب اللي بيتضاف الأول بيقعد على الشمال.
        self.notebook.AddPage(self.pg_set_host, t('الإعدادات'))
        try:
            _sz = wx.BoxSizer(wx.VERTICAL)
            _sz.Add(self.pg_set, 1, wx.EXPAND)
            _sz.Add(self.pg_set_bottom, 0, wx.EXPAND)
            self.pg_set_host.SetSizer(_sz)
            self.pg_set_bottom.SetMinSize((-1, 52))
        except Exception as e:
            logs.catch(e, 'ui.settings.host_sizer')
        self.notebook.AddPage(self.pg_main, t('الرئيسية'))
        # البرنامج بيفتح على الرئيسية دايمًا، والإعدادات على الشمال
        self.notebook.SetSelection(TAB_MAIN)
        try:
            self.notebook.Bind(wx.EVT_KEY_DOWN, self.on_notebook_key)
        except Exception as e:
            logs.catch(e, 'ui.bind.notebook_keys')
            # آخر عنصر أخذ تركيزًا: مرجع الإعلان لو التركيز على لوحة أو لا شيء
        try:
            self.Bind(wx.EVT_SET_FOCUS, self._note_focus)
        except Exception as e:
            logs.catch(e, 'ui.bind.note_focus')
            # خانة رابط اليوتيوب مقفولة حتى يضغط المستخدم زر أدخل رابط يوتيوب
        self._link_open = False
        self._build_main()
        self._build_settings()
        self._build_menu()
        self._build_accels()
        self._wire_combos()
        # مربع الحالة مبقاش على الشاشة الرئيسية، فمفيش مربع يتفّرغ؛ بنسجّل
        # آخر رسالة للنَّسخ بس.
        self._last_status = ''
        logs.info('الواجهة اتبنت')
        try:
            from .version import APP_VERSION
            logs.progress('البرنامج بدأ | النسخة %s | ملف التقدم: %s'
            % (APP_VERSION, logs.progress_path()))
        except Exception as e:
            logs.catch(e, 'ui.startup.progress_log')

    def _say_ready(self):
        """إعلان قصير عند اكتمال البناء: «الفريد جاهز» — اختبار سماع في ثانيتين."""
        if getattr(self, '_ready_said', False):
            return
        self._ready_said = True
        try:
            a11y.say(t('الفريد جاهز'), win=self)
        except Exception as e:
            logs.catch(e, 'ui.say_ready')

    def _build_main(self):
        p = self.pg_main
        _rtl(p)

        # الأزرار الخمسة الكبيرة: موجودة بنفس أسمائها زي القديم، ومخفية زي آخر نسخة قديمة
        self.btn_start = wx.Button(p, label=self.k('فصل مقطع صوتي كامل', ['start', 'repeat']),
        pos=(14, 44), size=(320, 34))
        self.set_name(self.btn_start, self.k('فصل مقطع صوتي كامل', ['start', 'repeat']))
        _pt(self.btn_start, 15, True)
        self.btn_start.Bind(wx.EVT_BUTTON, lambda e: self.on_start())

        self.btn_video = wx.Button(p, label=self.k('فصل مقطع فيديو كامل', ['srcvideo']),
        pos=(344, 44), size=(320, 34))
        self.set_name(self.btn_video, self.k('فصل مقطع فيديو كامل', ['srcvideo']))
        self.btn_video.Bind(wx.EVT_BUTTON, lambda e: self.on_start(True))

        self.btn_link = wx.Button(p, label=self.k('فصل مقطع من رابط يوتيوب', ['srclink']),
        pos=(446, 84), size=(218, 34))
        self.set_name(self.btn_link, self.k('فصل مقطع من رابط يوتيوب', ['srclink']))
        self.btn_link.Bind(wx.EVT_BUTTON, lambda e: self._open_link_box())

        # الترتيب المطلوب: مقطع صوت، مقطع فيديو، مقطع من رابط يوتيوب، مجلد كامل.
        # لازم يطابق SRC_KEYS بالحرف، والاختبار بيتأكد من ده.
        _lbl_sep, self.cSep = make_row(
        p, 8, '', [self.k('مقطع صوت', ['srcaudio']),
        self.k('مقطع فيديو', ['srcvideo']),
        self.k('مقطع من رابط يوتيوب', ['srclink']),
        self.k('مجلد كامل', ['srcfolder'])],
        name=t('العملية'), width=420, height=26)
        self.set_name(self.cSep, t('العملية'))
        self.cSep.SetHelpText(t('المصدر: مقطع صوت، أو مقطع فيديو، أو مقطع من رابط يوتيوب، '
        'أو مجلد كامل.'))
        self.cSep.SetSelection(0)
        self.cSep.Bind(wx.EVT_CHOICE, self.on_src_change)

        self.lQual, self.cMode = make_row(
        p, 38, t('نوع العملية'), self._tool_labels(),
        name=self.k('نوع العملية', ['modesel']), width=240, height=30)
        self.set_name(self.cMode, self.k('نوع العملية', ['modesel']))
        self.cMode.SetHelpText(t('نوع العملية الذي هيتم تنفيذها.'))
        self.cMode.SetSelection(0)
        self.cMode.Bind(wx.EVT_CHOICE, self.on_tool_change)

        # زرار المصدر بقى من غير اختصار: الاختيار متاح من الكومبو والزرار نفسه،
        # وCtrl+O وCtrl+Shift+O راحوا إرسال التقرير وحفظ باسم.
        self.btnSep = wx.Button(p, label=self.k('اختر ملف', ['pickfile']),
        pos=(446, 6), size=(300, 32))
        self.set_name(self.btnSep, self.k('اختر ملف', ['pickfile']))
        self.btnSep.Bind(wx.EVT_BUTTON, self.on_pick_any)
        # ٢.٣.١٩٧: أداة النص لها زراران: أدخل النص واختر كتاب txt (قرار أبو بدر)
        self.btnBook = wx.Button(p, label=self.k('اختر كتاب txt', []),
        pos=(146, 6), size=(292, 32))
        self.set_name(self.btnBook, self.k('اختر كتاب txt', []))
        self.btnBook.SetHelpText(t('يفتح اختيار كتاب نصي بصيغة txt.'))
        self.btnBook.Bind(wx.EVT_BUTTON, self.on_pick_book)
        self.btnBook.Hide()
        self._sync_src_button()

        # زرار البدء الظاهر: بيبدأ العملية الحالية على المصدر المختار
        self.btnGo = wx.Button(p, label=self.k('بدء', ['start']), pos=(382, 38), size=(332, 32))
        self.set_name(self.btnGo, self.k('بدء', ['start']))
        self.btnGo.SetHelpText(t('يبدأ العملية الحالية على المقطع أو المصدر المختار.'))
        self.btnGo.Bind(wx.EVT_BUTTON, lambda e: self.on_start())
        self.btnGo.Hide()

        # معلومات المقطع المختار: الاسم والحجم والطول والوقت المقدَّر ونوع العملية
        self.lSel = wx.StaticText(p, pos=(14, 72), size=(700, 24), label='')
        self.set_name(self.lSel, t('معلومات المقطع المختار'))
        self.lSel.Hide()

        self.gb_link = wx.StaticBox(p, pos=(14, 300), size=(700, 84),
        label=t('فصل مقطع من رابط يوتيوب'))
        self.set_name(self.gb_link, t('فصل مقطع من رابط يوتيوب'))
        _rtl(self.gb_link)
        self.gbLinkLbl = wx.StaticText(self.gb_link, pos=(14, 12), size=(420, 24),
        label=t('ادخل رابط اليوتيوب هنا'))
        self.set_name(self.gbLinkLbl, t('ادخل رابط اليوتيوب هنا'))
        self.gbLinkBox = wx.TextCtrl(self.gb_link, pos=(14, 40), size=(420, 26))
        self.set_name(self.gbLinkBox, t('رابط اليوتيوب'))
        self.gbLinkBox.SetHelpText(t('الصق رابط يوتيوب هنا. مفتاح Enter يبدأ الفصل.'))
        self.gbLinkBox.Bind(wx.EVT_KEY_DOWN, self.on_link_key)
        self.gbLinkGo = wx.Button(self.gb_link, label=self.k('فصل', ['linkgo']),
        pos=(446, 34), size=(130, 30))
        self.set_name(self.gbLinkGo, self.k('فصل', ['linkgo']))
        self.gbLinkGo.Bind(wx.EVT_BUTTON, lambda e: self.on_link_go())
        self.gbLinkCancel = wx.Button(self.gb_link, label=self.k('إلغاء', ['linkcancel']),
        pos=(586, 34), size=(100, 30))
        self.set_name(self.gbLinkCancel, self.k('إلغاء', ['linkcancel']))
        self.gbLinkCancel.Bind(wx.EVT_BUTTON, lambda e: self.cancel_link())
        self.gb_link.Hide()

        self.cCvV = make_combo(p, (14, 130), (330, 26),
        [t(x['name']) for x in tools.CONVERT_TARGETS if x['kind'] == 'video'],
        name=t('صيغة الفيديو الناتج'))
        self.set_name(self.cCvV, t('صيغة الفيديو الناتج'))
        self.cCvV.SetSelection(0)
        self.cCvV.Bind(wx.EVT_CHOICE, self.on_cv_change)
        self.cCvA = make_combo(p, (352, 130), (330, 26),
        [t(x['name']) for x in tools.CONVERT_TARGETS if x['kind'] == 'audio'],
        name=t('صيغة الصوت الناتج'))
        self.set_name(self.cCvA, t('صيغة الصوت الناتج'))
        self.cCvA.SetSelection(0)
        self.cCvA.Bind(wx.EVT_CHOICE, self.on_cv_change)
        self.cCvV.Hide()
        self.cCvA.Hide()

        self.gauge = wx.Gauge(p, range=100, pos=(14, 160), size=(700, 22))
        self.set_name(self.gauge, t('شريط تقدم العملية'))
        self.gauge.SetHelpText(t('نسبة الإنجاز من ٠ لـ١٠٠.'))

        # مربع الحالة مالوش مكان على الشاشة الرئيسية بقرار المستخدم: مكانه
        # شاشة العملية بس. رسائل الرئيسية بتتحفظ في السجل وتظهر في النوافذ.

        self.btnStop = wx.Button(p, label=self.k('إيقاف العملية', ['stop', 'stopnow']),
        pos=(14, 400), size=(330, 30))
        self.set_name(self.btnStop, self.k('إيقاف العملية', ['stop', 'stopnow']))
        self.btnStop.Bind(wx.EVT_BUTTON, self.on_stop)

        self.btnReport = wx.Button(p, label=self.k('إرسال التقرير للمطور', ['report']),
        pos=(14, 400), size=(200, 30))
        self.set_name(self.btnReport, self.k('إرسال التقرير للمطور', ['report']))
        self.btnReport.Bind(wx.EVT_BUTTON, self.on_report)

        self.btnCopyReport = wx.Button(p, label=self.k('نسخ التقرير إلى الحافظة', ['copyreport']),
        pos=(222, 400), size=(200, 30))
        self.set_name(self.btnCopyReport, self.k('نسخ التقرير إلى الحافظة', ['copyreport']))
        self.btnCopyReport.Bind(wx.EVT_BUTTON, self.on_copy_report)

        self.btnSaveAs = wx.Button(p, label=self.k('حفظ باسم', ['saveas']),
        pos=(430, 400), size=(216, 30))
        self.set_name(self.btnSaveAs, self.k('حفظ باسم', ['saveas']))
        self.btnSaveAs.Bind(wx.EVT_BUTTON, lambda e: self.save_which('all', ask=True))

        self.btnSaveVocals = wx.Button(p, label=self.k('حفظ الصوت', ['save1']),
        pos=(430, 400), size=(104, 30))
        self.set_name(self.btnSaveVocals, self.k('حفظ الصوت', ['save1']))
        self.btnSaveVocals.Bind(wx.EVT_BUTTON, lambda e: self.save_which('vocals'))

        self.btnSaveMusic = wx.Button(p, label=self.k('حفظ الموسيقى', ['save2']),
        pos=(542, 400), size=(104, 30))
        self.set_name(self.btnSaveMusic, self.k('حفظ الموسيقى', ['save2']))
        # حفظ الناتج الثاني: اللاحقة تتغيّر مع الأداة (صدى/أنفاس/ضجيج)، فالمطلوب
        # هو الناتج الثاني نفسه لا مفتاح ثابت اسمه music.
        self.btnSaveMusic.Bind(wx.EVT_BUTTON, lambda e: self.save_which('second'))

        self.btnSaveAll = wx.Button(p, label=self.k('حفظ الكل', ['save3']),
        pos=(654, 400), size=(104, 30))
        self.set_name(self.btnSaveAll, self.k('حفظ الكل', ['save3']))
        self.btnSaveAll.Bind(wx.EVT_BUTTON, lambda e: self.save_which('all'))

        self.btnPreview = wx.Button(p, label=self.k('معاينة', ['preview']),
        pos=(352, 400), size=(312, 30))
        self.set_name(self.btnPreview, self.k('معاينة', ['preview']))
        self.btnPreview.Bind(wx.EVT_BUTTON, self.on_preview)


        for _p in (self.pg_main, self.pg_set):
            _p.Bind(wx.EVT_RIGHT_UP, self.on_right_click)
        self._action_buttons = [self.btnStop, self.btnReport, self.btnCopyReport,
        self.btnSaveAs, self.btnSaveVocals, self.btnSaveMusic,
        self.btnSaveAll, self.btnPreview]
        for w in self._action_buttons:
            w.Hide()
        for w in (self.btn_start, self.btn_video, self.btn_link):
            w.Hide()

    def _fit_settings(self):
        """يضبط تبويب الإعدادات: تمرير رأسي فقط، وكل عنصر جوه عرض اللوحة.

        شريط سرعة الصوت كان عرضه ١٢١٦ وهو أوسع من اللوحة (٧٣٥)، فخلق تمريرًا
        أفقيًا أزحلق كل عناصر التبويب وأخرج حقل مجلد الحفظ بره الشاشة.
        """
        p = getattr(self, 'pg_set', None)
        if p is None:
            return
        try:
            cw = int(p.GetClientSize()[0]) or 735
        except Exception:
            cw = 735
        if cw < 200:
            cw = 735
            # تمرير رأسي فقط. ScrolledWindow مفيهاش SetupScrolling (دي بتاعة
            # ScrolledPanel)، فبنستخدم واجهتها: EnableScrolling + SetScrollRate.
        try:
            p.EnableScrolling(False, True)
            p.SetScrollRate(0, 20)
        except Exception as e:
            logs.error('ضبط الإعدادات فشل عند التمرير: %s' % e)
        wide = 0
        try:
            kids = list(p.GetChildren())
        except Exception as e:
            logs.error('ضبط الإعدادات فشل عند children: %s' % e)
            kids = []
        for child in kids:
            try:
                x, _y = child.GetPosition()
                w, h = child.GetSize()
                if x + int(w) > cw:
                    child.SetSize((max(120, cw - int(x)), int(h)))
                    wide += 1
            except Exception as e:
                logs.error('ضبط الإعدادات فشل عند item: %s' % e)
                # شريط السرعة بيتولد بعد كده في بناء التبويب، وبيعيّن مقاسه بنفسه.
        _sl = getattr(self, 'tbSpeed', None)
        if _sl is not None:
            try:
                _sl.SetSize((520, 45))
                _sl.SetMinSize((520, 45))
                _sl.SetMaxSize((520, 45))
            except Exception as e:
                logs.error('ضبط الإعدادات فشل عند شريط السرعة: %s' % e)
                # الارتفاع الافتراضي يغطي آخر عنصر فعليًا، ولا يقل عن ١٠٣٠
                # ٢.٣.١٩٩: الارتفاع من المحتوى الفعلي، مش رقم ثابت
        bottom = 0
        for child in kids:
            try:
                _x, y = child.GetPosition()
                _w, h = child.GetSize()
                bottom = max(bottom, int(y) + int(h) + 40)
            except Exception as e:
                logs.error('ضبط الإعدادات فشل عند bottom: %s' % e)
        if bottom <= 40:
        # لا عناصر مقيسة (بيئة بلا واجهة): نرجع للارتفاع المعروف
            bottom = 1030
        try:
            p.SetScrollRate(0, 20)
            p.SetVirtualSize((cw, bottom))
        except Exception as e:
            logs.error('ضبط الإعدادات فشل عند virtual: %s' % e)
        try:
            vs = p.GetVirtualSize()
            logs.info('تبويب الإعدادات: الضبط | العميل=%d | الافتراضي=%dx%d | '
            'الشريط=520x45 | مقصوص=%d'
            % (cw, int(vs[0]), int(vs[1]), wide))
        except Exception as e:
            logs.catch(e, 'ui.fit.log')

    def _diag_tab_order(self):
        """ترتيب التاب الفعلي في تبويب الإعدادات: قائمة مرقّمة بالاسم والصنف.

        المعيار عند المستخدم كفيف: العنصر ييجي في التاب ويتقرأ باسمه، لا موضعه.
        """
        try:
            rows = []
            for holder, where in ((getattr(self, 'pg_set', None), 'المحتوى'),
            (getattr(self, 'pg_set_bottom', None), 'الشريط السفلي')):
                if holder is None:
                    continue
                try:
                    kids = list(holder.GetChildren())
                except Exception:
                    kids = []
                for w in kids:
                    try:
                        name = ''
                        try:
                            name = w.GetName()
                        except Exception:
                            name = ''
                        focus = '?'
                        try:
                            focus = 'نعم' if w.AcceptsFocus() else 'لا'
                        except Exception:
                            focus = '?'
                        shown = '?'
                        try:
                            shown = 'نعم' if w.IsShown() else 'لا'
                        except Exception:
                            shown = '?'
                        rows.append((where, name or '?', type(w).__name__, focus, shown))
                    except Exception as e:
                        logs.catch(e, 'ui.tab_order.item')
            logs.info('تشخيص التاب: عدد العناصر=%d' % len(rows))
            for i, (where, name, kind, focus, shown) in enumerate(rows, 1):
                logs.info('تشخيص التاب: %d | الاسم=%s | الصنف=%s | التركيز=%s | '
                'ظاهر=%s | المكان=%s' % (i, name, kind, focus, shown, where))
        except Exception as e:
            logs.catch(e, 'ui.tab_order')

    def _diag_settings(self, tag):
        def _client(w):
            try:
                c = w.GetClientSize()
                return '%dx%d' % (int(c[0]), int(c[1]))
            except Exception:
                return '?'

        """تشخيص مؤقت لتبويب الإعدادات: سطر لكل عنصر ولكل سايزر، بأبعاده وحالته.

        الغرض معرفة لماذا يغيب حقل مجلد الحفظ عن الشاشة وعن شجرة العناصر:
        هل هو مخفي، أم خارج المساحة المرئية، أم ألغاه سايزر آخر.
        """
        p = getattr(self, 'pg_set', None)
        if p is None:
            return
        try:
            def _sz(w):
                try:
                    s = w.GetSize()
                    return '%dx%d' % (int(s[0]), int(s[1]))
                except Exception:
                    return '?'

            def _pos(w):
                try:
                    q = w.GetPosition()
                    return '(%d,%d)' % (int(q[0]), int(q[1]))
                except Exception:
                    return '?'

            def _screen(w):
                try:
                    r = w.GetScreenRect()
                    return '(%d,%d %dx%d)' % (int(r.x), int(r.y), int(r.width), int(r.height))
                except Exception:
                    return '?'

            vs = ''
            try:
                v = p.GetVirtualSize()
                vs = '%dx%d' % (int(v[0]), int(v[1]))
            except Exception:
                vs = '?'
            szr = ''
            try:
                s = p.GetSizer()
                if s is None:
                    szr = 'لا يوجد'
                else:
                    m = s.GetMinSize()
                    szr = 'يوجد | أصغر حجم=%dx%d' % (int(m[0]), int(m[1]))
            except Exception:
                szr = '?'
            logs.info('تشخيص الإعدادات [%s]: اللوحة | الحجم=%s | حجم العميل=%s | '
            'الحجم الافتراضي=%s | الموضع=%s | مستطيل الشاشة=%s | السايزر=%s'
            % (tag, _sz(p), _client(p), vs, _pos(p),
            _screen(p), szr))
            try:
                kids = list(p.GetChildren())
            except Exception as e:
                logs.catch(e, 'ui.diag.children')
                kids = []
            logs.info('تشخيص الإعدادات [%s]: عدد العناصر=%d' % (tag, len(kids)))
            for i, w in enumerate(kids):
                try:
                    name = ''
                    try:
                        name = w.GetName()
                    except Exception:
                        name = ''
                    shown = '?'
                    try:
                        shown = 'نعم' if w.IsShown() else 'لا'
                    except Exception:
                        shown = '?'
                    logs.info('تشخيص الإعدادات [%s]: عنصر %d | الاسم=%s | الصنف=%s | '
                    'الموضع=%s | الحجم=%s | ظاهر=%s | مستطيل الشاشة=%s'
                    % (tag, i, name or '?', type(w).__name__, _pos(w),
                    _sz(w), shown, _screen(w)))
                except Exception as e:
                    logs.catch(e, 'ui.diag.item')
            try:
                s = p.GetSizer()
            except Exception:
                s = None
            if s is not None:
                try:
                    for k in range(int(s.GetItemCount())):
                        it = s.GetItem(k)
                        win = ''
                        try:
                            ww = it.GetWindow()
                            win = ww.GetName() if ww is not None else 'سايزر'
                        except Exception:
                            win = '?'
                        logs.info('تشخيص الإعدادات [%s]: سايزر | البند %d | العنصر=%s'
                        % (tag, k, win))
                except Exception as e:
                    logs.catch(e, 'ui.diag.sizer')
        except Exception as e:
            logs.catch(e, 'ui.diag_settings')

    def _build_settings(self):
        p = self.pg_set
        # تبويب الإعدادات كله إحداثيات مطلقة زي الكود القديم (gui.ps1)، واتجاه
        # RTL في wxMSW يعكس مواضع العناصر المطلقة فيزيحها ويخرجها من اللوحة.
        # فالاتجاه هنا من اليسار لليمين، والنص العربي ما بيتأثرش بذلك.
        for _w in (p, getattr(self, 'pg_set_host', None), getattr(self, 'pg_set_bottom', None)):
            if _w is None:
                continue
            try:
                _w.SetLayoutDirection(wx.Layout_LeftToRight)
            except Exception as e:
                logs.catch(e, 'ui.settings.ltr')
        try:
        # تمرير رأسي فقط: معدل الأفقي صفر، فلا يوجد شريط أفقي يزحلق العناصر
            p.SetScrollRate(0, 20)
            p.SetVirtualSize((740, 1030))
        except Exception as e:
            logs.catch(e, 'ui.scroll')

            # الترتيب والنصوص منقولين بالحرف من تبويب الإعدادات في gui.ps1 القديم:
            # صيغة الحفظ، مجلد الحفظ، الجودة، الاختيارات الثمانية، اللغة، النماذج،
            # الأصوات، سرعة الصوت، حدّة الصوت، وبعدهم حفظ الإعدادات وإلغاء.
        self.lFmt = wx.StaticText(p, pos=(14, 56), size=(200, 28),
        label=self.k('اختر صيغة الحفظ', ['fmt']))
        self.set_name(self.lFmt, self.k('اختر صيغة الحفظ', ['fmt']))
        self.cFmt = make_combo(p, (230, 52), (380, 30), ['WAV', 'FLAC', 'MP3', 'OGG'],
        name=t('اختر صيغة الحفظ'))
        self.set_name(self.cFmt, t('اختر صيغة الحفظ'))
        self.cFmt.SetSelection(0)

        # الترتيب بقرار أبو بدر: صيغة الحفظ، ثم جودة الصوت، ثم مجلد الحفظ.
        self.lQ = wx.StaticText(p, pos=(14, 96), size=(200, 28),
        label=self.k('جودة الصوت الافتراضية', ['quality']))
        self.set_name(self.lQ, self.k('جودة الصوت الافتراضية', ['quality']))
        self.cQ = make_combo(p, (230, 92), (380, 30),
        [t('عالية'), t('متوسطة'), t('منخفضة')],
        name=t('جودة الصوت الافتراضية'))
        self.set_name(self.cQ, t('جودة الصوت الافتراضية'))
        self.cQ.SetSelection(1)

        # صف مجلد الحفظ: ليبل وحقل وزر بإحداثيات مطلقة، بعد صف جودة الصوت مباشرة،
        # زي الكود القديم بالحرف. الحقل كان بيغيب بسبب سايزر على اللوحة.
        self.lDir = wx.StaticText(p, pos=(14, 136), size=(200, 28),
        label=self.k('مجلد الحفظ', ['savedir']))
        self.set_name(self.lDir, self.k('مجلد الحفظ', ['savedir']))
        # قرار أبو بدر: حقل الكتابة اتشال خالص، والزر وحده بيحمل المسار كاملًا
        # في اسمه، فيقرأه القارئ عند الوقوف عليه ويضغطه للتغيير.
        self.bDir = wx.Button(p, pos=(230, 130), size=(500, 34),
        label=self.k('اختر مجلد الحفظ', ['savedir']))
        self.set_name(self.bDir, self.k('اختر مجلد الحفظ', ['savedir']))
        self.bDir.Bind(wx.EVT_BUTTON, self.on_pick_out)
        # إحداثيات مطلقة زي الكود القديم بالحرف (gui.ps1 سطر ٤٧٥٥): الصف جوه
        # صفحة الإعدادات نفسها، بلا سايزر. أي سايزر هنا يجعل wx يحسب الحجم
        # الافتراضي من أصغر حجمه فيلغي SetVirtualSize ويُخرج ما تحته من التمرير.
        p.Layout()
        # بعد ما التبويب بقى له سيزر، لازم نثبّت الحجم الافتراضي تاني،
        # وإلا السكرول بيتحسب على مقاس السيزر بس وباقي العناصر تطلع بره المتناول.
        try:
            p.SetVirtualSize((740, 1030))
            p.SetScrollRate(0, 20)
        except Exception as e:
            logs.catch(e, 'ui.set_virtual')
            # القيمة من الإعدادات وقت البناء نفسه، فالحقل ما يفضلش فاضي أبدًا
        try:
            self._fit_settings()
        except Exception as e:
            logs.catch(e, 'ui.fit.build')
        try:
            self._diag_settings('بناء')
        except Exception as e:
            logs.catch(e, 'ui.diag.build')
        self.show_save_dir(str(settings.get('saveDir') or ''))


        self.chkAwake = wx.CheckBox(p, pos=(14, 172), size=(600, 26),
        label=self.k('منع الجهاز من النوم أثناء العملية', ['chk1']))
        self.set_name(self.chkAwake, self.k('منع الجهاز من النوم أثناء العملية', ['chk1']))
        self.chkClose = wx.CheckBox(p, pos=(14, 202), size=(600, 26),
        label=self.k('تأكيد قبل إغلاق البرنامج أثناء العملية', ['chk2']))
        self.set_name(self.chkClose, self.k('تأكيد قبل إغلاق البرنامج أثناء العملية', ['chk2']))
        # ضبط مستوى الصوت ومعاينة الـ٣٠ ثانية اتشالوا بقرار المستخدم:
        # مفيش خانة ولا مسار بيستدعيهم.
        self.chkStartup = wx.CheckBox(p, pos=(14, 232), size=(600, 26), label=self.k('يفتح مع الويندوز', ['chk5']))
        self.set_name(self.chkStartup, self.k('يفتح مع الويندوز', ['chk5']))
        self.chkTray = wx.CheckBox(p, pos=(14, 262), size=(600, 26), label=self.k('يشتغل في الخلفية', ['chk6']))
        self.set_name(self.chkTray, self.k('يشتغل في الخلفية', ['chk6']))
        self.chkUpdNotify = wx.CheckBox(p, pos=(14, 292), size=(600, 26),
        label=self.k('الإعلان عن التحديث الجديد لما يتوفر', ['chk7']))
        self.set_name(self.chkUpdNotify, self.k('الإعلان عن التحديث الجديد لما يتوفر', ['chk7']))
        self.chkUpdAuto = wx.CheckBox(p, pos=(14, 322), size=(600, 26),
        label=self.k('التحقق من التحديثات تلقائيًا عند بدء التشغيل', ['chk8']))
        self.set_name(self.chkUpdAuto, self.k('التحقق من التحديثات تلقائيًا عند بدء التشغيل', ['chk8']))

        # المظهر: مربع واحد ثابت الاسم. غير محدد يعني الوضع الليلي، ومحدد يعني
        # الوضع النهاري. الاسم لا يتغيّر أثناء التشغيل.
        self.chkDay = wx.CheckBox(p, pos=(14, 352), size=(600, 26),
        label=t('الوضع النهاري'))
        self.set_name(self.chkDay, t('الوضع النهاري'))

        self.lLang = wx.StaticText(p, pos=(14, 392), size=(200, 28),
        label=self.k('اللغة', ['lang']))
        self.set_name(self.lLang, self.k('اللغة', ['lang']))
        self.cLang = make_combo(p, (230, 388), (380, 30), ['العربية', 'English'],
        name=t('اللغة'))
        self.set_name(self.cLang, t('اللغة'))
        self.cLang.SetSelection(0)

        # قرار المستخدم: شاشة الملفات اتشالت من الإعدادات. أي ملف محتاجه
        # البرنامج بينزّله لوحده بعد سؤال واحد فيه الحجم فقط.
        # ٢.٣.١٩٩: الحذف الجماعي خيار أول في كومبو النماذج نفسه
        # محرك الكارت اتشال بقرار المستخدم: المحرك بيعمل على المعالج دايمًا،
        # والزرار كان بيوهم بتحسين مش موجود على جهازه.

        self.lbSpeed = wx.StaticText(p, pos=(14, 590), size=(616, 24),
        label=self.k('سرعة الصوت', ['speed']))
        self.set_name(self.lbSpeed, self.k('سرعة الصوت', ['speed']))
        self.tbSpeed = wx.Slider(p, pos=(14, 614), size=(520, 45), minValue=75, maxValue=200,
        value=100, style=wx.SL_HORIZONTAL | wx.SL_LABELS)
        # تثبيت العرض: الشريط كان يتوسّع لأكثر من عرض اللوحة فيخلق تمريرًا أفقيًا
        for _m in ('SetMinSize', 'SetMaxSize'):
            try:
                getattr(self.tbSpeed, _m)((520, 45))
            except Exception as e:
                logs.catch(e, 'ui.slider.size')
        self.set_name(self.tbSpeed, t('سرعة الصوت'))
        self.tbSpeed.SetHelpText(t('من ٧٥ لـ٢٠٠. الافتراضي ١٥٠.'))
        # شريط حدّة الصوت اتشال بقرار المستخدم: الصوت يخرج بنغمته الطبيعية.

        # زرارا الحفظ والإلغاء آخر حاجة في القائمة، زي القديم
        _bar = getattr(self, 'pg_set_bottom', p)
        self.btnSaveSettings = wx.Button(_bar, label=self.k('حفظ الإعدادات', ['savesettings']),
        pos=(14, 8), size=(300, 34))
        self.set_name(self.btnSaveSettings, self.k('حفظ الإعدادات', ['savesettings']))
        self.btnSaveSettings.Bind(wx.EVT_BUTTON, self.on_save_settings)
        self.btnCancelSettings = wx.Button(_bar, label=self.k('إلغاء', ['cancelsettings']),
        pos=(330, 8), size=(300, 34))
        self.set_name(self.btnCancelSettings, self.k('إلغاء', ['cancelsettings']))
        self.btnCancelSettings.Bind(wx.EVT_BUTTON, self.on_cancel_settings)

        # بعد ما كل عناصر الإعدادات اتعملت: نظبط التمرير على المحتوى الفعلي.
        # نفس الملاحظة: ScrolledWindow مفيهاش SetupScrolling، فما ينفعش نداء
        # صامت يفشل كل مرة من غير أثر في السجل.
        try:
            p.EnableScrolling(False, True)
            p.SetScrollRate(0, 20)
        except Exception as e:
            logs.error('ضبط تمرير الإعدادات فشل بعد بناء العناصر: %s' % e)
        try:
            self.Bind(wx.EVT_SIZE, self.on_main_size)
        except Exception as e:
            logs.catch(e, 'ui.size_bind')
        try:
            self.Bind(wx.EVT_CHAR_HOOK, self.on_char_hook)
        except Exception as e:
            logs.catch(e, 'ui.char_hook_bind')

    def _build_menu(self):
    # قائمة واحدة بس اسمها حول: كل بنود ملف القديمة انتقلت جواها،
    # فمفيش قائمة ملف خالص.
        bar = wx.MenuBar()
        h = wx.Menu()
        self.set_name(h, t('حول'))
        # اختيار مقطع واختيار مجلد كامل اتشالوا من القائمة بقرار المستخدم:
        # اختيار الملف والمجلد مكانه زرار المصدر في الشاشة نفسها (اسمه حسب النوع).
        self.mRecent = wx.Menu()
        # بند آخر المقاطع مكانه في آخر القائمة قبل بندي التحقق والإغلاق
        it = h.Append(wx.ID_ANY, self.menu_label('فتح مجلد الحفظ', 'outfold'))
        self.Bind(wx.EVT_MENU, self.on_open_out, it)
        h.AppendSeparator()
        it = h.Append(wx.ID_ANY, self.menu_label('عن البرنامج', 'about'))
        self.Bind(wx.EVT_MENU, self.on_about, it)
        it = h.Append(wx.ID_ANY, self.menu_label('الجديد في آخر إصدار', 'whatsnew'))
        self.Bind(wx.EVT_MENU, self.on_whatsnew, it)
        it = h.Append(wx.ID_ANY, self.menu_label('دليل الاستخدام', 'guide'))
        self.Bind(wx.EVT_MENU, self.on_guide, it)
        it = h.Append(wx.ID_ANY, self.menu_label('اختصارات البرنامج', 'shortcuts'))
        self.Bind(wx.EVT_MENU, self.on_shortcuts, it)
        it = h.Append(wx.ID_ANY, self.menu_label('نسخ السجل', 'copylog'))
        self.Bind(wx.EVT_MENU, self.on_copy_log, it)

        dev = wx.Menu()
        it = dev.Append(wx.ID_ANY, self.menu_label('تيليجرام', 'telegram'))
        self.Bind(wx.EVT_MENU, lambda e: dialogs.open_telegram(self, texts.contact()), it)
        it = dev.Append(wx.ID_ANY, self.menu_label('واتساب', 'whatsapp'))
        self.Bind(wx.EVT_MENU, lambda e: dialogs.open_whatsapp(self, texts.contact()), it)
        it = dev.Append(wx.ID_ANY, self.menu_label('جيميل', 'gmail'))
        self.Bind(wx.EVT_MENU, lambda e: dialogs.open_gmail(self, texts.contact()), it)
        it = dev.Append(wx.ID_ANY, self.menu_label('فيسبوك', 'facebook'))
        self.Bind(wx.EVT_MENU, lambda e: dialogs.open_facebook(self, texts.contact()), it)
        it = dev.Append(wx.ID_ANY, self.menu_label('إرسال اقتراح', 'suggest'))
        self.Bind(wx.EVT_MENU, self.on_suggest, it)
        it = dev.Append(wx.ID_ANY, self.menu_label('الإشعارات', 'notices'))
        self.Bind(wx.EVT_MENU, self.on_notices, it)
        h.AppendSubMenu(dev, t('التواصل مع المطور'))
        h.AppendSeparator()
        # الترتيب المطلوب في آخر القائمة: بند آخر المقاطع، ثم بند التحقق،
        # ثم بند الإغلاق آخر واحد.
        h.AppendSubMenu(self.mRecent, t('آخر المقاطع'))
        self._fill_recent()
        it = h.Append(wx.ID_ANY, self.menu_label('إغلاق البرنامج', 'quit'))
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), it)
        # ٢.٣.٢٠٠: التحقق من التحديثات آخر عنصر في القائمة (قرار أبو بدر)
        it = h.Append(wx.ID_ANY, self.menu_label('التحقق من التحديثات', 'update'))
        self.Bind(wx.EVT_MENU, lambda e: self.check_update(False), it)
        bar.Append(h, t('حول'))
        self.SetMenuBar(bar)

    def menu_label(self, label, slot):
        key = self.K.get(slot)
        return t(label) + (('\t' + key) if key else '')

    def _fill_recent(self):
        try:
            for it in list(self.mRecent.GetMenuItems()):
                try:
                    self.mRecent.Delete(it)
                except Exception:
                    self.mRecent.Delete(it.GetId())
        except Exception as e:
            logs.catch(e, 'ui.recent.clear')
        items = settings.recent()
        if not items:
            it = self.mRecent.Append(wx.ID_ANY, t('لا يوجد مقاطع حديثة'))
            it.Enable(False)
            return
        for p in items:
            it = self.mRecent.Append(wx.ID_ANY, os.path.basename(p))
            self.Bind(wx.EVT_MENU, lambda e, path=p: self.use_recent(path), it)

    def use_recent(self, path):
        SELECTED['path'] = path
        settings.set('lastInput', path)
        self._refresh_sel()
        info = ''
        try:
            info = self.lSel.GetLabel()
        except Exception:
            info = ''
        if info:
            self.announce(info)
        else:
            self.announce(t('المقطع: ') + os.path.basename(path))

    def _fmt_size(self, path):
        """حجم الملف بالعربي: بايت أو كيلو بايت أو ميجا بايت أو جيجا بايت."""
        try:
            n = float(os.path.getsize(path))
        except Exception:
            return ''
        for unit in ('بايت', 'كيلو بايت', 'ميجا بايت', 'جيجا بايت'):
            if n < 1024 or unit == 'جيجا بايت':
                if unit == 'بايت':
                    return '%d %s' % (int(n), t(unit))
                return '%.1f %s' % (n, t(unit))
            n /= 1024.0
        return ''

    def _refresh_sel(self, quiet=False):
        """بعد اختيار مقطع أو مجلد: الحجم والطول والوقت المقدَّر ونوع العملية،
        ويظهر معاها زرار البدء وكومبو البداية والنهاية.

        quiet=True: التحديث جاي من تغيير اختيار كومبو، فالشاشة تتحدّث بلا نطق
        (القارئ بيعلن عنصر الكومبو بنفسه، وأي إعلان زيادة تكرار).
        """
        try:
        # المقطع المختار في الجلسة دي بس: آخر مقطع من مرة فاتت ما يفتحش الشاشة لوحده
            src = SELECTED['path'] or ''
            tool = self.current_tool()
            hide = (self.lSel, self.btnGo)
            # نتيجة معلّقة على الشاشة: بدء لا يظهر حتى تُغلق شاشة النتيجة
            pending = (bool(getattr(self, 'res_files', None))
            or getattr(self, 'result_win', None) is not None)
            if src and os.path.exists(src) and pending:
                for w in hide:
                    w.Hide()
                try:
                    self.pg_main.Layout()
                except Exception:
                    pass
                return
            if src_needs_link(self.current_src()):
            # اليوتيوب: مفيش ملف ولا طول ولا نطاق. خانة الرابط وبدء ما يظهروش
            # غير بعد ما المستخدم يدوس زرار أدخل رابط يوتيوب.
                for w in (self.lSel,):
                    w.Hide()
                if getattr(self, '_link_open', False):
                    self.btnGo.Show()
                else:
                    self.btnGo.Hide()
                try:
                    self.pg_main.Layout()
                except Exception:
                    pass
                return
            if not src or not os.path.exists(src):
                for w in hide:
                    w.Hide()
                try:
                    self.pg_main.Layout()
                except Exception:
                    pass
                return
            if os.path.isdir(src):
                info = t('المجلد: ') + (os.path.basename(src) or src)
                for w in ():
                    w.Hide()
            else:
            # من الذاكرة المؤقتة فقط: أي قراءة هنا بتجمّد الواجهة
                total = ff.cached_duration(src)
                if not total:
                    try:
                        ff.probe_async(src, lambda secs, p=src: self._duration_arrived(p, secs))
                    except Exception as e:
                        logs.catch(e, 'ui.refresh.probe')
                parts = [t('المقطع: ') + os.path.basename(src)]
                size = self._fmt_size(src)
                if size:
                    parts.append(t('الحجم: ') + size)
                if total:
                    parts.append(t('الطول: ') + span_words(total))
                else:
                    parts.append(t('الطول ليس معروف.'))
                parts.append(self.estimate_text(tool, total))
                info = ' · '.join(parts)
                for w in ():
                    w.Show()
            info += ' · ' + t('العملية: ') + t(tool['label'])
            self.lSel.SetLabel(info)
            self.set_name(self.lSel, info)
            self.lSel.Show()
            self.lSel.SetName(info)
            # الشريط المقروء + شريط الحالة: القارئ يقرا معلومات المقطع
            if quiet:
                self._mute_combo_announce(self.cMode if hasattr(self, 'cMode') else None,
                'تغيير اختيار كومبو')
            else:
                self.announce(info)
                # ٢.٣.٢٠٠: التلاوة بلا بدء: الملف ← السورة والآيات ← ابدأ هناك
                # ٢.٣.٢٠٣: وتحويل الصيغ كذلك: الملف ← الصيغة + تحويل على طول،
                # فما يبقاش فيه بدء في النص بين اختيار الملف والعملية.
            if (tool or {}).get('kind') == 'recite' or (tool or {}).get('op') == 'convert':
                self.btnGo.Hide()
            else:
                self.btnGo.Show()
            try:
                self.pg_main.Layout()
            except Exception:
                pass
        except Exception as e:
            logs.catch(e, 'ui.refresh_sel')

    def _work_dir(self, tool=None):
        """مجلد عمل مؤقت للمحرك — لا يكتب في مجلد المستخدم أبدًا.

        الحل الجذري للتكرار: المحرك يكتب في مجلد مؤقت، والملفات تنتقل إلى مجلد
        الحفظ مرة واحدة فقط عند ضغط زر الحفظ، بالاسم العربي الموحّد.
        """
        try:
        # قرار أبو بدر: مفيش مجلدات في %TEMP% ولا أسماء عشوائية.
        # مجلد عمل واحد ثابت جوه مجلد البرنامج، بيتفضّى في كل عملية.
            d = tempdirs.make('work', 'مجلد عمل')
            self.work_dir = d
            logs.info('مجلد عمل جاهز: %s' % d)
            return d
        except Exception as e:
            logs.catch(e, 'ui.work_dir')
            raise

    def _drop_work_dir(self, reason='انتهاء الحاجة'):
        """يحذف مجلد العمل المؤقت لآخر تشغيل، ويكتب سطرًا واحدًا لكل حذف."""
        d = str(getattr(self, 'work_dir', '') or '')
        if not d:
            return False
        self.work_dir = ''
        try:
            ok = tempdirs.drop(d, reason)
            logs.info('مجلد العمل: %s | السبب=%s | المسار=%s'
            % ('حُذف' if ok else 'لم يُحذف', reason, d))
            return ok
        except Exception as e:
            logs.catch(e, 'ui.drop_work')
            return False

    def _sweep_work_dirs(self):
        """كنس مجلد العمل الثابت عند الإقلاع: لا يبقى أثر من جلسة سابقة."""
        try:
            base = paths.work_sub('work')
            if not base or not os.path.isdir(base):
                return 0
            shutil.rmtree(base, ignore_errors=True)
            gone = 0 if os.path.exists(base) else 1
            if gone:
                logs.info('كنس مجلد العمل: المسار=%s | السبب=جلسة سابقة' % base)
            return gone
        except Exception as e:
            logs.catch(e, 'ui.sweep')
            return 0

    def save_dir(self):
        """المسار الكامل لمجلد الحفظ (الحقل يعرض الاسم وحده)."""
        return str(getattr(self, '_save_dir', '') or '')

    def _save_dir_now(self, ask=True):
        """مجلد الحفظ **وقت الحفظ**: من الإعدادات مباشرة، لا من قيمة قديمة.

        لو المجلد مش متاح: ما نحفظش في أي مكان تاني، نقول بالحرف ونفتح اختيار
        مجلد. ولو المستخدم لغى: مفيش حفظ خالص. الإعدادات ما تتغيّرش من نفسها.
        """
        # المرجع: الإعدادات المحفوظة، إلا لو المستخدم اختار مجلدًا الآن من
        # المنتقي (علم `_dir_picked`) فاختياره الحي هو المقدَّم. مفيش قيمة مُختلقة.
        if getattr(self, '_dir_picked', False):
            want = str(getattr(self, '_save_dir', '') or '').strip() or \
            str(settings.get('saveDir') or '').strip()
        else:
        # من غير اختيار حي: الإعدادات وحدها. مفيش رجوع لقيمة ذاكرة قديمة
            want = str(settings.get('saveDir') or '').strip()
        if want and not os.path.isabs(want):
        # قيمة تالفة (اسم مجلد بدل مسار كامل): ما نحفظش بها في مكان مجهول
            logs.error('مجلد الحفظ في الإعدادات غير كامل المسار: %r' % want)
            self.announce(t('مسار مجلد الحفظ غير صالح: ') + want + ' — ' +
            t('اختر المجلد من زر التغيير.'), focus=True)
            return self._ask_save_dir('') if ask else ''
        if want:
            try:
                os.makedirs(want, exist_ok=True)
            except Exception as e:
                logs.catch(e, 'ui.save_dir_now.makedirs')
            if os.path.isdir(want):
                if want != self.save_dir():
                    self.show_save_dir(want)
                return want
            logs.info('مجلد الحفظ غير متاح وقت الحفظ: %s' % want)
            self.announce(t('مجلد الحفظ غير متاح: ') + want + ' — ' +
            t('وصّله أو اختر مجلدًا آخر'), focus=True)
        else:
            logs.info('مجلد الحفظ غير محدد وقت الحفظ: يُفتح اختيار المجلد')
            self.announce(t('لا يوجد مجلد حفظ محدد.'), focus=True)
        if not ask:
            return ''
        return self._ask_save_dir(want)

    def _ask_save_dir(self, missing=''):
        """اختيار مجلد الحفظ بنافذة، وحفظه في الإعدادات بموافقة المستخدم فقط."""
        try:
            d = wx.DirDialog(self, t('اختر مجلد الحفظ'), defaultPath=missing or '',
            style=wx.DD_DEFAULT_STYLE)
            self.set_name(d, t('اختر مجلد الحفظ'))
            if d.ShowModal() != wx.ID_OK:
                d.Destroy()
                logs.info('اختيار مجلد الحفظ: أُلغي — لا يوجد حفظ')
                self.announce(t('لم يتم الحفظ: لا يوجد مجلد حفظ متاح.'), focus=True)
                return ''
            picked = d.GetPath()
            d.Destroy()
        except Exception as e:
            logs.catch(e, 'ui.ask_save_dir')
            self.announce(t('تعذّر فتح اختيار المجلد: ') + errtext.arabic(e), focus=True)
            return ''
        if not picked:
            return ''
            # المجلد المختار للحفظ ده يُستخدم الآن وفي الذاكرة، وما يتثبّتش في
            # الإعدادات إلا بـحفظ الإعدادات — الإعدادات ما تتغيّرش من نفسها.
        self.show_save_dir(picked)
        self._dir_picked = True
        # قرار أبو بدر: اختيار المجلد من الزر يتكتب في الإعدادات فورًا،
        # فما يحتاجش يضغط «حفظ الإعدادات» وما يضيعش الاختيار مع إعادة التشغيل.
        try:
            settings.set('saveDir', picked)
            logs.info('مجلد الحفظ: اختاره المستخدم وحُفظ في الإعدادات | المسار=%s' % picked)
        except Exception as e:
            logs.catch(e, 'ui.save_dir.persist')
        return picked

    def show_save_dir(self, path=None):
        """اسم زر مجلد الحفظ يحمل المسار الكامل، أو دعوة للاختيار إن لم يُحدد."""
        try:
            p = str(self._save_dir if path is None else path).strip()
            self._save_dir = p
            if p:
                label = t('مجلد الحفظ: ') + p + ' — ' + t('اضغط للتغيير')
            else:
                label = t('اختر مجلد الحفظ')
            self.bDir.SetLabel(label)
            self.set_name(self.bDir, label)
            self.bDir.SetHelpText(label)
        except Exception as e:
            logs.catch(e, 'ui.show_save_dir')

    def add_save_dir(self, path):
        """يضيف مجلدًا جديدًا لقائمة الحفظ ويختاره."""
        try:
            path = str(path or '').strip()
            if not path:
                return
            self.show_save_dir(path)
            dirs = [d for d in (settings.get('recentDirs') or []) if d != path]
            dirs.insert(0, path)
            settings.set('recentDirs', dirs[:8])
        except Exception as e:
            logs.catch(e, 'ui.add_save_dir')

    def start_book_audio(self, path, confirmed=False):
        """تحويل كتاب كامل لصوت واحد من زرار «اختر كتاب» جوه أداة تحويل النص إلى كلام."""
        tool = tools.get('audiobook')
        # ١.٢.١٨: الكتاب المختار بيتسجّل كمصدر، فما يتطلبش اختياره تاني
        try:
            SELECTED['path'] = str(path or '')
        except Exception as e:
            logs.catch(e, 'ui.book.selected')
        out = self._work_dir(tool)
        try:
            if os.path.isdir(path):
                self.announce(t('أداة الكتاب بتاخد ملف واحد. اختار ملف الكتاب.'),
                focus=True)
                return
            ext = os.path.splitext(path)[1].lower()
            if ext not in ('.txt', '.docx', '.pdf'):
                self.announce(t('الكتاب يكون ملف txt أو docx أو pdf.'), focus=True)
                return
            try:
                os.makedirs(out, exist_ok=True)
            except Exception as e:
                self.announce(t('تعذّر إنشاء مجلد الحفظ: ') + errtext.arabic(e), focus=True)
                return
                # ٢.٣.١٨٢: رسالة البدء بقت في شاشة الأصوات نفسها، فما تتكررش هنا
            if not confirmed and not self.confirm_book(path, out):
                self.announce(t('لم يبدأ.'))
                return
                # ١.٢.٢١: البوابة بتقرأ من سجل المحركات: F5 يحتاج صوتًا منزّلًا،
                # ومحرك بلا ملفات صوت مايتطلبش تنزيل شيء.
            voice, _vmiss = ttsengine.voice_state(settings.get('voice')
            or settings.get('voice'))
            if not voice:
                self.announce(t('لا يوجد صوت منزّل.'), focus=True)
                logs.info('تحويل الكتاب مرفوض: لا يوجد صوت منزّل')
                return
            if _vmiss:
                self.announce(t('لا يوجد صوت منزّل.'), focus=True)
                logs.info('تحويل الكتاب مرفوض: ملفات الصوت ناقصة | %s' % voice)
                return
            miss = models.plan_missing('audiobook', voice) if ttsengine.needs_voice() else []
            if miss:
            # ٢.٣.١٩٣: نفس مساعد الأسئلة المعتمد، وبنقول اسم النموذج وحجمه
                q = self.download_question(tool, miss, [])
                if not self._ask(q, t('تنزيل'), t('نعم'), t('لا')):
                    logs.info('تحويل الكتاب: أُلغي تنزيل النموذج | الملف=%s'
                    % os.path.basename(path))
                    self.announce(t('لم يبدأ.'))
                    return
                logs.info('تحويل الكتاب: بدء تنزيل النموذج %.0f ميجا ثم التحويل'
                % (models.plan_bytes(miss) / (1024.0 * 1024.0)))
                self.start_download(tool, path, out, miss, voice)
                return
            self.clip_seconds = 0.0
            self.start_job(tool, path, out, voice)
        except Exception as e:
            logs.catch(e, 'ui.start_book_audio')
            self.announce(t('تعذّر البدء تحويل الكتاب: ') + errtext.arabic(e), focus=True)

    _KEYS = {
    'esc': 'WXK_ESCAPE', 'enter': 'WXK_RETURN', 'مسافة': 'WXK_SPACE', 'space': 'WXK_SPACE',
    'delete': 'WXK_DELETE', 'tab': 'WXK_TAB', 'backspace': 'WXK_BACK',
    'home': 'WXK_HOME', 'end': 'WXK_END', 'pageup': 'WXK_PAGEUP', 'pagedown': 'WXK_PAGEDOWN',
    'left': 'WXK_LEFT', 'right': 'WXK_RIGHT', 'up': 'WXK_UP', 'down': 'WXK_DOWN',
    'insert': 'WXK_INSERT',
    }

    def parse_accel(self, spec):
        """'Ctrl+Shift+9' -> (flags, code). بيرجع None لو ليس مفهوم."""
        try:
            parts = [x.strip() for x in str(spec).split('+') if x.strip()]
            if not parts:
                return None
            flags = 0
            stem = parts[-1]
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
            low = stem.lower()
            if low in self._KEYS:
                code = getattr(wx, self._KEYS[low], None)
            elif len(low) == 1 and (low.isdigit() or ('a' <= low <= 'z')):
                code = ord(low.upper()) if low.isalpha() else ord(low)
            elif low in ('[', ']', ';', ',', '.', '/', '\\', '-', '=', '`', "'"):
                code = ord(low)
            elif low.startswith('f') and low[1:].isdigit() and 1 <= int(low[1:]) <= 12:
                code = getattr(wx, 'WXK_F%d' % int(low[1:]), None)
            else:
                return None
            if code is None:
                return None
            return flags, code
        except Exception as e:
            logs.catch(e, 'ui.parse_accel')
            return None

    def _slot_actions(self):
        """جدول: مفتاح الوظيفة -> الدالة الذي بتنفذها."""
        return {
        'start': lambda: self.on_start(),
        'repeat': lambda: self.on_start(),
        'stop': self.on_stop, 'stopnow': self.on_stop,
        'srcaudio': lambda: self._src_then_pick('audio'),
        'srcvideo': lambda: self._src_then_pick('video'),
        'srclink': lambda: self._src_then_pick('link'),
        'srcfolder': lambda: self._src_then_pick('folder'),
        'recent': self.on_recent_menu,
        'preview': self.on_preview,
        'save1': lambda: self.save_which('vocals'),
        'save2': lambda: self.save_which('music'),
        'save3': lambda: self.save_which('all'),
        'savefolder': self.on_open_out, 'outfold': self.on_open_out,
        'savetext': lambda: self.save_which('all'),
        'copytext': self.on_copy_status,
        'modesel': lambda: self.focus_main(self.cMode),
        'copylog': self.on_copy_log,
        'report': self.on_report, 'copyreport': self.on_copy_report,
        'saveas': lambda: self.save_which('all', ask=True),
        'main': lambda: self.notebook.SetSelection(TAB_MAIN),
        'settings': lambda: self.notebook.SetSelection(TAB_SET),
        'tabs': self.on_focus_tabs,
        'fmt': lambda: self.focus_ctrl(self.cFmt),
        'lang': lambda: self.focus_ctrl(self.cLang),
        'savesettings': self.on_save_settings, 'cancelsettings': self.on_cancel_settings,
        'about': self.on_about, 'whatsnew': self.on_whatsnew,
        'update': lambda: self.check_update(False),
        'devcontact': self.on_dev_contact, 'suggest': self.on_suggest,
        'notices': self.on_notices,
        'telegram': lambda: dialogs.open_telegram(self, texts.contact()),
        'whatsapp': lambda: dialogs.open_whatsapp(self, texts.contact()),
        'gmail': lambda: dialogs.open_gmail(self, texts.contact()),
        'facebook': lambda: dialogs.open_facebook(self, texts.contact()),
        'guide': self.on_guide, 'shortcuts': self.on_shortcuts,
        'menufile': self.on_focus_tabs, 'menufilealt': self.on_focus_tabs,
        'menuabout': self.on_focus_tabs,
        'zoom': self.on_zoom,
        'quit': lambda: self.Close(),
        'confirmok': lambda: None, 'confirmcancel': lambda: None,
        'resultnext': lambda: self.cycle_result(1), 'resultprev': lambda: self.cycle_result(-1),
        'listen1': lambda: self.play_result(0), 'listen2': lambda: self.play_result(1),
        'listen3': lambda: self.play_result(2),
        'voicesay': lambda: self.tts_action('say'),
        'voiceplay': lambda: self.tts_action('play'),
        'voicesave': lambda: self.tts_action('save'),
        'modetoggle': self.on_mode_toggle,
        'quality': lambda: self.focus_ctrl(self.cQ),
        'savedir': self.on_pick_out,
        'restart': self.on_restart,
        'speed': lambda: self.focus_ctrl(self.tbSpeed),
        'chk1': lambda: self.focus_ctrl(self.chkAwake),
        'chk2': lambda: self.focus_ctrl(self.chkClose),
        'chk4': lambda: self.focus_ctrl(self.chkStartup),
        'chk5': lambda: self.focus_ctrl(self.chkStartup),
        'chk6': lambda: self.focus_ctrl(self.chkTray),
        'chk7': lambda: self.focus_ctrl(self.chkUpdNotify),
        'chk8': lambda: self.focus_ctrl(self.chkUpdAuto),
        'srcsel': lambda: self.cSep.SetFocus(),
        'cvfrom': lambda: self.cCvV.SetFocus(),
        'cvto': lambda: self.cCvA.SetFocus(),
        'chktashkeel': lambda: self.open_tts(),
        }

    def _build_accels(self):
        self.apply_shortcuts()

    def _tool_labels(self):
        """نص كل عنصر في كومبو نوع العملية، وفيه اختصاره مثل باقي عناصر البرنامج."""
        out = []
        for i, tool in enumerate(tools.COMBO):
            base = t(tool['label'])
            try:
                out.append(dialogs.key_label('tool%d' % (i + 1), base))
            except Exception as e:
                logs.catch(e, 'ui.tool_labels')
                out.append(base)
        return out

    def apply_shortcuts(self):
        """(إعادة) بناء جدول الاختصارات من الإعدادات الحالية."""
        self.K = keys.load()
        # نصوص عناصر الكومبو فيها الاختصار، فلازم تتحدث مع أي تغيير
        try:
            if getattr(self, 'cMode', None) is not None:
                keep = self.cMode.GetSelection()
                _combo_items(self.cMode, self._tool_labels())
                if 0 <= keep < self.cMode.GetCount():
                    self.cMode.SetSelection(keep)
        except Exception as e:
            logs.catch(e, 'ui.apply_shortcuts.combo')
        acts = self._slot_actions()
        entries = []
        self._accel_map = {}
        self._accel_label = {}
        self._ids = {}
        self._id_slot = {}
        # لازم نحتفظ بمراجع أرقام الأوامر: wx.NewIdRef بيفك الرقم أول ما الكائن يتمسح،
        # ولو الرقم اتحرر الاختصار بيموت في صمت. ده كان سبب إن كل الاختصارات مش شغالة.
        self._idrefs = []
        for slot, spec in self.K.items():
            fn = acts.get(slot)
            if fn is None:
                continue
            parsed = self.parse_accel(spec)
            if not parsed:
                continue
            flags, code = parsed
            if not self._global_ok(flags, code):
            # مفتاح بلا معدّل زي المسافة وEnter وDelete بيفضل لعناصر الواجهة نفسها
                continue
            rid = wx.NewIdRef()
            self._idrefs.append(rid)
            self._ids[rid.GetId()] = fn
            self._accel_map[(flags, code)] = fn
            self._accel_label[(flags, code)] = slot
            self._id_slot[rid.GetId()] = slot
            entries.append(wx.AcceleratorEntry(flags, code, rid.GetId()))
        for n in range(len(tools.COMBO)):
            slot = 'tool%d' % (n + 1)
            if slot in self.K:
                parsed = self.parse_accel(self.K[slot])
                if not parsed:
                    continue
                flags, code = parsed
                rid = wx.NewIdRef()
                self._idrefs.append(rid)
                fn_tool = (lambda idx=n: self.set_tool(idx))
                self._ids[rid.GetId()] = fn_tool
                self._accel_map[(flags, code)] = fn_tool
                self._accel_label[(flags, code)] = slot
                self._id_slot[rid.GetId()] = slot
                entries.append(wx.AcceleratorEntry(flags, code, rid.GetId()))
        try:
        # لازم نحتفظ بمرجع الجدول: wx مش بيملكه، ولو اتمسح من الذاكرة
        # الاختصارات كلها بتتوقف في صمت من غير أي خطأ.
            self._accel_table = wx.AcceleratorTable(entries)
            self.SetAcceleratorTable(self._accel_table)
            logs.info('الاختصارات: %d اختصار متسجل' % len(entries))
        except Exception as e:
            logs.catch(e, 'ui.accels')
            logs.error('تعذّر تسجيل جدول الاختصارات: %s' % e)
        for wid, fn in self._ids.items():
            slot_name = self._id_slot.get(wid, '')
            self.Bind(wx.EVT_MENU, lambda e, f=fn, sn=slot_name: self._run(f, sn), id=wid)

    _EDIT_CODES = None

    def _accel_fallback(self, evt):
        """تنفيذ الاختصار من غير الاعتماد على جدول wx لوحده.

        بيرجع True لو نفّذ اختصار، وبيسيب المفتاح لباقي الواجهة لو مش اختصار.
        """
        try:
            code = evt.GetKeyCode()
            if code in (getattr(wx, 'WXK_ESCAPE', 27), getattr(wx, 'WXK_SPACE', 32),
            getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
            # دي مفاتيح العنصر اللي عليه التركيز: الإنتر بينفّذ الزرار،
            # والمسافة بتاعة المعاينة. مش اختصارات عامة تتخطّف.
                return False
            flags = 0
            if evt.ControlDown():
                flags |= getattr(wx, 'ACCEL_CTRL', 4)
            if evt.AltDown():
                flags |= getattr(wx, 'ACCEL_ALT', 1)
            if evt.ShiftDown():
                flags |= getattr(wx, 'ACCEL_SHIFT', 2)
            fn = getattr(self, '_accel_map', {}).get((flags, code))
            if fn is None:
                return False
            focus = None
            try:
                focus = wx.Window.FindFocus()
            except Exception as e:
                logs.catch(e, 'ui.accel_focus')
            text = getattr(wx, 'TextCtrl', None)
            if text is not None and isinstance(focus, text):
            # جوه حقل كتابة: Ctrl+A/C/V/X/Z/Y بتاعة التحرير مش اختصارات البرنامج
                if evt.ControlDown() and not evt.ShiftDown() and not evt.AltDown():
                    edits = self._EDIT_CODES
                    if edits is None:
                        edits = set(ord(c) for c in 'ACVXZY')
                        MainFrame._EDIT_CODES = edits
                    if code in edits:
                        return False
            self._run(fn, getattr(self, '_accel_label', {}).get((flags, code), ''))
            return True
        except Exception as e:
            logs.catch(e, 'ui.accel_fallback')
            return False

    def _global_ok(self, flags, code):
        """المفاتيح الذي تتحجز على الشاشة كلها: لازم يكون معاها Ctrl أو Alt أو Shift، أو مفتاح F."""
        if flags:
            return True
        base = getattr(wx, 'WXK_F1', 0)
        if not base:
            return False
        return base <= code <= base + 11


    def current_range(self):
        """(البداية، النهاية) بالثواني من نافذة المعاينة. (None, None) = المقطع كامل."""
        a, b = getattr(self, 'range_choice', (None, None)) or (None, None)
        if a is None or b is None:
            return None, None
        try:
            a = float(a)
            b = float(b)
        except Exception:
            return None, None
        if b <= a:
            return None, None
        return a, b

    def _destroy_panel(self, panel):
        """يهدم لوحة بأمان: لو مدمَّرة سابقًا يرجع بلا استثناء وبلا سطر خطأ."""
        if panel is None:
            return
        try:
            if panel.IsBeingDeleted():
                return
        except Exception:
        # كائن مدمَّر سلفًا: مفيش حاجة نعملها
            return
        steps = (('timers', lambda: panel.stop_timers() if hasattr(panel, 'stop_timers') else None),
        ('hide', panel.Hide),
        ('destroy', panel.Destroy))
        for step, fn in steps:
            try:
                fn()
            except RuntimeError:
            # التدمير المزدوج مش خطأ: الكائن راح خلاص، نكمل بصمت
                continue
            except Exception as e:
                logs.catch(e, 'ui.overlay.destroy.' + step)

    SHORTCUT_SAY = {
    'pickfile': 'تم فتح نافذة اختيار الملف.',
    'pickbook': 'تم فتح نافذة اختيار الكتاب.',
    'linkgo': 'تم بدء العمل على رابط يوتيوب.',
    'linkcancel': 'تم إلغاء لوحة الرابط.',
    'resultclose': 'تم إغلاق شاشة النتيجة.',
    'dlgclose': 'تم إغلاق النافذة.',
    'openlog': 'تم فتح مجلد السجل.',
    'shsave': 'تم حفظ الاختصارات.',
    'shreset': 'تمت استعادة الاختصارات الافتراضية.',
    'noticeopen': 'تم فتح الإشعار.',
    'updatefull': 'تم بدء تنزيل المثبت الكامل.',
    'modelget': 'تم بدء تنزيل النموذج المختار.',
    'previewrew': 'تم التأخير خمس ثوانٍ.',
    'previewfwd': 'تم التقديم خمس ثوانٍ.',
    'previewvolup': 'تم رفع مستوى الصوت.',
    'previewvoldown': 'تم خفض مستوى الصوت.',
    'ttstext': 'تم فتح نافذة إدخال النص.',
    'ttsretry': 'تمت إعادة المحاولة.',
    'copylog': 'تم نسخ السجل إلى الحافظة.',
    'report': 'تم نسخ التقرير إلى الحافظة.',
    'copyreport': 'تم نسخ التقرير إلى الحافظة.',
    'copytext': 'تم نسخ النص إلى الحافظة.',
    'savefolder': 'تم فتح مجلد الحفظ.',
    'outfold': 'تم فتح مجلد الحفظ.',
    'main': 'تم الانتقال إلى تبويب الرئيسية.',
    'settings': 'تم الانتقال إلى تبويب الإعدادات.',
    'modesel': 'تم الانتقال إلى نوع العملية.',
    'fmt': 'تم الانتقال إلى صيغة الحفظ.',
    'lang': 'تم الانتقال إلى اختيار اللغة.',
    'models': 'تم الانتقال إلى قائمة الملفات.',
    'tabs': 'تم الانتقال إلى شريط التبويبات.',
    'about': 'تم فتح نافذة عن البرنامج.',
    'whatsnew': 'تم فتح نافذة الجديد في هذا الإصدار.',
    'srcaudio': 'تم اختيار المصدر: مقطع صوتي.',
    'srcvideo': 'تم اختيار المصدر: مقطع فيديو.',
    'srclink': 'تم اختيار المصدر: رابط يوتيوب.',
    'srcfolder': 'تم اختيار المصدر: مجلد.',
    'stopnow': 'تم إيقاف العملية.',
    'stop': 'تم طلب إيقاف العملية، في انتظار التأكيد.',
    'devcontact': 'تم فتح نافذة التواصل مع المطوّر.',
    'suggest': 'تم فتح نافذة إرسال اقتراح.',
    'notices': 'تم فتح نافذة الإشعارات.',
    'telegram': 'تم فتح تيليجرام المطوّر.',
    'whatsapp': 'تم فتح واتساب المطوّر.',
    'gmail': 'تم فتح جيميل المطوّر.',
    'facebook': 'تم فتح فيسبوك المطوّر.',
    'ttsenter': 'يفتح مربع كتابة النص.',
    'ttsbook': 'يفتح اختيار كتاب نصي.',
    'ttsvoice': 'يختار الصوت.',
    'voicesay': 'بدأ تحويل النص إلى كلام.',
    'voiceplay': 'تم تشغيل الصوت المولَّد.',
    'voicesave': 'تم حفظ الصوت المولَّد في مجلد الحفظ.',
    'menuabout': 'تم فتح قائمة حول.',
    'shortcuts': 'تم فتح نافذة اختصارات البرنامج.',
    'guide': 'تم فتح دليل الاستخدام.',
    'modetoggle': 'تم تبديل نوع العملية.',
    'resultnext': 'تم الانتقال إلى العنصر التالي في شاشة النتيجة.',
    'resultprev': 'تم الانتقال إلى العنصر السابق في شاشة النتيجة.',
    'listen1': 'تم تشغيل سماع الصوت.',
    'listen2': 'تم تشغيل سماع الناتج الثاني.',
    'listen3': 'تم تشغيل سماع الأصل.',
    'zoom': 'تم تغيير حجم النافذة.',
    'confirmok': 'تمت الموافقة على رسالة البدء.',
    'confirmcancel': 'تم إلغاء رسالة البدء.',
    'quit': 'تم طلب إغلاق البرنامج.',
    'quality': 'تم الانتقال إلى جودة الصوت.',
    'savedir': 'تم الانتقال إلى مجلد الحفظ.',
    'voiceget': 'تم طلب تنزيل الصوت المختار أو حذفه.',
    'speed': 'تم الانتقال إلى سرعة الصوت.',
    'chk1': 'تم تبديل منع الجهاز من النوم.',
    'chk2': 'تم تبديل تأكيد الإغلاق أثناء العملية.',
    'chk3': 'تم الانتقال إلى ضبط مستوى الصوت.',
    'chk4': 'تم تبديل معاينة الثلاثين ثانية.',
    'chk5': 'تم تبديل الفتح مع ويندوز.',
    'chk6': 'تم تبديل العمل في الخلفية.',
    'chk7': 'تم تبديل الإعلان عن التحديث الجديد.',
    'chk8': 'تم تبديل التحقق التلقائي من التحديثات.',
    'chktashkeel': 'تم تبديل تشكيل النص قبل القراءة.',
    'srcsel': 'تم الانتقال إلى قائمة العملية.',
    'cvfrom': 'تم الانتقال إلى «من صيغة».',
    'cvto': 'تم الانتقال إلى «إلى صيغة».',
    'tool1': 'تم اختيار فصل الصوت عن الموسيقى.',
    'tool2': 'تم اختيار فصل التراكات.',
    'tool3': 'تم اختيار إزالة الصدى.',
    'tool4': 'تم اختيار إزالة التردد.',
    'tool5': 'تم اختيار إزالة الأنفاس.',
    'tool6': 'تم اختيار إزالة الصمت.',
    'tool7': 'تم اختيار إزالة الضجيج.',
    'tool8': 'تم اختيار تفريغ الصوت إلى نص.',
    'tool9': 'تم اختيار التصحيح الاسترشادي للتلاوة.',
    'tool10': 'تم اختيار تحويل النص إلى كلام.',
    'tool11': 'تم اختيار تحويل الصيغ.',
    'tool12': 'تم اختيار الأداة رقم 12.',

    'start': 'بدأت العملية.',
    'repeat': 'بدأت العملية من جديد.',
    'save1': 'تم الحفظ في مجلد الحفظ.',
    'save2': 'تم الحفظ في مجلد الحفظ.',
    'save3': 'تم الحفظ في مجلد الحفظ.',
    'savetext': 'تم حفظ النص في مجلد الحفظ.',
    'saveas': 'تم الحفظ باسم في مجلد الحفظ.',
    'savesettings': 'تم حفظ الإعدادات.',
    'cancelsettings': 'تم إلغاء التغييرات والرجوع للقيم المحفوظة.',
    'update': 'تم فتح التحقق من التحديثات.',
    'preview': 'تم فتح معاينة النتيجة.',
    'recent': 'تم فتح قائمة آخر الملفات.',
    }

    def _slot_name(self, slot):
        """اسم الاختصار المنطوق من جدول الاختصارات، مثل «بدء العملية»."""
        try:
            row = keys.by_slot().get(str(slot or '')) or {}
            name = str(row.get('func') or '')
            if name:
                return name
        except Exception as e:
            logs.catch(e, 'ui.slot_name')
        return str(slot or '')

    def _run(self, fn, slot=''):
        """تنفيذ اختصار من جدول الاختصارات، وكل اختصار له أثر مقروء على الشاشة.

        لو الوظيفة ما كتبتش أي رسالة حالة، بنكتب اسم الاختصار بنفسه، عشان
        العميل ما يبقاش عنده اختصار صامت.
        """
        # الاختصار ممكن يوصل من مسارين (جدول الاختصارات والخطاف الاحتياطي):
        # ينفّذ مرة واحدة، والتاني يتجاهل
        now = time.time()
        key = slot or '-'
        seen = getattr(self, '_run_seen', None)
        if seen is None:
            seen = {}
            self._run_seen = seen
        if now - float(seen.get(key, 0.0)) < 0.4:
            logs.info('اختصار مكرر: تم تجاهل التنفيذ المكرر | الاختصار=%s' % key)
            return False
        seen[key] = now
        before = getattr(self, '_last_status', '')
        self._announced = False
        try:
            fn()
        except Exception as e:
            logs.catch(e, 'ui.accel.run')
            self.announce(t('الاختصار هذا ليس متاح الآن.'), focus=True)
            return
        after = getattr(self, '_last_status', '')
        # ما فيش اختصار صامت: لو الفعل نفسه ما أعلنش، نعلن اسم الاختصار
        if after == before and not getattr(self, '_announced', False):
            name = ''
            try:
                name = self._slot_name(slot) if slot else ''
            except Exception as e:
                logs.catch(e, 'ui.accel.name')
            said = self.SHORTCUT_SAY.get(slot, '') if slot else ''
            logs.info('اختصار: %s | الاسم=%s | النص=%s'
            % (slot or '-', name or '-', said or '-'))
            if said:
                self.announce(t(said))
            elif name:
                self.announce(t(name))
            else:
                self.announce(t('تم التنفيذ.'))
        try:
            logs.info('اختصار: %s | %s' % (slot or '-', keys.label(slot) if slot else '-'))
        except Exception as e:
            logs.catch(e, 'ui.accel.log')

    def _shown(self, w):
        """هل العنصر ظاهر فعلاً؟ لازم هو وكل أبوه وأجداده ظاهرين.

        ويندوز بيسيب علامة الظهور على الابن حتى لو أبوه مخفي، فالسؤال
        «IsShown» لوحده بيرجّع صح لعناصر مش موجودة على الشاشة.
        """
        cur = w
        while cur is not None:
            try:
                if not cur.IsShown():
                    return False
            except Exception:
                return False
            try:
                cur = cur.GetParent()
            except Exception:
                return True
        return True

    def _page_children(self, page):
        """كل العناصر القابلة للتركيز جوه صفحة، بترتيب إنشائها.

        أي عنصر مخفي — أو جوه حاوية مخفية — ما يدخلش الترتيب خالص،
        وكل اللي جواه كمان بيتخطّى.
        """
        out = []
        try:
            def walk(w):
                for ch in w.GetChildren():
                    if not self._shown(ch):
                        continue
                    try:
                        if ch.AcceptsFocus() and ch.IsEnabled():
                            out.append(ch)
                    except Exception:
                        pass
                    walk(ch)
            walk(page)
        except Exception as e:
            logs.catch(e, 'ui.page_children')
        return out

    def on_notebook_key(self, evt):
        """أسهم شريط التبويبات: يمين/شمال للتبويبات، وتحت/فوق للدخول والخروج من الصفحة."""
        try:
            code = evt.GetKeyCode()
            left = getattr(wx, 'WXK_LEFT', 314)
            right = getattr(wx, 'WXK_RIGHT', 316)
            up = getattr(wx, 'WXK_UP', 315)
            down = getattr(wx, 'WXK_DOWN', 317)
            if code in (left, right):
                n = self.notebook.GetPageCount()
                if n:
                    i = self.notebook.GetSelection()
                    j = i + (1 if code == right else -1)
                    # مفيش لفّ دايرة: عند أول تبويب ما نروحش لآخر واحد والعكس
                    if j < 0 or j >= n:
                        self.announce(t('لا يوجد تبويب آخر في هذا الاتجاه.'))
                        return
                    self.notebook.SetSelection(j)
                    self.notebook.SetFocus()
                    self.announce(t('تبويب ') + self.notebook.GetPageText(j))
                return
            page = self.notebook.GetCurrentPage()
            kids = self._page_children(page) if page is not None else []
            # فوق وتحت ما بيبدّلوش تبويب أبدًا: بينقلوا جوّه محتوى التبويب بس
            if code == down:
                if kids:
                    kids[0].SetFocus()
                return
            if code == up:
                if kids:
                    kids[-1].SetFocus()
                return
        except Exception as e:
            logs.catch(e, 'ui.notebook_key')
        evt.Skip()

    def _combo_key(self, evt):
        """جوه الكومبو: فوق/تحت بس بيغيّروا الاختيار، ويمين/شمال ما بيعملوش شيء."""
        try:
            code = evt.GetKeyCode()
            if code in (getattr(wx, 'WXK_LEFT', 314), getattr(wx, 'WXK_RIGHT', 316)):
                return
        except Exception as e:
            logs.catch(e, 'ui.combo_key')
        evt.Skip()

    def _combo_focus(self, evt):
        """لما التركيز يوصل كومبو: مفيش نطق — القارئ بيعلن العنصر بنفسه.

        السطر بيتكتب في السجل عشان نتأكد إن الكبت اشتغل.
        """
        try:
            w = evt.GetEventObject()
            self._mute_combo_announce(w, 'تركيز كومبو')
        except Exception as e:
            logs.catch(e, 'ui.combo_focus')
        evt.Skip()

    def _wire_combos(self):
        """بيربط كل كومبو بوكس في الشاشة بقواعد الأسهم وقول العنصر المختار."""
        combos = [getattr(self, n, None) for n in
        ('cSep', 'cMode', 'cCvV', 'cCvA', 'cFmt', 'cQ',
        'cLang')]
        for w in combos:
            if w is None:
                continue
            try:
                w.Bind(wx.EVT_KEY_DOWN, self._combo_key)
                w.Bind(wx.EVT_SET_FOCUS, self._combo_focus)
            except Exception as e:
                logs.catch(e, 'ui.wire_combo')

    def focus_main(self, w):
        """تركيز عنصر في تبويب الرئيسية من اختصار."""
        try:
            if getattr(self, '_modal_open', False):
                return
            self.notebook.SetSelection(TAB_MAIN)
            w.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.focus_main')

    def on_link_key(self, evt):
        """Enter جوه خانة الرابط يبدأ الفصل، وأي مفتاح مرة أخرى يفضل مثل ما هو."""
        try:
            if evt.GetKeyCode() in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
                self.on_link_go()
                return
        except Exception as e:
            logs.catch(e, 'ui.link_key')
        evt.Skip()

    def focus_ctrl(self, w):
        try:
            self.notebook.SetSelection(TAB_SET)
            w.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.focus_ctrl')

    def on_focus_tabs(self, evt=None):
        try:
            self.notebook.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.focus_tabs')


    def on_zoom(self, evt=None):
        try:
            self.Maximize(not self.IsMaximized())
        except Exception as e:
            logs.catch(e, 'ui.zoom')

    def play_result(self, index):
        if len(self.res_files) > index:
            ok, why = win.play(self.res_files[index])
            if not ok:
                self.announce(t('ليس قادر أشغل المقطع: ') + why, focus=True)

    def cycle_result(self, step):
        """النتيجة التالية أو السابقة: بيسمّعها ويقول اسمها."""
        files = [f for f in (self.res_files or []) if os.path.isfile(f)]
        if not files:
            if self.res_files:
            # المسارات موجودة في القائمة لكن الملفات اختفت من القرص
                self.announce(t('ملفات النتيجة لم تعد موجودة على القرص. أعد تنفيذ العملية.'),
                focus=True)
            else:
                self.announce(t('لا يوجد نتيجة تتسمع.'), focus=True)
            return
        i = int(getattr(self, 'res_index', 0) or 0) + int(step)
        if i < 0:
            i = len(files) - 1
        if i >= len(files):
            i = 0
        self.res_index = i
        name = os.path.basename(files[i])
        self.announce(t('النتيجة %d من %d: ') % (i + 1, len(files)) + name, focus=True)
        self.play_result(i)

    def tts_action(self, what):
        """اختصارات نافذة الأصوات: تحويل، معاينة، حفظ. بتشتغل على النافذة المفتوحة."""
        dlg = getattr(self, 'tts_dlg', None)
        if dlg is None:
            self.announce(t('لا توجد شاشة أصوات مفتوحة.'),
            focus=True)
            return
        try:
            if what == 'say':
                dlg.on_generate()
            elif what == 'play':
                dlg.toggle_play()
            elif what == 'save':
                dlg.on_save()
        except Exception as e:
            logs.catch(e, 'ui.tts_action')

    def on_mode_toggle(self, evt=None):
        """اختصار «فصل الصوت عن الموسيقى»: يختار هذه الأداة من القائمة."""
        self.set_tool(0)

    def current_tool(self):
        i = self.cMode.GetSelection()
        return tools.COMBO[i if i >= 0 else 0]

    def set_tool(self, idx):
        if 0 <= idx < len(tools.COMBO):
            self.cMode.SetSelection(idx)
            self.on_tool_change(None)

    def set_src(self, idx):
        self.cSep.SetSelection(idx)
        self.on_src_change(None)

    def set_src_key(self, key):
        """اختيار المصدر بالمفتاح (audio / video / link / folder)."""
        self.set_src(src_index(key))

    def current_src(self):
        """نوع المصدر المختار، بالمفتاح ليس بالرقم."""
        return src_key(self.cSep.GetSelection())

    def current_target(self):
        """صيغة التحويل المختارة (لأداة تحويل الصيغ بس)."""
        tool = self.current_tool()
        if tool.get('op') != 'convert':
            return tools.CONVERT_TARGETS[0]
        want = 'video' if self.cCvA.GetSelection() <= 0 else 'audio'
        try:
            video_on = self.cCvV.IsShown() and self.cCvV.GetSelection() >= 0
        except Exception:
            video_on = False
        if video_on:
            items = [x for x in tools.CONVERT_TARGETS if x['kind'] == 'video']
            i = self.cCvV.GetSelection()
            return items[i] if 0 <= i < len(items) else items[0]
        items = [x for x in tools.CONVERT_TARGETS if x['kind'] == 'audio']
        i = self.cCvA.GetSelection()
        return items[i] if 0 <= i < len(items) else items[0]

    def _apply_settings(self):
        s = settings.load()
        lang = s.get('lang')
        if lang not in ('ar', 'en'):
            lang = 'ar'
            settings.set('lang', 'ar')
        texts.set_lang(lang)
        self.cLang.SetSelection(1 if s.get('lang') == 'en' else 0)
        idx = 0
        for i, tool in enumerate(tools.COMBO):
            if tool['key'] == s.get('tool'):
                idx = i
        self.cMode.SetSelection(idx)
        srcs = list(SRC_KEYS)
        want_src = s.get('src')
        if want_src == 'link':
        # وضع الرابط مش بيتفتح لوحده مع بدء التشغيل
            want_src = 'audio'
            settings.set('src', 'audio')
        self.cSep.SetSelection(src_index(want_src))
        self._sync_src_button()
        # مجلد الحفظ زي ما هو في الإعدادات بالحرف: ممنوع أي استبدال صامت.
        # لو المجلد مش متاح دلوقتي (فلاشة مش موصولة مثلًا) بنعرضه زي ما هو،
        # والفحص الحقيقي بيحصل وقت الحفظ نفسه.
        out = str(s.get('saveDir') or '')
        # ٢.٣.١٩٤: سطر واحد صريح بمسار الحفظ، بدل ما التشخيص يطبع اسم الزر
        logs.info('مجلد الحفظ من الإعدادات: %s' % (out or '(غير محدد)'))
        self.show_save_dir(out)
        self._dir_picked = False
        if out and not os.path.isdir(out):
        # ٢.٣.١٩٩: رسالة عربية واضحة وقت فتح الشاشة، قبل أي عملية
            msg = (t('مجلد الحفظ غير متاح الآن: ') + out
            + t('. اختر مجلدًا آخر قبل أي عملية.'))
            logs.info('مجلد الحفظ غير متاح الآن: %s' % out)
            try:
                self.announce(msg, focus=True)
            except Exception as e:
                logs.catch(e, 'ui.load.savedir.say')
        fmts = ['WAV', 'FLAC', 'MP3', 'OGG']
        self.cFmt.SetSelection(fmts.index(s.get('fmt')) if s.get('fmt') in fmts else 0)
        q = ['high', 'mid', 'low']
        self.cQ.SetSelection(q.index(s.get('quality')) if s.get('quality') in q else 1)
        for chk, key in ((self.chkAwake, 'keepAwake'), (self.chkClose, 'confirmClose'),
        (self.chkTray, 'runInBackground'), (self.chkUpdNotify, 'updNotify'),
        (self.chkUpdAuto, 'updAutoCheck')):
            if chk is None:
                continue
            chk.SetValue(settings.flag(key))
        self.chkStartup.SetValue(win.startup_get() if os.name == 'nt' else False)
        try:
            self.chkDay.SetValue(str(s.get('theme') or 'dark').strip().lower() == 'light')
        except Exception as e:
            logs.catch(e, 'ui.load.theme')
        # ٢.٣.١٩٩: السرعة واللغة تُقرآن من الإعدادات، والحفظ ما يكتبش قيمة افتراضية
        try:
            _sp = int(str(s.get('ttsSpeed') or '150'))
        except Exception as e:
            logs.catch(e, 'ui.load.speed')
            _sp = 100
        try:
            self.tbSpeed.SetValue(max(75, min(200, _sp)))
        except Exception as e:
            logs.catch(e, 'ui.load.speed.set')
        try:
            self.cLang.SetSelection(1 if str(s.get('lang') or 'ar') == 'en' else 0)
        except Exception as e:
            logs.catch(e, 'ui.load.lang')
        self._mark('voices')
        self.refresh_tashkeel()
        self._mark('tashkeel')
        self._sync()
        self._apply_tray()
        self._mark('tray')

    def on_save_settings(self, evt=None):
    # مجلد الحفظ من المتغير الداخلي فقط — ممنوع أي قراءة من حقل العرض.
    # الحقل بيعرض اسم المجلد وحده، فلو اتقري كان المسار الكامل بيضيع.
        out = str(getattr(self, '_save_dir', '') or '').strip()
        source = 'المتغير الداخلي'
        logs.info('حفظ الإعدادات: saveDir=%s | المصدر=%s' % (out or '(غير محدد)', source))
        if not out:
            self.announce(t('مجلد الحفظ غير محدد.'), focus=True)
            return
        if not os.path.isabs(out):
        # مسار مش كامل = قيمة تالفة: ما نكتبهاش في الإعدادات ولا نغيّر الصح
            logs.error('حفظ الإعدادات: مجلد حفظ غير كامل المسار، اترفض: %r' % out)
            self.announce(t('مسار مجلد الحفظ غير صالح: ') + out + ' — ' +
            t('اختر المجلد من زر التغيير.'), focus=True)
            return
        try:
            os.makedirs(out, exist_ok=True)
        except Exception as e:
            self.announce(t('تعذّر استخدام مجلد الحفظ هذا: ') + errtext.arabic(e), focus=True)
            return
        pairs = {
        'tool': self.current_tool()['key'],
        'src': self.current_src(),
        'saveDir': out,
        'fmt': ['WAV', 'FLAC', 'MP3', 'OGG'][max(0, self.cFmt.GetSelection())],
        'quality': ['high', 'mid', 'low'][max(0, self.cQ.GetSelection())],
        'keepAwake': '1' if self.chkAwake.GetValue() else '0',
        'confirmClose': '1' if self.chkClose.GetValue() else '0',
        'runInBackground': '1' if self.chkTray.GetValue() else '0',
        'updNotify': '1' if self.chkUpdNotify.GetValue() else '0',
        'updAutoCheck': '1' if self.chkUpdAuto.GetValue() else '0',
        'lang': 'en' if self.cLang.GetSelection() == 1 else 'ar',
        'ttsSpeed': str(self.tbSpeed.GetValue()),
        'theme': 'light' if self.chkDay.GetValue() else 'dark',
        'voice': ttsengine.pick_voice(settings.get('voice')),
        }
        old_lang = settings.get('lang')
        settings.set_many(pairs)
        apply_appearance()
        self._dir_picked = False # الاختيار اتثبت في الإعدادات
        if os.name == 'nt':
            want = bool(self.chkStartup.GetValue())
            if want != win.startup_get():
                ok, why = win.startup_set(want)
                if not ok:
                    self.announce(t('تعذّر تعديل التشغيل مع ويندوز: ') + why, focus=True)
                    return
        self._apply_tray()
        self.announce(t('حُفظت الإعدادات.'), focus=True)
        self.notebook.SetSelection(TAB_MAIN)
        if old_lang != pairs['lang']:
            d = wx.MessageDialog(self,
            t('تغيير اللغة يحتاج إعادة تشغيل البرنامج.\nتعيد التشغيل الآن؟'),
            t('إعادة التشغيل'),
            wx.YES_NO | wx.YES_DEFAULT | wx.ICON_QUESTION)
            ans = d.ShowModal()
            d.Destroy()
            if ans == wx.ID_YES:
                if win.restart():
                    wx.CallAfter(self.Destroy)
                    return
                self.announce(t('لم يُعَد تشغيل البرنامج.'),
                focus=True)
                return
            self.announce(t('اللغة الجديدة تظهر بعد إعادة تشغيل البرنامج.'),
            focus=True)

    def on_cancel_settings(self, evt=None):
        self._apply_settings()
        self.notebook.SetSelection(TAB_MAIN)
        self.announce(t('اتلغت التغييرات، ورجعت القيم المحفوظة.'), focus=True)

    def model_entries(self):
        """كل نموذج تحت اسم الأداة اللي بتنزّله، بترتيب كومبو الأدوات بالحرف.

        الأصوات ليست هنا: لها كومبو خاص بها في الإعدادات.
        نموذج الفصل الأساسي جزء من البرنامج، لا يظهر ولا يُحذف.
        """
        d = models.model_dir()
        out = []
        base = models.SEP
        out.append({'label': t('ملف الفصل الأساسي'), 'path': os.path.join(d, base['file']),
        'base': True, 'size': base['size'] + base['ysize'], 'dir': False,
        'items': [{'name': base['file'], 'size': base['size'],
        'sha256': base.get('sha'), 'store': True},
        {'name': base['yaml'], 'size': base['ysize'],
        'sha256': base.get('ysha'), 'store': True}]})
        # ٢.٣.١٩٩: الترتيب مثل كومبو الأدوات: فصل التراكات، إزالة الصدى،
        # إزالة التردد، إزالة الأنفاس، إزالة الضجيج، التفريغ، التلاوة
        out.append({'label': t('فصل التراكات'),
        'path': os.path.join(d, models.STEMS6['file']),
        'base': False, 'size': models.STEMS6.get('size', 0), 'dir': False,
        'key': 'stems6'})
        for _key in ('dereverb', 'breath'):
            m = models.CLEANUP.get(_key) or {}
            if not m:
                continue
            out.append({'label': t(m.get('label') or _key),
            'path': os.path.join(d, m['file']),
            'base': False, 'size': m['size'] + m['ysize'], 'dir': False,
            'key': _key})
        out.append({'label': t('إزالة التردد'), 'path': os.path.join(d, models.MOSSFORMER['file']),
        'base': False, 'size': models.MOSSFORMER['size'], 'dir': False,
        'key': 'dereverb2'})
        out.append({'label': t('إزالة الضجيج'), 'path': os.path.join(d, models.DEEP_FILTER['file']),
        'base': False, 'size': models.DEEP_FILTER['size'], 'dir': False,
        'key': 'denoise'})
        out.append({'label': t('تفريغ الصوت إلى نص'),
        'path': models.stt_dir(), 'base': False,
        'size': sum(i['size'] for i in models.stt_items()), 'dir': True,
        'key': 'transcribe'})
        out.append({'label': t('التصحيح الاسترشادي للتلاوة — محرك التفريغ'),
        'path': models.recite_dir(), 'base': False,
        'size': sum(int(row[1]) for row in models.RECITE['files']),
        'dir': True, 'key': 'recite'})
        out.append({'label': t('التصحيح الاسترشادي للتلاوة — نص القرآن'),
        'path': os.path.join(models.paths.models_dir(), 'quran',
        models.QURAN_DATA['name']),
        'base': False, 'size': models.QURAN_DATA['size'], 'dir': False,
        'key': 'recite'})
        out.append({'label': t('التصحيح الاسترشادي للتلاوة — الغنة والقلقلة'),
        'path': models.tajweed_dir(), 'base': False,
        'size': sum(i['size'] for i in models.tajweed_items()), 'dir': True,
        'items': models.tajweed_items()})
        try:
            _members = ttsengine.bundle_members()
            out.append({'label': t('ملف تحويل النص إلى كلام'),
            'path': models.pack_dir(ttsengine.GG_BUNDLE['dir']),
            'base': False, 'dir': True,
            'size': sum(int(i.get('size') or 0) for i in _members),
            'items': _members, 'key': 'tts'})
        except Exception as e:
            logs.catch(e, 'ui.models.tts')
        return out

    def model_sizes_bg(self):
        """قياس أحجام النماذج على القرص في الخلفية، مرة لكل تشغيل.

        القياس على خيط الواجهة كان يوقف الإقلاع ٦٥ ثانية عند المستخدم.
        """
        def work():
            sizes = {}
            try:
                for row in self.model_entries():
                    p = str(row.get('path') or '')
                    if p and os.path.exists(p):
                        sizes[p] = _path_bytes(p)
            except Exception as e:
                logs.catch(e, 'ui.sizes.thread')
            try:
                settings.set('modelSizes', sizes)
            except Exception as e:
                logs.catch(e, 'ui.sizes.save')
            logs.info('أحجام النماذج: انتهى القياس في الخلفية | %d مسارًا' % len(sizes))
            try:
                wx.CallAfter(self._sizes_ready)
            except Exception as e:
                logs.catch(e, 'ui.sizes.callafter')
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            logs.catch(e, 'ui.sizes')

    def _sizes_ready(self):
        """بعد قياس الأحجام: لا شاشة ملفات، فلا شيء يتحدّث."""
        return


    def refresh_tashkeel(self, evt=None):
        try:
            from . import tashkeel as _tash_c
            miss = _tash_c.model_missing()
            mb = models.plan_bytes(_tash_c.model_items()) / (1024.0 * 1024.0)
            label = '%s — %.0f %s' % (t('نموذج التشكيل'), mb, t('ميجا'))
            if miss:
                action = t('تنزيل')
                action_name = t('تنزيل نموذج التشكيل')
            else:
                action = t('حذف')
                action_name = t('حذف نموذج التشكيل')
            if getattr(self, 'tts_dlg', None) is not None:
                self.tts_dlg.refresh_tashkeel()
        except Exception as e:
            logs.catch(e, 'ui.refresh_tashkeel')

    def on_tashkeel_action(self, evt=None):
        try:
            from . import tashkeel as _tash_m
            miss = _tash_m.model_missing()
            if miss:
                mb = models.plan_bytes(miss) / (1024.0 * 1024.0)
                d = wx.MessageDialog(self, t('نموذج التشكيل يحتاج تنزيل %.0f ميجا.\nأبدأ التنزيل؟') % mb,
                t('تنزيل'), wx.YES_NO | wx.YES_DEFAULT | wx.ICON_QUESTION)
                if d.ShowModal() != wx.ID_YES:
                    d.Destroy()
                    return
                d.Destroy()
                self.pending = None
                self.dl = download.Job(miss, models.tashkeel_dir())
                self.dl.start()
                self.dl_started = time.time()
                self.dl_said = -1
                self.last_pct = -1
                self.gauge.SetValue(0)
                self._sync()
                self.timer.Start(500)
                try:
                    self._show_actions(running=True)
                except Exception as e:
                    logs.catch(e, 'ui.tashkeel_download.actions')
                self.announce(t('بدأ تنزيل نموذج التشكيل. الحجم %.0f ميجا.') % mb,
                focus=True)
            else:
                d = wx.MessageDialog(self, t('تحذف نموذج التشكيل من الجهاز؟'), t('حذف'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                if d.ShowModal() != wx.ID_YES:
                    d.Destroy()
                    return
                d.Destroy()
                import shutil
                tdir = models.tashkeel_dir()
                try:
                    if os.path.isdir(tdir):
                        shutil.rmtree(tdir)
                    else:
                        logs.info('حذف التشكيل: المسار=%s | النتيجة=غير موجود أصلًا' % tdir)
                except Exception as e:
                    logs.catch(e, 'ui.tashkeel_del')
                self.announce(t('اتحذف نموذج التشكيل.'), focus=True)
                self.refresh_tashkeel()
        except Exception as e:
            logs.catch(e, 'ui.on_tashkeel_action')

    def on_restart(self, evt=None):
        """إعادة تشغيل البرنامج: بنفتح نسخة جديدة بنفس طريقة التشغيل وبعدها نُغلق هذه النسخة."""
        try:
            exe = paths.pythonw_exe()
            root = paths.app_root()
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            # بنشغّل ملف البرنامج نفسه، مش -m alf: بايثون المحمول عنده
            # python311._pth مش بيحط مجلد البرنامج على المسار، فـ-m بيفشل.
            subprocess.Popen([exe, os.path.join(root, 'alfareed.pyw')], cwd=root,
            creationflags=flags, close_fds=True)
            self.announce(t('بجيب البرنامج من جديد.'), focus=True)
            self._quitting = True
            wx.CallAfter(self.Close)
        except Exception as e:
            logs.catch(e, 'ui.restart')
            self.announce(t('تعذّر إعادة تشغيل البرنامج: ') + errtext.arabic(e), focus=True)

    def _two_installs_note(self):
        """لو البرنامج قائم من مجلد غير مجلد التثبيت المسجل: نقولها بالعربي ونكتبها."""
        try:
            if not getattr(self, '_two_installs', False):
                return
            loc = win.install_location()
            msg = (t('تنبيه: البرنامج يعمل من مجلد، والتحديثات تُكتب في مجلد آخر.')
            + '\n' + t('مجلد التشغيل: ') + paths.app_root()
            + '\n' + t('مجلد التحديثات: ') + (loc or t('غير مسجل'))
            + '\n' + t('لكي يصل التحديث، افتح البرنامج من مجلد التحديثات.'))
            self.announce(msg, focus=True)
            dlg = dialogs.TextView(self if self.IsShown() else None,
            t('توجد نسختان من البرنامج'), msg, t('إغلاق'),
            name=t('توجد نسختان من البرنامج'))
            dlg.Show()
        except Exception as e:
            logs.catch(e, 'ui.two_installs')

    def _old_copy_offer(self):
        """لو فيه نسخة قديمة على الجهاز، نسأل عن مسحها مرة واحدة عند الفتح."""
        try:
            items = win.old_copies()
            if not items:
                return
            logs.info('نسخة قديمة موجودة: ' + ' | '.join(items))
            self.on_clean_old()
        except Exception as e:
            logs.catch(e, 'ui.old_copy_offer')

    def on_clean_old(self, evt=None):
        items = win.old_copies()
        if not items:
            self.announce(t('لا يوجد نسخة قديمة على الجهاز.'), focus=True)
            return
        d = wx.MessageDialog(self, t('يوجد نسخة قديمة سيتم حذفها حتى يعمل البرنامج بشكل صحيح')
        + '\n' + '\n'.join(items), t('نسخة قديمة'),
        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        ans = d.ShowModal()
        d.Destroy()
        if ans != wx.ID_YES:
            self.announce(t('اتلغى.'), focus=True)
            return
        done, failed = win.delete_copies(items)
        if failed:
            self.announce(t('اتحذف %d، وفشل %d. هذه الملفات تحتاج صلاحيات مسؤول.')
            % (len(done), len(failed)), focus=True)
        else:
            self.announce(t('اتحذفت النسخة القديمة.'), focus=True)

    def on_about(self, evt=None):
        body = '\n'.join([texts.ABOUT[0].replace('برنامج الفريد', 'برنامج %s %s' % (version.APP_NAME, version.APP_VERSION))]
        + texts.ABOUT[1:])
        dlg = dialogs.TextView(self, t('عن البرنامج'), body, t('موافق'), name=t('عن البرنامج'),
        size=(720, 360), button_name=t('موافق'))
        dlg.ShowModal()

    def on_whatsnew(self, evt=None):
        dialogs.TextView(self, t('الجديد في آخر إصدار'), texts.FEATURES, t('إغلاق'),
        name=t('الجديد في آخر إصدار')).ShowModal()

    def on_guide(self, evt=None):
        body = texts.GUIDE + '\n\n' + t('اختصارات البرنامج') + ':\n' + self.shortcuts_text()
        dialogs.TextView(self, t('دليل الاستخدام'), body, t('إغلاق الدليل'),
        name=t('دليل الاستخدام')).ShowModal()

    def on_notices(self, evt=None):
        """شاشة الإشعارات: قائمة غير المقروء، وفتح إشعار يعلّمه مقروءًا فيختفي."""
        rows = self.notices_unread()
        if not rows:
            dialogs.TextView(self, t('الإشعارات'), t('لا يوجد إشعارات جديدة.'),
            t('إغلاق'), name=t('الإشعارات'),
            size=(760, 460)).ShowModal()
            return
        dlg, _ = self._run_child(
        lambda: dialogs.NoticesDialog(self, rows, on_read=self.mark_notice_read))
        _safe_destroy(dlg, 'ui.notices.destroy')

    def _inbox_file(self):
        return os.path.join(paths.data_dir(), 'notices-inbox.txt')

    def _inbox_lines(self):
        """كل الردود والإشعارات الذي وصلت من المطور ومحفوظة عندنا."""
        try:
            p = self._inbox_file()
            if not os.path.isfile(p):
                return []
            with open(p, encoding='utf-8', errors='replace') as f:
                return [x for x in f.read().splitlines() if x.strip()]
        except Exception as e:
            logs.catch(e, 'ui.inbox_lines')
            return []

    def _inbox_append(self, lines):
        """بيضيف ردود جديدة للملف المحلي، وبيسيب آخر ٢٠٠ بس."""
        try:
            if not lines:
                return
            p = self._inbox_file()
            all_lines = self._inbox_lines() + [str(x) for x in lines if str(x).strip()]
            if len(all_lines) > 200:
                all_lines = all_lines[-200:]
            tmp = p + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write('\n'.join(all_lines) + '\n')
            os.replace(tmp, p)
        except Exception as e:
            logs.catch(e, 'ui.inbox_append')

    def _notices_read(self):
        """بصمات ما فُتح من الإشعارات، فلا يعود يُعرض."""
        try:
            return set(str(x) for x in (settings.get('noticesRead') or []))
        except Exception:
            return set()

    def mark_notice_read(self, text):
        """إشعار فُتح: يُعلَّم مقروءًا ويختفي من القائمة."""
        try:
            key = inbox_key(text)
            if not key:
                return
            read = [str(x) for x in (settings.get('noticesRead') or [])]
            if key not in read:
                read.append(key)
            settings.set('noticesRead', read[-300:])
            logs.info('إشعارات: فُتح إشعار واختفت من القائمة')
        except Exception as e:
            logs.catch(e, 'ui.notice_read')

    def inbox_new(self):
        """الردود الذي لم يُفتح بعد."""
        read = self._notices_read()
        return [x for x in self._inbox_lines() if inbox_key(x) not in read]

    def notices_unread(self):
        """كل الإشعارات غير المقروءة: ردود المطور وإشعارات الموقع، بلا تكرار."""
        read = self._notices_read()
        rows = []
        for txt in list(self.inbox_new()) + list(self.notices_list()):
            if inbox_key(txt) in read or txt in rows:
                continue
            rows.append(txt)
        return rows

    def mark_inbox_shown(self):
        try:
            settings.set('inboxShown', str(len(self._inbox_lines())))
        except Exception as e:
            logs.catch(e, 'ui.mark_inbox_shown')

    def poll_inbox(self, quiet=True):
        """بيقرا صندوق ردود المطور في الخلفية."""
        def work():
            try:
                res = bridge.inbox()
            except Exception as e:
                logs.catch(e, 'ui.poll_inbox.thread')
                return
            wx.CallAfter(self._got_inbox, res)
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            logs.catch(e, 'ui.poll_inbox')

    def register_bg(self):
        """تسجيل التثبيت في الخلفية عند بدء التشغيل، بلا أي إزعاج للمستخدم."""
        def work():
            try:
                bridge.register_startup()
            except Exception as e:
                logs.catch(e, 'ui.register.thread')
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            logs.catch(e, 'ui.register')

    def _got_inbox(self, res):
        """وصلت نتيجة قراءة الصندوق: بنحفظ الـcursor والردود، وبنعلن بالصوت."""
        try:
            res = res or {}
            if not res.get('ok'):
                err = str(res.get('error') or '')
                if err == 'http_401':
                # الاعتماد ما يتمسحش: مسحه كان بيخلي كل تشغيل يسجّل تسجيلًا
                # كاملًا من جديد. يُترك كما هو، وتُعاد المحاولة في التشغيل القادم.
                    logs.info('صندوق المطور: الاعتماد مرفوض (401)؛ يُترك الاعتماد كما هو، '
                    'وتُعاد المحاولة في التشغيل القادم')
                    return
                if err and err not in ('no_cred', 'no_connection'):
                    logs.info('لم تنجح قراءة صندوق المطور: ' + err)
                return
            try:
                settings.set('botCursor', str(int(res.get('cursor') or 0)))
            except Exception as e:
                logs.catch(e, 'ui.got_inbox.cursor')
            items = [str(x.get('text') or '').strip() for x in (res.get('items') or [])]
            items = [x for x in items if x]
            if not items:
                return
                # لا يُعرض ولا يُعلَن شيء اتعرض قبل كده، حتى لو الخادم أعاد نفس العنصر
            try:
                seen = [str(x) for x in (settings.get('botSeen') or [])]
            except Exception:
                seen = []
            fresh, seen = inbox_fresh(items, seen)
            try:
                settings.set('botSeen', seen)
            except Exception as e:
                logs.catch(e, 'ui.got_inbox.seen')
            if len(fresh) < len(items):
                logs.info('صندوق المطور: %d عنصرًا مكررًا اترمى' % (len(items) - len(fresh)))
            items = fresh
            if not items:
                return
            self._inbox_append(items)
            if len(items) <= 3:
                say = (t('رسالة من المطور، وهي في نافذة الإشعارات: ') + ' — '.join(items))
            else:
                say = t('وصلتك رسائل من المطور، وهي في نافذة الإشعارات.')
            self.announce(say)
            # ممنوع فتح نافذة تلقائيًا بعد أول دخول: الرسالة تبقى في شاشة الإشعارات
            logs.info('إشعارات: وصل %d إشعارًا جديدًا، وهي في شاشة الإشعارات' % len(items))
        except Exception as e:
            logs.catch(e, 'ui.got_inbox')


    def notices_list(self):
        """الإشعارات كقائمة نصوص. القائمة الفاضية معناها لا يوجد إشعارات."""
        rows = []
        try:
            import json
            import urllib.request
            url = ('https://github.com/Mohamed1000578/alfareed/releases/download/v1.1.1/'
            'notices.json')
            req = urllib.request.Request(url, headers={
            'User-Agent': 'AlFareed/' + version.APP_VERSION,
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            })
            data = None
            for _try in (1, 2):
                try:
                    with urllib.request.urlopen(req, timeout=6, context=net.context()) as r:
                        data = json.loads(r.read(262144).decode('utf-8-sig'))
                    break
                except Exception as _e:
                    if _try == 2:
                    # مهلة شبكة عادية: سطر واحد بلا traceback ولا إزعاج للمستخدم
                        logs.info('إشعارات الموقع: تعذّر الاتصال بالخادم (%s)، '
                        'وتُعاد المحاولة في التشغيل القادم'
                        % type(_e).__name__)
                    else:
                        time.sleep(1)
            if data is None:
                return rows
            seen = settings.get('noticeSeen') or []
            for n in (data.get('notices') or []):
                nid = str(n.get('id') or '')
                txt = str(n.get('text') or '').strip()
                if txt and nid not in seen:
                    rows.append(txt)
        except Exception as e:
            logs.info('إشعارات الموقع: لم تُقرأ (%s: %s)'
            % (type(e).__name__, e))
        return rows

    def fetch_notices(self):
        rows = self.inbox_new() + self.notices_list()
        if rows:
            return '\n\n'.join(rows)
        return t('لا يوجد إشعارات جديدة.')

    def _run_child(self, make):
        """يفتح نافذة مستقلة زي شاشة اختيار الملف: الرئيسية تختفي وراها وترجع بعد إغلاقها.

        بيرجّع (النافذة، نتيجة ShowModal)، واللي بينادي هو اللي يقفل النافذة.
        """
        dlg = make()
        try:
        # الإنتر ينفّذ الزر اللي عليه التركيز في أي حوار
            def _enter(e, d=dlg):
                try:
                    if e.GetKeyCode() in (getattr(wx, 'WXK_RETURN', 13),
                    getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
                        if _press_focused(d):
                            return
                            # ٢.٣.١٩٤: التركيز على كومبو أو سطر: الإنتر ينفّذ الزر
                            # الافتراضي بدل ما مايحصلش أي حاجة ويقفل بـEsc
                        btn = None
                        try:
                            btn = d.GetDefaultItem()
                        except Exception:
                            btn = None
                        if btn is not None:
                            try:
                                if btn.IsShown() and btn.IsEnabled():
                                    ev = wx.CommandEvent(wx.wxEVT_BUTTON, btn.GetId())
                                    ev.SetEventObject(btn)
                                    btn.GetEventHandler().ProcessEvent(ev)
                                    return
                            except Exception as _b:
                                logs.catch(_b, 'ui.dialog.default_btn')
                except Exception as _e:
                    logs.catch(_e, 'ui.dialog.enter')
                e.Skip()
            dlg.Bind(wx.EVT_CHAR_HOOK, _enter)
        except Exception as e:
            logs.catch(e, 'ui.dialog.enter.bind')
        self.Hide()
        try:
            ans = dlg.ShowModal()
        finally:
            self.Show()
            self.Raise()
        return dlg, ans

    def on_shortcuts(self, evt=None):
        dlg, _ = self._run_child(lambda: dialogs.ShortcutsDialog(self, self.K))
        _safe_destroy(dlg, 'ui.shortcuts.destroy')
        self.apply_shortcuts()

    def shortcuts_text(self):
        rows = []
        for group in keys.GROUPS:
            rows.append(t(group['name']) + ':')
            for slot in group['slots']:
                rows.append(' %s: %s' % (keys.label(slot), self.K.get(slot, '')))
        return '\n'.join(rows)

    def on_suggest(self, evt=None):
        dlg, _ = self._run_child(lambda: dialogs.SuggestDialog(self))
        _safe_destroy(dlg, 'ui.suggest.destroy')

    def on_dev_contact(self, evt=None):
        dlg, _ = self._run_child(lambda: dialogs.ContactDialog(self, texts.contact()))
        _safe_destroy(dlg, 'ui.contact.destroy')


    def on_copy_log(self, evt=None):
        try:
            path = logs.log_path()
            logs.info('نسخ السجل (F4) من: ' + path)
            # ٢.٣.٢١٠: نسخ اليوم وأمس معًا (السجل بقى ملف لكل يوم)
            try:
                txt = texts.clean(logs.recent_text())
            except Exception:
                with open(path, encoding='utf-8') as f:
                    txt = texts.clean(f.read()[-12000:])
                    # ملف تشخيص التقدم: منفصل عشان ما يغرقش في سجل المحرك
            try:
                ppath = getattr(logs, 'progress_path', None)
                ppath = ppath() if ppath is not None else ''
                if ppath and os.path.isfile(ppath):
                    with open(ppath, encoding='utf-8', errors='replace') as pf:
                        tail = texts.clean(pf.read()[-3000:])
                    if tail.strip():
                        txt += '\n\n' + t('سجل التقدم:') + '\n' + tail
            except Exception as e:
                logs.catch(e, 'ui.copy_log.progress')
                # سجل العامل الدائم لو موجود: نفس اللي بيتكتب في نفس المجلد
            try:
                host_log = os.path.join(paths.data_dir(), 'host', 'host.log')
                if os.path.isfile(host_log):
                    with open(host_log, encoding='utf-8', errors='replace') as hf:
                        tail = texts.clean(hf.read()[-1500:])
                    if tail.strip():
                        txt += '\n\n' + t('سجل العامل الدائم:') + '\n' + tail
            except Exception as e:
                logs.catch(e, 'ui.copy_log.host')
                # ١.٢.١٥: الحافظة ممكن تكون مشغولة بلحظة. بندوّر ثلاث مرات،
                # ولو فشل بنقولها صريحة بدل ما يبان كأن النسخ حصل.
            if not (txt or '').strip():
                try:
                    with open(path, encoding='utf-8', errors='replace') as f:
                        txt = texts.clean(f.read()[-12000:])
                except Exception as e:
                    logs.catch(e, 'ui.copy_log.empty')
            done = False
            for _try in (1, 2, 3):
                try:
                    if wx.TheClipboard.Open():
                        try:
                            wx.TheClipboard.SetData(wx.TextDataObject(txt))
                        finally:
                            wx.TheClipboard.Close()
                        done = True
                        break
                except Exception as e:
                    logs.catch(e, 'ui.copy_log.clip')
                time.sleep(0.15)
            logs.info('نسخ السجل: الحروف=%d | الحافظة=%s'
            % (len(txt or ''), 'تم' if done else 'فشل'))
            if done:
                self.announce(t('تم نسخ السجل إلى الحافظة.'), focus=True)
            else:
                self.announce(t('تعذّر النسخ إلى الحافظة.'),
                focus=True)
        except Exception as e:
            logs.catch(e, 'ui.copy_log')
            self.announce(t('تعذّر النسخ السجل: ') + errtext.arabic(e), focus=True)

    def after_dialog(self, focus=None):
        """بعد ما أي نافذة تتقفل: الرئيسية ترجع ظاهرة، والتركيز يرجع عليها."""
        try:
            _opacity(self, 255)
            try:
                if not self.IsShown():
                    self.Show()
            except Exception as e:
                logs.catch(e, 'ui.after_dialog.show')
            try:
                self.Raise()
            except Exception as e:
                logs.catch(e, 'ui.after_dialog.raise')
            w = focus if focus is not None else getattr(self, 'cMode', None)
            if w is not None:
                try:
                    w.SetFocus()
                except Exception as e:
                    logs.catch(e, 'ui.after_dialog.focus')
            logs.info('رجعت الشاشة الرئيسية بعد إغلاق نافذة')
        except Exception as e:
            logs.catch(e, 'ui.after_dialog')

    def _focus_main(self):
        """يرجّع التركيز لمكان معروف في الشاشة الرئيسية بعد أي رسالة أو نافذة.

        لو شاشة العملية مفتوحة والرئيسية مخفية، مفيش تركيز على عنصر مش ظاهر:
        التركيز يفضل في شاشة العملية.
        """
        pw = getattr(self, 'proc_win', None)
        try:
            if pw is not None and pw.IsShown():
                return
        except Exception as e:
            logs.catch(e, 'ui.focus_main.guard')
        try:
            self.notebook.SetSelection(TAB_MAIN)
            self.cMode.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.focus_main')

    def unified_copy_text(self):
        """أول نص مفيد للنسخ: نتيجة نصية، وإلا مربع الحالة."""
        for f in (self.res_files or []):
            if f.lower().endswith('.txt') and os.path.isfile(f):
                try:
                    with open(f, encoding='utf-8', errors='replace') as fh:
                        body = fh.read()
                    if body.strip():
                        return body
                except OSError:
                    pass
        return getattr(self, '_last_status', '')

    def on_copy_status(self, evt=None):
    # لو التركيز على حقل نص وفيه كلام متحدد، Ctrl+C ينسخ المحدد زي أي برنامج
        try:
            f = wx.Window.FindFocus()
            if isinstance(f, getattr(wx, 'TextCtrl', ())):
                sel = f.GetStringSelection()
                if sel:
                    if self.copy_text(sel):
                        self.announce(t('اتنسخ المحدد.'))
                    return
        except Exception as e:
            logs.catch(e, 'ui.copy_status.focus')
        txt = self.unified_copy_text()
        if txt and self.copy_text(txt):
            self.announce(t('اتنسخ النص.'))

    def copy_text(self, txt):
    # اسم المستخدم بيظهر زي ما هو بقرار المستخدم، عشان نعرف صاحب المشكلة.
        try:
            if wx.TheClipboard.Open():
                wx.TheClipboard.SetData(wx.TextDataObject(txt))
                wx.TheClipboard.Close()
                return True
        except Exception as e:
            logs.catch(e, 'ui.copy_text')
        return False

    def _open_error_text(self, title, body, copy_label=None, log_dir=None, name=None):
        """يفتح شاشة خطأ نصية، وأي إغلاق ليها يرجّع الرئيسية بقاعدة الإلغاء."""
        # الشاشة الرئيسية مخفية ⇒ نافذة الخطأ تطلع لوحدها، زي القديم بالحرف
        try:
            parent = self if self.IsShown() else None
        except Exception:
            parent = None
        dlg = dialogs.TextView(parent, title, body, t('إغلاق'), name=name or title,
        copy_label=copy_label, log_dir=log_dir,
        send_label=t('إرسال إلى المطور'),
        on_send=getattr(self, 'on_report', None))

        def _on_close(evt=None, _dlg=dlg):
            try:
                _dlg.Destroy()
            except Exception as e:
                logs.catch(e, 'ui.error_close.destroy')
            self._error_screen_closed('إغلاق شاشة الخطأ')

        try:
            dlg.Bind(wx.EVT_CLOSE, _on_close)
        except Exception as e:
            logs.catch(e, 'ui.error_close.bind')
        dlg.Show()
        try:
            dlg.Raise()
        except Exception as e:
            logs.catch(e, 'ui.error_close.raise')
        return dlg

    def _error_screen_closed(self, reason='إغلاق شاشة الخطأ'):
        """إغلاق شاشة الخطأ بنفس قاعدة الإلغاء: مفيش أزرار ولا مؤقتات، ورجوع للرئيسية.

        الملف يُشال، كل الأزرار تختفي، أي شاشة تانية تتقفل، والتركيز يرجع للرئيسية.
        """
        try:
            self.res_files = []
            self.res_saved = False
        except Exception as e:
            logs.catch(e, 'ui.error_close.res_files')
        try:
            self._teardown_after_cancel(reason)
        except Exception as e:
            logs.catch(e, 'ui.error_close.teardown')
        try:
            self._show_actions()
        except Exception as e:
            logs.catch(e, 'ui.error_close.actions')
        try:
            self._drop_work_dir(reason)
        except Exception as e:
            logs.catch(e, 'ui.error_close.work')
        try:
            _opacity(self, 255)
            if not self.IsShown():
                self.Show()
            self.Raise()
            self.notebook.SetSelection(TAB_MAIN)
            self.cMode.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.error_close.show')
        try:
            names = self._visible_button_names() or []
            logs.info('شاشة الخطأ: أُغلقت | السبب=%s | أزرار ظاهرة=[%s]'
            % (reason, '، '.join(names)))
        except Exception as e:
            logs.catch(e, 'ui.error_close.log')

    def on_copy_report(self, evt=None):
        txt = report.build()
        if self.copy_text(txt):
            self.announce(t('التقرير اتنسخ على الحافظة.'))
            self._error_screen_closed('نسخ التقرير')
        else:
            self.announce(t('تعذّر النسخ التقرير.'), focus=True)

    def on_report(self, evt=None):
        """إرسال التقرير أصبح نسخ للحافظة مثل «نسخ التقرير» بالظبط، ومش بيفتح تليجرام."""
        txt = report.build()
        if self.copy_text(txt):
            self.announce(t('التقرير اتنسخ على الحافظة.'), focus=True)
            self._error_screen_closed('إرسال للمطور')
        else:
            self.SetStatus(txt)
            self.announce(t('تعذّر نسخ التقرير. التقرير في نافذة أمامك.'), focus=True)
            try:
                self._open_error_text(t('تقرير البرنامج'), txt,
                copy_label=t('نسخ التقرير'))
            except Exception as e:
                logs.catch(e, 'ui.report.window')

    def check_update(self, quiet=True):
        self.announce(t('بتأكد من آخر إصدار...'))
        def work():
            info = None
            for attempt in (1, 2):
                try:
                    info = updates.check()
                    if (info or {}).get('ok'):
                        break
                except Exception as e:
                    logs.catch(e, 'ui.check_update.thread')
                    info = {'ok': False, 'error': str(e), 'version': ''}
                if attempt == 1:
                    try:
                        wx.CallAfter(self.announce,
                        t('تعذّر فحص التحديث، وإعادة المحاولة مرة واحدة.'),
                        True)
                    except Exception as e:
                        logs.catch(e, 'ui.check_update.retry')
                    time.sleep(2)
            try:
                wx.CallAfter(self._update_done, info, quiet)
            except Exception as e:
                logs.catch(e, 'ui.check_update.callafter')
        threading.Thread(target=work, daemon=True).start()

    def _ask_update(self, remote=''):
        """سؤال نعم/لا قبل تنزيل التحديث، ورقم الإصدار الجديد ظاهر في السؤال."""
        try:
            head = (t('يوجد إصدار جديد: ') + str(remote or t('غير معروف'))
            if remote else t('يوجد إصدار جديد من البرنامج.'))
            msg = head + '\n' + t('هل تريد تنزيله وتثبيته الآن؟')
            d = wx.MessageDialog(self, msg,
            t('التحقق من التحديثات'),
            wx.YES_NO | wx.YES_DEFAULT | wx.ICON_QUESTION)
            self.set_name(d, t('التحقق من التحديثات'))
            ans = d.ShowModal()
            d.Destroy()
            return ans == wx.ID_YES
        except Exception as e:
            logs.catch(e, 'ui.ask_update')
            return False

    def _ask_full_installer(self, info):
        """بيقول للمستخدم بالعربي إن المثبت نفسه اتغير، ويأكد قبل تنزيل المثبت الكامل."""
        size = ''
        try:
            mb = float((info or {}).get('size') or 0) / (1024.0 * 1024.0)
            if mb >= 1:
                size = ' (حوالي %.0f ميجا)' % mb
        except Exception as e:
            logs.catch(e, 'ui.ask_full_installer.size')
        msg = (t('يوجد إصدار جديد: ') + str((info or {}).get('version') or t('غير معروف'))
        + '\n' + t('التحديث الجديد يشمل تغييرات في المثبت نفسه، ولذلك لا تكفي حزمة الكود الصغيرة.')
        + size + t(' يلزم تنزيل المثبت الكامل. هل تريد تنزيله الآن؟'))
        self.announce(msg, focus=True)
        try:
            d = wx.MessageDialog(self, msg, t('تحديث الآن'),
            wx.YES_NO | wx.YES_DEFAULT | wx.ICON_QUESTION)
            try:
                d.SetYesNoLabels(t('نزّل المثبت الكامل'), t('إلغاء'))
            except Exception as e:
                logs.catch(e, 'ui.ask_full_installer.labels')
            self.set_name(d, t('تحديث الآن'))
            ans = d.ShowModal()
            d.Destroy()
            return ans == wx.ID_YES
        except Exception as e:
            logs.catch(e, 'ui.ask_full_installer')
            return False

    def _update_problem(self, msg):
        """مشكلة تمنع التحديث: رسالة عربية ظاهرة للمستخدم، لا سطر على شريط الحالة."""
        try:
            self.announce(msg, focus=True)
        except Exception as e:
            logs.catch(e, 'ui.update_problem.announce')
        try:
            win.beep_error()
        except Exception as e:
            logs.catch(e, 'ui.update_problem.beep')
        try:
            d = wx.MessageDialog(self, msg, t('تحديث الآن'), wx.OK | wx.ICON_ERROR)
            self.set_name(d, t('تحديث الآن'))
            d.ShowModal()
            d.Destroy()
        except Exception as e:
            logs.catch(e, 'ui.update_problem.box')
        logs.info('التحديث لم يبدأ: ' + str(msg))

    def _start_update(self, info):
        """بيبدأ تنزيل التحديث وتثبيته: حزمة الكود لو متاحة، وإلا المثبت الكامل."""
        running = ((self.job is not None and self.job.running) or
        (self.pv is not None and self.pv.running) or
        (self.dl is not None and self.dl.is_alive()))
        if running:
            self._update_problem(t('توجد عملية قيد التشغيل. أوقفها ثم أعد المحاولة.'))
            return
        try:
            self.announce(t('جارٍ التحقق من التحديث.'), focus=True)
        except Exception as e:
            logs.catch(e, 'ui.update.say_check')
        logs.info('تحديث: التحقق | البعيد=%s | المحلي=%s'
        % (str(info.get('version') or ''), version.APP_VERSION))
        code_info = codeupdate.available(info)
        # لو المثبت نفسه اتغير من آخر مرة، حزمة الكود الصغيرة غير كافية
        remote = str(info.get('version') or '')
        installed_installer = win.installer_version() or version.APP_VERSION
        need_setup = updates.needs_full_installer(info, installed_installer,
        local_app=version.APP_VERSION)
        if need_setup and code_info:
            logs.info('المثبت لديك %s والجديد %s: التحديث يحتاج إلى المثبت الكامل'
            % (installed_installer, remote))
            if not self._ask_full_installer(info):
                self.announce(t('أُلغي التحديث.'))
                return
        plan = updates.update_plan(info, installed_installer,
        local_app=version.APP_VERSION)
        mode = plan['mode']
        # التحقق من البلوك الذي سيُستخدم فعلًا، لا من حقول قد تكون غير موجودة
        if not plan['ready']:
            what = t('حزمة الكود') if mode == 'code' else t('المثبت الكامل')
            self._update_problem(t('ملف الإصدار لا يحتوي على رابط وحجم وبصمة صالحين لـ')
            + what
            + t('. لا يمكن التحقق من سلامة التنزيل، فلم يبدأ التحديث.'))
            return
        logs.info('تحديث: الطريقة %s | البعيد=%s | المثبت=%s | المحلي=%s | جاهز=%s'
        % ('حزمة كود صغيرة' if mode == 'code' else 'المثبت الكامل',
        remote, installed_installer, version.APP_VERSION, plan['ready']))
        try:
            self.announce(t('جارٍ التنزيل.'), focus=True)
            logs.info('تحديث: فتح نافذة التنزيل والتثبيت')
            dlg = dialogs.UpdateInstallDialog(self, info, mode=mode)
            dlg.ShowModal()
            logs.info('تحديث: أُغلقت نافذة التنزيل | نجح=%s | السبب=%s'
            % (getattr(dlg, 'ok', None), getattr(dlg, 'why', '') or ''))
            try:
                if not dlg.IsBeingDeleted():
                    dlg.Destroy()
            except RuntimeError:
            # النافذة مدمَّرة سلفًا: مش خطأ
                pass
            except Exception as e:
                logs.catch(e, 'ui.update.destroy')
        except Exception as e:
            logs.catch(e, 'ui.update.dialog')
            logs.info('تحديث: استثناء في مسار التحديث: %s: %s'
            % (type(e).__name__, e))
            self.announce(t('تعذّر التحديث: ') + '%s: %s' % (type(e).__name__, e),
            focus=True)

    def install_update_now(self, path):
        """بيشغّل المثبت الصامت ويقفل البرنامج، وبعد التثبيت يفتح البرنامج من نفسه."""
        # ١.٢.٢١: السبب يتسجّل قبل تشغيل المثبت، لأن المثبت ممكن يطلب الإغلاق
        # في أي لحظة بعده — والإغلاق ده مش إغلاق مستخدم، فلا يُسأل عنه.
        self._close_reason = 'update'
        logs.info('إغلاق البرنامج: السبب=update (تشغيل المثبت)')
        ok, why = win.install_update(path)
        if not ok:
            self.announce(t('تعذّر تشغيل المثبت: ') + why, focus=True)
            return False
        self.announce(t('بثبّت التحديث. البرنامج هيقفل ويفتح لوحده بعد شوية.'), focus=True)
        wx.CallLater(900, self.quit_for_update)
        return True

    def restart_after_update(self):
        """بعد تركيب حزمة الكود: بنعيد تشغيل البرنامج من نفس مكانه."""
        self._close_reason = 'update'
        logs.info('إغلاق البرنامج: السبب=update (إعادة تشغيل بعد تركيب حزمة الكود)')
        ok, why = codeupdate.restart_app(apply_update=True)
        if not ok:
            self.announce(t('اتحدّث الكود، بس تعذّر أعيد تشغيل البرنامج: ') + why,
            focus=True)
            return
        self.announce(t('تم التحديث. البرنامج بيفتح من جديد.'), focus=True)
        wx.CallLater(700, self.quit_for_update)

    def quit_for_update(self):
        """إغلاق نظيف بلا أي تأكيد، بعد ما المثبت بدأ."""
        self._close_reason = 'update'
        try:
            self.timer.Stop()
            self.beep_timer.Stop()
        except Exception as e:
            logs.catch(e, 'ui.quit_for_update.timers')
        try:
            if settings.flag('keepAwake'):
                win.set_awake(False)
        except Exception:
            pass
        try:
        # مسار التحديث: طلب خروج صريح، فالتدمير مسموح
            self._quitting = True
            self.Destroy()
        except Exception as e:
            logs.catch(e, 'ui.quit_for_update')
            # خروج نهائي مضمون: أي نافذة مودال مفتوحة تمنع MainLoop من الرجوع،
            # فتظل العملية حية والمساعدة تنتظرها ١٢٠ ثانية بلا فائدة.
        def _die():
            try:
                logs.info('خروج نهائي بعد بدء التحديث (os._exit)')
            except Exception:
                pass
            try:
                os._exit(0)
            except Exception:
                pass
        try:
            wx.CallLater(400, _die)
        except Exception:
            _die()

    def _update_done(self, info, quiet):
        try:
            self.last_update_info = info or {}
        except Exception as e:
            logs.catch(e, 'ui.update_done')
        if not info.get('ok'):
            if not quiet:
                self.fail(t('تعذّر أتحقق من التحديثات: ') + str(info.get('error') or ''), 'check_update')
            else:
                logs.info('فحص التحديثات فشل: ' + str(info.get('error')))
            return
        remote = info.get('version') or ''
        if updates.is_newer(remote):
            logs.info('يوجد إصدار أحدث: %s (المثبت لديك %s)' % (remote, version.APP_VERSION))
            if quiet and not settings.flag('updNotify'):
            # خيار الإعلان عن التحديث الجديد مقفول: ما بنسألش لوحده،
            # والتحديث بيتم من التحقق من التحديثات بإيد المستخدم.
                logs.info('الإعلان عن التحديث مُغلق، فلا يُسأل المستخدم تلقائيًا')
                return
            self.announce(t('يوجد إصدار جديد: ') + remote, focus=True)
            if not self._ask_update(remote):
                self.announce(t('أُلغي التحديث.'))
                return
            self._start_update(info)
        else:
            logs.info('لا يوجد إصدار أحدث. المثبت لديك %s' % version.APP_VERSION)
            if not quiet:
                body = (t('النسخة الذي عندك هي الأحدث.') + '\n'
                + t('النسخة الحالية: ') + version.APP_VERSION + '\n'
                + t('آخر إصدار على السيرفر: ') + (remote or t('غير معروف')))
                self.announce(t('النسخة الذي عندك هي الأحدث.'), focus=True)
                try:
                    dialogs.TextView(self, t('التحقق من التحديثات'), body, t('إغلاق'),
                    name=t('التحقق من التحديثات'), size=(700, 300)).Show()
                except Exception as e:
                    logs.catch(e, 'ui.update_done.window')

    WILDCARD = ('ملفات صوت وفيديو|*.wav;*.mp3;*.flac;*.m4a;*.ogg;*.aac;*.wma;*.aiff;*.opus;'
    '*.mp4;*.mkv;*.mov;*.avi;*.webm;*.m4v;*.flv;*.ts;*.txt;*.pdf;*.docx|كل الملفات|*.*')

    def _open_link_box(self):
        """زرار «أدخل رابط يوتيوب»: يفتح خانة الرابط، ويظهر معاها زرار «بدء»."""
        try:
            self._link_open = True
            self.show_link(True)
            self._refresh_sel()
        except Exception as e:
            logs.catch(e, 'ui.open_link_box')

    def _src_then_pick(self, key):
        """اختصار المصدر بيعمل اللي بيعمله زرار المصدر بالظبط.

        الأول يختار نوع المصدر (صوت/فيديو/رابط/مجلد)، وبعدين يستدعي نفس
        دالة الزرار `on_pick_any`: في وضع اليوتيوب تفتح خانة الرابط، وفي
        المجلد تفتح اختيار مجلد، وغير كده اختيار ملف.
        """
        self.set_src_key(key)
        self.on_pick_any()

    def on_pick_book(self, evt=None):
        """«اختر كتاب txt»: ملف txt، وبعدها شاشة فيها اسم الملف و«بدء» و«إلغاء» بس."""
        if self._download_busy():
            return
        try:
            dlg = wx.FileDialog(self, t('اختيار كتاب'), wildcard='*.txt',
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            self.set_name(dlg, t('اختيار كتاب'))
            self.Hide()
            try:
                ans = dlg.ShowModal()
                path = dlg.GetPath()
            finally:
                dlg.Destroy()
                self.Show()
                self.Raise()
            if ans != wx.ID_OK or not path:
                return
            logs.info('شاشة الأصوات: كتاب مختار=%s' % os.path.basename(path))
            # ١.٢.٢١: مسار الكتاب من غير شاشة أصوات خالص: التأكيد في النافذة
            # الرئيسية، وبعدها التحويل يبدأ على طول — فالكتاب ما يتطلبش اختيارًا
            # تاني، وما تتفتحش شاشة وهي لسه ما اتعرضتش.
            self.start_book_audio(path, False)
        except Exception as e:
            logs.catch(e, 'ui.pick_book')

    def on_pick_any(self, evt=None):
        if self._download_busy():
            return
        if self.current_tool().get('kind') == 'tts':
        # مع أداة الأصوات الزرار بيفتح مربع الكتابة على طول
            self.open_tts(step='text', focus_text=True)
            return
        if self.current_tool().get('kind') == 'audiobook':
        # الكتاب ملف واحد دايمًا، حتى لو المصدر متظبط على مجلد
            self.on_pick_file(evt)
            return
        if self.current_src() == 'folder':
            self.on_pick_folder(evt)
        elif self.current_src() == 'link':
            self._open_link_box()
        else:
            self.on_pick_file(evt)

    def on_pick_file(self, evt=None, why='زر أو بدء'):
    # ١.٢.٢٠: كل فتح لمنتقي الملفات يتكتب في السجل بسببه وبالمختار حاليًا
        if self._download_busy():
            return
        try:
            logs.info('فتح منتقي الملفات: السبب=%s | المختار حاليًا=%s'
            % (why, str(SELECTED.get('path') or '-')[:120]))
        except Exception as e:
            logs.catch(e, 'ui.pick_file.log')
        try:
            if not self.ensure_stt_model():
                return
            if not self.ensure_tool_model():
                return
            dlg = wx.FileDialog(self, t('اختيار مقطع'), wildcard=t(self.WILDCARD),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            self.set_name(dlg, t('اختيار مقطع'))
            # الشاشة الرئيسية تختفي ورا شاشة اختيار الملف، وبعدها ترجع
            self.Hide()
            try:
                ans = dlg.ShowModal()
                picked = dlg.GetPath()
            finally:
                dlg.Destroy()
                self.Show()
                self.Raise()
            if ans == wx.ID_OK:
                self.use_recent(picked)
                settings.add_recent(picked)
                self._fill_recent()
                # شاشة المعاينة تظهر بعد اختيار المقطع، وفيها البداية والنهاية
                # ٢.٣.١٩٦: تحويل الصيغ بلا نطاق (قرار أبو بدر): الملف يتحول كله،
                # فما تفتحش شاشة تحديد الجزء أصلًا.
                if (self.current_tool() or {}).get('kind') == 'recite':
                # ٢.٣.٢٠٠: شاشة السورة والآيات على طول بعد اختيار الملف
                    if self.pick_recite():
                        self._recite_ready = True
                        try:
                            self._on_start()
                        finally:
                            self._recite_ready = False
                    return
                if (self.current_tool() or {}).get('op') == 'convert':
                # ٢.٣.٢٠٣: الملف ← شاشة التحويل (الصيغة وتحويل) بلا بدء في النص
                    self.open_convert()
                    return
                if os.path.isfile(picked) and not self._no_range_tool():
                    self.open_source_preview(picked)
        except Exception as e:
            logs.catch(e, 'ui.pick_file')
            self.announce(t('حصل خطأ في اختيار المقطع: ') + errtext.arabic(e), focus=True)

    def on_pick_folder(self, evt=None):
        if self._download_busy():
            return
        try:
            if not self.ensure_stt_model():
                return
            if not self.ensure_tool_model():
                return
            dlg = wx.DirDialog(self, t('اختيار مجلد كامل'), style=wx.DD_DEFAULT_STYLE)
            self.set_name(dlg, t('اختيار مجلد كامل'))
            self.Hide()
            try:
                ans = dlg.ShowModal()
                picked = dlg.GetPath()
            finally:
                dlg.Destroy()
                self.Show()
                self.Raise()
            if ans == wx.ID_OK:
                self.use_recent(picked)
                settings.add_recent(picked)
                self._fill_recent()
                try:
                    first = ''
                    for name in sorted(os.listdir(picked)):
                        full = os.path.join(picked, name)
                        if os.path.isfile(full) and name.lower().endswith(
                        ('.wav', '.mp3', '.flac', '.m4a', '.ogg', '.opus',
                        '.aac', '.wma', '.mp4', '.mkv', '.avi', '.mov')):
                            first = full
                            break
                    if first:
                        self.open_source_preview(first)
                except Exception as e:
                    logs.catch(e, 'ui.pick_folder.preview')
        except Exception as e:
            logs.catch(e, 'ui.pick_folder')
            self.announce(t('حصل خطأ في اختيار المجلد: ') + errtext.arabic(e), focus=True)

    def on_pick_out(self, evt=None):
        try:
            dlg = wx.DirDialog(self, t('مجلد الحفظ'), style=wx.DD_DEFAULT_STYLE)
            self.set_name(dlg, t('مجلد الحفظ'))
            if dlg.ShowModal() == wx.ID_OK:
                picked = dlg.GetPath()
                # 2.3.133: تغيير بيغيّر المجلد في الذاكرة للعرض بس.
                # التثبيت في الإعدادات عند حفظ الإعدادات فقط، وإلغاء بيرجّعه.
                self.add_save_dir(picked)
                self.show_save_dir(picked)
                self._dir_picked = True
                logs.info('مجلد الحفظ: اختيار مؤقت من زر التغيير | المسار=%s | '
                'الإعدادات لم تتغير بعد' % picked)
                self.announce(t('مجلد الحفظ: ') + picked)
            dlg.Destroy()
        except Exception as e:
            logs.catch(e, 'ui.pick_out')
            self.announce(t('حصل خطأ في مجلد الحفظ: ') + errtext.arabic(e), focus=True)

    def on_open_out(self, evt=None):
        """يفتح مجلد الحفظ التلقائي المحفوظ في الإعدادات فعلًا."""
        try:
            out = str(settings.get('saveDir') or '').strip()
            if not out:
                self.announce(t('مجلد الحفظ غير محدد في الإعدادات.'), focus=True)
                return
            if not os.path.isdir(out):
                try:
                    win.beep_no_dir()
                except Exception as e:
                    logs.catch(e, 'ui.open_out.beep')
                self.announce(t('مجلد الحفظ غير موجود الآن: ') + out
                + t('. اختر مجلدًا آخر من الإعدادات.'), focus=True)
                return
            ok, why = win.open_path(out)
            if not ok:
                self.announce(t('تعذّر فتح المجلد: ') + why, focus=True)
                return
            self.announce(t('تم فتح مجلد الحفظ: ') + out, focus=True)
        except Exception as e:
            logs.catch(e, 'ui.open_out')

    def on_recent_menu(self, evt=None):
        items = settings.recent()
        if not items:
            self.announce(t('لا يوجد مقاطع حديثة.'), focus=True)
            return
        menu = wx.Menu()
        for p in items:
            it = menu.Append(wx.ID_ANY, os.path.basename(p))
            self.Bind(wx.EVT_MENU, lambda e, path=p: self.use_recent(path), it)
        self.PopupMenu(menu)
        menu.Destroy()

    def on_src_change(self, evt=None):
        """تغيير «العملية». ما بننقلش التركيز ولا بنغيّر أي كومبو تاني هنا،
        عشان التنقل بالأسهم ما ينطّش خيار. وأي كلام في الحالة ما يطلعش
        قبل ما النافذة تظهر."""
        try:
            self._sync_src_button()
            if not getattr(self, '_shown_once', False):
                return
            src = self.current_src()
            settings.set('src', src)
            if src_needs_link(src):
            # وضع اليوتيوب بيبدأ بزرار أدخل رابط يوتيوب بس: مفيش خانة رابط
            # ومفيش بدء غير لما المستخدم يدوس الزرار بنفسه.
                self._link_open = False
                self.show_link(False, move_focus=False)
                logs.info('العملية: %s | وضع الرابط مغلق حتى يضغط زر «أدخل رابط يوتيوب»'
                % t(self.cSep.GetStringSelection()))
                self._mute_combo_announce(self.cSep, 'تغيير اختيار كومبو')
                self._refresh_sel(quiet=True)
                return
            self._link_open = False
            if self.gb_link.IsShown():
                self.show_link(False)
            logs.info('العملية: %s' % t(self.cSep.GetStringSelection()))
            self._mute_combo_announce(self.cSep, 'تغيير اختيار كومبو')
            self._refresh_sel(quiet=True)
        except Exception as e:
            logs.catch(e, 'ui.src_change')

    def show_link(self, on, move_focus=True):
        """سطر الرابط بيظهر تحت الشاشة العادية، ومبيخفيش أي كومبو ولا أي زرار."""
        try:
        # مربع الحالة مبقاش على الشاشة الرئيسية، فمفيش حاجة تتقصر؛
        # سطر الرابط بيظهر في مكانه ومفيش كومبو ولا زرار بيتخفي.
            self.gb_link.Show(on)
            # العناصر اللي جوه اللوحة تتخفي وتظهر معاها، عشان ما تفضلش
            # في ترتيب التنقل (Tab ولا الأسهم) وهي مش ظاهرة.
            for _w in (getattr(self, 'gbLinkLbl', None), getattr(self, 'gbLinkBox', None),
            getattr(self, 'gbLinkGo', None), getattr(self, 'gbLinkCancel', None)):
                if _w is None:
                    continue
                try:
                    _w.Show(bool(on))
                except Exception as e:
                    logs.catch(e, 'ui.show_link.child')
            if not on:
                self._link_open = False
            try:
                self.pg_main.Layout()
            except Exception:
                pass
            if move_focus:
                if on:
                    wx.CallAfter(self._focus_if_shown, self.gbLinkBox)
                else:
                    wx.CallAfter(self._focus_if_shown, self.cSep)
        except Exception as e:
            logs.catch(e, 'ui.show_link')

    def cancel_link(self):
        """إلغاء وضع الرابط: الشاشة ترجع مثل ما كانت، والعملية ترجع لمقطع من الجهاز."""
        try:
            self.show_link(False)
            self.cSep.SetSelection(src_index('audio'))
            settings.set('src', 'audio')
            self._sync_src_button()
            self._refresh_sel()
            self.announce(t('اتلغى وضع الرابط. العملية رجعت لمقطع من الجهاز.'))
            _names = self._visible_button_names()
            logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
            % ('إلغاء الرابط', '، '.join(_names) if _names else ''))
            wx.CallAfter(self._focus_if_shown, self.cSep)
        except Exception as e:
            logs.catch(e, 'ui.cancel_link')

    def _src_button_text(self):
        """اسم زرار المصدر حسب نوع المصدر: ملف، مجلد، أو رابط يوتيوب.

        ٢.٣.١٨٢: «اختر مجلد أو ملف» اتشالت لأنها ما كانتش دقيقة ولا مفهومة.
        """
        tool = {}
        try:
            tool = self.current_tool() or {}
        except Exception as e:
            logs.catch(e, 'ui.src_button.tool')
        if tool.get('kind') == 'tts':
        # أداة النص مالها مصدر ملف: زرار أدخل النص وزرار اختر الكتاب
            return 'أدخل النص', t('يفتح مربع الكتابة.')
        src = self.current_src()
        if src_needs_link(src):
            return 'أدخل رابط يوتيوب', t('يفتح خانة رابط اليوتيوب.')
        if src == 'folder':
            return 'اختر مجلد', t('يفتح اختيار المجلد.')
        return 'اختر ملف', t('يفتح اختيار الملف.')

    def _sync_src_button(self):
        """زرار المصدر بيتغيّر اسمه مع نوع المصدر. الاختصار هو هو في كل الحالات،
        والضغط بينفّذ اللي يناسب النوع المختار."""
        try:
            name, tip = self._src_button_text()
            label = self.k(name, ['file', 'folder'])
            self.btnSep.SetLabel(label)
            self.set_name(self.btnSep, label)
            self.btnSep.SetHelpText(tip)
            # ٢.٣.١٩٧: زرار الكتاب يظهر مع أداة النص بس
            try:
                tool = self.current_tool() or {}
                self.btnBook.Show(tool.get('kind') == 'tts')
            except Exception as e:
                logs.catch(e, 'ui.sync_src_button.book')
            try:
                self.pg_main.Layout()
            except Exception:
                pass
        except Exception as e:
            logs.catch(e, 'ui.sync_src_button')

    def _focus_if_shown(self, w):
        try:
            if getattr(self, '_modal_open', False):
            # وقت سؤال مفتوح: التركيز على عنصر جوه شاشة مخفية بيرجّعها للظهور
                return
            if w is not None and w.IsShown():
                w.SetFocus()
        except Exception as e:
            logs.catch(e, 'ui.focus_if_shown')


    _prefetch_done = None

    def _prefetch_models(self, tool):
        """يفكّ نماذج الأداة المشفّرة في الخلفية (مرة واحدة لكل أداة في الجلسة)."""
        try:
            if self._prefetch_done is None:
                self._prefetch_done = set()
            key = str(tool.get('key') or '')
            if key in self._prefetch_done:
                return
            self._prefetch_done.add(key)
            items = [f for f in models.download_items(key) or [] if f.get('store')]
            if not items:
                return
            import threading

            def work():
                t0 = time.time()
                for f in items:
                    try:
                        models.local_path(f)
                    except Exception as e:
                        logs.catch(e, 'ui.prefetch')
                logs.info('فكّ نماذج %s في الخلفية: %.1f ثانية'
                % (key, time.time() - t0))
            th = threading.Thread(target=work)
            th.daemon = True
            th.start()
        except Exception as e:
            logs.catch(e, 'ui.prefetch.start')

    def on_tool_change(self, evt=None):
        tool = self.current_tool()
        settings.set('tool', tool['key'])
        convert = tool.get('op') == 'convert'
        # ٢.٣.١٨٩: كومبوهات التحويل بقت جوه شاشة تحويل الصيغ نفسها
        self.cCvV.Hide()
        self.cCvA.Hide()
        if convert:
            self.cCvV.Enable(self.cCvA.GetSelection() <= 0)
            # الفك في الخلفية: عند فتح شاشة الأداة تُفكّ النماذج المشفّرة في
            # مجلد مؤقت، فلا ينتظر المستخدم عند بدء. مرة واحدة لكل أداة في الجلسة.
        if hasattr(self, '_prefetch_models'):
            self._prefetch_models(tool)
        miss = (ttsengine.plan_all()
        if tool['kind'] == 'tts' else models.plan_missing(tool['key']))
        if miss:
            mb = models.plan_bytes(miss) / (1024.0 * 1024.0)
            # معلومة التنزيل تتحفظ في السجل؛ التنزيل نفسه بيتسأل عنه عند بدء
            logs.info('نوع العملية: %s | يحتاج تنزيل %.0f ميجا أول مرة'
            % (t(tool['label']), mb))
        else:
            logs.info('نوع العملية: %s' % t(tool['label']))
            # القارئ بيعلن العنصر المختار بنفسه: مفيش إعلان زيادة عند تغيير الاختيار
        self._mute_combo_announce(self.cMode, 'تغيير اختيار كومبو')
        # ٢.٣.١٨٣: اسم زرار المصدر بيتغيّر مع الأداة (أداة النص لها زراران)
        self._sync_src_button()
        self._refresh_sel(quiet=True)

    def on_cv_change(self, evt=None):
        try:
            audio = self.cCvA.GetSelection()
            self.cCvV.Enable(audio <= 0)
        except Exception as e:
            logs.catch(e, 'ui.cv_change')

    def on_link_go(self):
        url = self.gbLinkBox.GetValue().strip()
        if not url:
            self.announce(t('ادخل رابط اليوتيوب هنا الأول.'), focus=True)
            return
        self.announce(t('بنزّل الصوت من الرابط...'))
        tool = self.current_tool()
        out = self._work_dir(tool)

        def work():
            try:
                tmp = tempdirs.make('alfareed-link-', 'تنزيل رابط يوتيوب')
                exe = paths.ytdlp_path()
                # Popen مسجّل عند win عشان لو البرنامج اتقفل وسط التنزيل العملية تموت معاه
                proc = win.track(subprocess.Popen(
                [exe, '-x', '--audio-format', 'wav', '-o',
                os.path.join(tmp, '%(title)s.%(ext)s'), url],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
                _so, _se = proc.communicate()
                files = [os.path.join(tmp, f) for f in os.listdir(tmp)] if os.path.isdir(tmp) else []
                if not files:
                    raise RuntimeError((_se or b'').decode('utf-8', 'replace')[-300:])
                wx.CallAfter(self._link_ready, tool, files[0], out)
            except Exception as e:
                logs.catch(e, 'ui.link')
                wx.CallAfter(self.announce, t('فشل تنزيل الرابط: ')
                + errtext.arabic(e), True, True)
        threading.Thread(target=work, daemon=True).start()

    def _link_ready(self, tool, path, out):
        SELECTED['path'] = path
        self.show_link(False)
        self.announce(t('خلص التنزيل: ') + os.path.basename(path))
        self.start_job(tool, path, out)

    def estimate_text(self, tool, seconds):
        try:
            rate = float((settings.get('rates') or {}).get(tool['key']) or 0)
        except Exception:
            rate = 0.0
        if rate > 0 and seconds > 0:
            est = rate * seconds
            try:
                logs.info('تقدير الوقت: الأداة=%s | المعدل=%.4f | الثواني=%.1f | التقدير=%.1f'
                % (tool.get('key'), rate, float(seconds), est))
            except Exception as e:
                logs.catch(e, 'ui.estimate.log')
            return t('الوقت المقدَّر على جهازك: ') + self.fmt_span(est)
        return t('الوقت المقدَّر غير معروف بعد، وسيظهر بعد أول تشغيل.')

    RAM_BASE_MB = 2300.0

    RAM_GROWTH_MB_PER_SEC = 2.4

    def ram_warning(self, seconds):
        """تحذير الذاكرة قبل الفصل، بنفس أرقام القديم: 2300 + 2.4 لكل ثانية، وحد 3000."""
        free = win.free_ram_mb()
        if free < 0:
            return ''
        need = self.RAM_BASE_MB + self.RAM_GROWTH_MB_PER_SEC * max(0.0, float(seconds or 0))
        logs.info('الذاكرة الحرة: %.0f ميجا، والمتوقع للمقطع: %.0f ميجا' % (free, need))
        if free < 3000.0 or free < need:
            return t('الذاكرة الحرة على جهازك قليلة لهذا الفصل. قد يستغرق وقتًا طويلًا '
            'أو يتوقف في المنتصف، وإن حدث ذلك فجرّب مقطعًا أقصر.')
        return ''

    def fmt_span(self, secs):
    # بالكلام مش بصيغة ساعة: دقيقة وعشرين ثانية بدل 1:20، لأن القارئ
    # بيقرا 1:20 غلط.
        return span_words(secs)

    def _ask(self, text, title, yes_label='موافق', no_label='إلغاء', ok_cancel=False):
        """سؤال للمستخدم: الشاشة الرئيسية تختفي قبل السؤال، وترجع بعد القرار.

        النافذة من غير أب، عشان ويندوز ما يرجّعش الشاشة الرئيسية للظهور وهي مخفية.
        """
        # ١٫٢٫١: نافذة من عندنا، مش صندوق رسائل ويندوز الأصلي (بيسبب انهيار
        # أصلي مع الوضع الليلي، وأول ما يظهر هو سؤال تنزيل النموذج).
        d = _AskDialog(None, t(title), text, t(yes_label), t(no_label))
        try:
            self.set_name(d, t(title))
            self.set_name(d.lbl_text, text)
        except Exception as e:
            logs.catch(e, 'ui.ask.name')
        try:
            was = self.IsShown()
        except Exception:
            was = True
        self._modal_open = True
        self._keep_logged = False
        # شفافية بدل الإخفاء: إخفاء الرئيسية بينهي حلقة ShowDialog ويقفل البرنامج
        _opacity(self, 0)
        try:
            self._modal_open = True
            try:
            # ممنوع SetFocus قبل ShowModal: ويندوز بيرمي wxAssertionError
            # (hWnd غير صالح) لأن النافذة لسه مش موجودة.
                d.Raise()
            except Exception as e:
                logs.catch(e, 'ui.ask.raise')
                # كذا محاولة تأكيد إن الرئيسية مخفية طول ما السؤال مفتوح
            for _ms in (150, 400, 900):
                try:
                    wx.CallLater(_ms, self._keep_hidden)
                except Exception as e:
                    logs.catch(e, 'ui.ask.keep_hidden')
            ans = d.ShowModal()
        finally:
            self._modal_open = False
            try:
                d.Destroy()
            except Exception as e:
                logs.catch(e, 'ui.ask.destroy')
            if was:
                _opacity(self, 255)
                try:
                    self.Show()
                    self.Raise()
                except Exception as e:
                    logs.catch(e, 'ui.ask.show')
        return ans in (wx.ID_YES, wx.ID_OK)

    def fail(self, msg, where='', beep=True):
        """كل فشل بيظهر للمستخدم في نافذة فيها تقرير كامل يتنسخ، ليس صفارات بس."""
        try:
            logs.info('فشل (%s): %s' % (where or '-', msg))
            logs.info('العنصر المركّز وقت الفشل: ' + ux.describe_focus())
        except Exception:
            pass
        if beep:
            try:
                win.beep_error()
            except Exception as e:
                logs.catch(e, 'ui.fail.beep')
        try:
            self.announce(msg, focus=True)
        except Exception as e:
            logs.catch(e, 'ui.fail.announce')
            # ٢.٣.٢٠١: التقرير يتعرض في نافذة تُقرأ بالناطق، والنسخ زرار اختياري
        try:
            body = msg + '\n\n' + report.build(msg)
        except Exception as e:
            logs.catch(e, 'ui.fail.body')
            body = msg
        try:
            parent = self if self.IsShown() else None
        except Exception:
            parent = None
        try:
            return self._open_error_text(t('خطأ'), body,
            copy_label=t('نسخ التقرير'),
            log_dir=os.path.dirname(logs.log_path()),
            name=t('خطأ'))
        except Exception as e:
            logs.catch(e, 'ui.fail.dialog')
            return None

    def _processed_seconds(self, seconds):
        """طول الجزء الذي سيُعالَج: النطاق المحدد إن وُجد، وإلا طول الملف كامل."""
        total = 0.0
        try:
            total = float(seconds or 0)
        except Exception:
            total = 0.0
        try:
            a, b = self.current_range()
        except Exception as e:
            logs.catch(e, 'ui.processed.range')
            return total
        if a is None or b is None:
            return total
        part = max(0.0, float(b) - float(a))
        if total > 0 and part > total:
            part = total
        try:
            logs.info('الطول المعالَج: %.1f ثانية | الملف=%.1f | النطاق=%.1f-%.1f'
            % (part, total, float(a), float(b)))
        except Exception as e:
            logs.catch(e, 'ui.processed.log')
        return part or total

    def _dest_dir_text(self):
        """مجلد الحفظ اللي بيتقال للمستخدم في رسالة التأكيد.

        بيجي من الإعدادات وحدها. لو مش متظبط، بنقولها بالعربي صريحة
        بدل ما نعرض مسار مجلد العمل المؤقت اللي مش بيهمّه.
        """
        try:
            want = str(settings.get('saveDir') or '').strip()
        except Exception as e:
            logs.catch(e, 'ui.dest_dir')
            want = ''
        if want:
            return want
        return t('مجلد الحفظ المحدد في الإعدادات (لم يُحدد بعد)')

    def confirm_start(self, tool, src, out, seconds, est_seconds=None):
        """رسالة تأكيد نصية بأزرار نعم/لا، مثل القديم بالحرف (ليس حقل كتابة)."""
        part = seconds if est_seconds is None else est_seconds
        q = t('العملية: ') + t(tool['label']) + '.\n'
        q += t('المقطع: ') + os.path.basename(src) + '\n'
        if part:
            q += t('طول المقطع: ') + span_words(part) + '\n'
            # مكان الحفظ الحقيقي: اللي في الإعدادات، مش مجلد العمل المؤقت
        q += t('مكان الحفظ: ') + self._dest_dir_text() + '\n'
        q += self.estimate_text(tool, part) + '\n\n' + t('أبدأ؟')
        # شاشة البدء مستقلة: الرئيسية تختفي وراها وترجع بعد القرار
        return self._ask(q, 'تأكيد العملية')

    def confirm_book(self, src, out):
        """تأكيد تحويل كتاب كامل إلى صوت: الاسم والمدة التقديرية ومكان الحفظ."""
        q = t('سأحوّل الكتاب هذا لصوت واحد:') + '\n' + os.path.basename(src) + '\n'
        # ١.٢.٢١: المدة التقديرية في نفس سؤال التأكيد (٢٫٥ كلمة في الثانية)
        try:
            if os.path.splitext(str(src))[1].lower() == '.txt':
                with open(src, encoding='utf-8-sig', errors='replace') as _f:
                    _words = len(_f.read().split())
                if _words > 0:
                    _secs = _words / float(dialogs.TtsDialog.BOOK_WORDS_PER_SECOND)
                    q += t('المدة التقديرية للصوت: ') + span_words(_secs) + '\n'
        except Exception as e:
            logs.catch(e, 'ui.confirm_book.words')
        q += t('مكان الحفظ: ') + self._dest_dir_text() + '\n'
        q += t('الكتاب الطويل بيستغرق وقت طويل، وتقدر توقف العملية في أي لحظة.') + '\n\n'
        q += t('أبدأ؟')
        return self._ask(q, 'تأكيد العملية')

    def on_start(self, video=False):
        """غلاف آمن: أي خطأ قبل ما العملية تبدأ بيظهر في نافذة تقرير، ليس بيسكت."""
        try:
            return self._on_start(video)
        except Exception as e:
            logs.catch(e, 'ui.on_start')
            try:
                self.fail(t('حصل خطأ قبل ما العملية تبدأ: ') + errtext.arabic(e), 'on_start')
            except Exception as e2:
                logs.catch(e2, 'ui.on_start.fail')
            return None

    BOOK_EXTS = ('.txt', '.docx', '.pdf')

    def _selected_book(self):
        """مسار كتاب مختار بالفعل، أو '' — حتى لا يُفتح منتقي ملفات مرة أخرى."""
        try:
            p = str(SELECTED.get('path') or '')
            if p and os.path.isfile(p) and os.path.splitext(p)[1].lower() in self.BOOK_EXTS:
                return p
        except Exception as e:
            logs.catch(e, 'ui.selected_book')
        return ''

    def _on_start(self, video=False):
        tool = self.current_tool()
        # ٢.٣.١٩٩: مجلد الحفظ غير متاح: رسالة عربية قبل أي عملية، لا بعدها
        try:
            _d = str(settings.get('saveDir') or '')
            if _d and not os.path.isdir(_d):
                self.announce(t('مجلد الحفظ غير متاح الآن: ') + _d
                + t('. اختر مجلدًا آخر قبل أي عملية.'), focus=True)
                logs.info('بدء العملية مرفوض: مجلد الحفظ غير متاح | %s' % _d)
                return None
        except Exception as e:
            logs.catch(e, 'ui.start.savedir')
            # لو الأداة تفريغ والنموذج مش منزّل، شاشة تنزيله تطلع من نفسها قبل أي حاجة
        if not self.ensure_stt_model():
            return
        if tool.get('kind') == 'tts':
        # ١.٢.٢١: شاشة الأصوات ما بتفتحش على كتاب. تحويل الكتاب له مساره
        # الخاص (زرار اختر كتاب txt) من غير شاشة أصوات خالص.
            self.open_tts()
            return
        if tool.get('kind') == 'audiobook':
            _book = self._selected_book()
            if _book:
                logs.info('بدء تحويل كتاب: المسار موجود مسبقًا، فلا منتقي ملفات | %s'
                % os.path.basename(_book))
                self.start_book_audio(_book, False)
                return
        if tool.get('kind') == 'ffmpeg' and tool.get('op') == 'convert':
            self.open_convert()
            return
        if tool.get('kind') == 'bookocr':
            # شاشة الأداة (المصدر والصفحات والمحرك والصيغة) هي التأكيد نفسه
            self.start_book_ocr(tool)
            return
        if tool.get('kind') == 'recite':
            if not getattr(self, '_recite_ready', False):
                if not self.pick_recite():
                    return
        if self.current_src() == 'link':
            if tool['kind'] == 'audiobook':
                self.announce(t('أداة الكتاب بتاخد ملف من الجهاز، ليس رابط.'), focus=True)
                return
            self._open_link_box()
            self.announce(t('خانة الرابط فارغة.'),
            focus=True)
            return
        src_kind = self.current_src()
        if src_kind == 'video':
            video = True
        src = SELECTED['path'] or ''
        if not src or not os.path.exists(src):
        # بند ١: بنفتح نافذة الاختيار بنفسنا، وبعدها نكمّل على طول لو اختار
            if self.current_src() == 'folder':
                self.on_pick_folder(None)
            else:
                self.on_pick_file(None)
            src = SELECTED['path'] or ''
            if not src or not os.path.exists(src):
                self.announce(t('لا يوجد مقطع مختار. اختار المقطع من قائمة حول الأول.'),
                focus=True)
                return
        out = self._work_dir(tool)
        try:
            os.makedirs(out, exist_ok=True)
        except Exception as e:
            self.announce(t('تعذّر إنشاء مجلد العمل: ') + errtext.arabic(e), focus=True)
            return
        try:
            rng_a, rng_b = self.current_range()
            if rng_a is not None and rng_b is not None:
                logs.progress('النطاق: من %.1f إلى %.1f ثانية | المقطع: %s'
                % (rng_a, rng_b, os.path.basename(src or '')))
            else:
                logs.progress('النطاق: المقطع كامل | المقطع: %s'
                % os.path.basename(src or ''))
        except Exception as e:
            logs.catch(e, 'ui.start.range_log')
        if tool['kind'] == 'audiobook':
            if os.path.isdir(src):
                self._abort_start('رفض البدء: الكتاب ملف واحد',
                t('أداة الكتاب بتاخد ملف واحد. اختار ملف الكتاب من قائمة حول الأول.'))
                return
            ext = os.path.splitext(src)[1].lower()
            if ext not in ('.txt', '.docx', '.pdf'):
                self._abort_start('رفض البدء: صيغة الكتاب',
                t('الكتاب يكون ملف txt أو docx أو pdf.'))
                return
            if not self.confirm_book(src, out):
                self._abort_start('إلغاء البدء', t('لم يبدأ.'))
                return
                # الكتاب ملف واحد ومفيش له طول معروف قبل التحويل: التقدير صفر
            seconds = 0.0
            est_seconds = 0.0
        elif tool.get('kind') == 'recite':
        # ٢.٣.٢٠٢: التلاوة شاشتها (السورة والآيات ثم ابدأ) هي التأكيد.
        # رسالة تأكيد تانية بعدها كانت هي سبب لم يبدأ بعد ست ثوانٍ.
            seconds = ff.duration(src)
            est_seconds = self._processed_seconds(seconds)
            logs.info('التلاوة: البدء مباشرة بعد شاشة السورة والآيات | المقطع=%s'
            % os.path.basename(src or ''))
        else:
            seconds = ff.duration(src)
            # التقدير على الجزء المطلوب عمله: النطاق لو موجود، وإلا الملف كامل
            est_seconds = self._processed_seconds(seconds)
            if not self.confirm_start(tool, src, out, seconds, est_seconds):
                self._abort_start('إلغاء البدء', t('لم يبدأ.'))
                return
        voice = ttsengine.pick_voice(settings.get('voice'))
        needs_voice = tool['kind'] in ('tts', 'audiobook')
        miss = (ttsengine.plan_all() if needs_voice
        else models.plan_missing(tool['key']))
        # التلاوة: نموذج الغنة والقلقلة اختياري، يتضاف لتنزيل واحد مع الباقي
        extra = []
        if tool.get('key') == 'recite':
            try:
                extra = self.tajweed_items_if_wanted()
            except Exception as e:
                logs.catch(e, 'ui.start.tajweed_model')
                extra = []
        if miss or extra:
            if not self._ask(self.download_question(tool, miss, extra), t('تنزيل'), t('تنزيل')):
                self._abort_start('إلغاء تنزيل النموذج', t('لم يبدأ.'))
                return
            self.start_download(tool, src, out, list(miss) + list(extra), voice)
            return
            # معدل الجهاز يتعلم من طول الجزء المعالَج فعلاً، لا من طول الملف كامل
        try:
            self.clip_seconds = float(est_seconds)
        except Exception:
            self.clip_seconds = seconds
        warn = self.ram_warning(self.clip_seconds)
        if warn:
            self.announce(warn, focus=True)
            if not self._ask(warn + '\n\n' + t('أكمل؟'), 'تحذير الذاكرة'):
                self._abort_start('إلغاء تحذير الذاكرة', t('لم يبدأ.'))
                return
        self.start_job(tool, src, out, voice)

    def open_tts(self, evt=None, focus_text=False, step='choose', book_path=''):
        try:
            def make():
                d = dialogs.TtsDialog(self, step=step, book_path=book_path)
                if focus_text:
                    wx.CallAfter(d.box.SetFocus)
                self.tts_dlg = d
                return d
            try:
                dlg, _ = self._run_child(make)
            finally:
                self.tts_dlg = None
            action = getattr(dlg, 'next_action', None)
            _safe_destroy(dlg, 'ui.tts.destroy')
            # ٢.٣.١٩٧: تحويل الكتاب يبدأ بعد ما الحوار يقفل، من نفس أداة النص
            if action:
                logs.info('شاشة الأصوات: طلب بعد الإغلاق=%s' % (action[0],))
                if action[0] == 'engine':
                # ١.٢.٢٦: التنزيل من داخل الأداة، لا من الإعدادات
                # ١.٢.٢٨: نمرّر المدخل، فتعود الشاشة لمربع الكتابة لو جاء من أدخل النص
                    self.download_engine_then_tts(action[1])
                    return
                if action[0] == 'book':
                # ١.٢.١٨: الاختيار مرة واحدة: المصدر يتسجّل قبل البدء
                    try:
                        SELECTED['path'] = str(action[1] or '')
                    except Exception as e:
                        logs.catch(e, 'ui.tts.book_selected')
                    self.start_book_audio(action[1], True)
        except Exception as e:
            logs.catch(e, 'ui.open_tts')
            self.announce(t('تعذّر فتح نافذة الأصوات: ') + errtext.arabic(e), focus=True)

    def download_engine_then_tts(self, entry='text'):
        """تنزيل محرك الأصوات من داخل الأداة: سؤال واحد، ثم تفتح الشاشة تاني."""
        try:
            files = ttsengine.plan_all()
            if not files:
                wx.CallAfter(self.open_tts)
                return
            mb = models.plan_bytes(files) / (1024.0 * 1024.0)
            q = (t('تنزيل ملف تحويل النص إلى كلام') + '، '
            + texts.ar_num(int(round(mb))) + ' ' + t('ميجابايت'))
            logs.info('تنزيل المحرك من داخل الأداة: %.0f ميجا | %d ملف'
            % (mb, len(files)))
            if not self._ask(q, t('تنزيل'), t('تنزيل'), t('إلغاء')):
                logs.info('تنزيل المحرك: تراجع المستخدم قبل البدء')
                self.announce(t('لم يُنزَّل المحرك، فلم يبدأ شيء.'), focus=True)
                return
            tool = self.current_tool()
            self.start_download(tool, '', '', files, ttsengine.pick_voice(settings.get('voice')))
            self.pending = None
            self._reopen_tts = True
            self._reopen_tts_entry = 'text' if str(entry) == 'text' else 'choose'
        except Exception as e:
            logs.catch(e, 'ui.download_engine_then_tts')

    def open_convert(self):
        """شاشة تحويل الصيغ: اختر ملف، جودة، تحويل، وحفظ تلقائي بلا معاينة."""
        try:
            def make():
                _sel = str(SELECTED.get('path') or '')
                d = dialogs.ConvertDialog(self, path=_sel if os.path.isfile(_sel) else '')
                self.conv_dlg = d
                return d
            try:
                dlg, _ = self._run_child(make)
            finally:
                self.conv_dlg = None
            _safe_destroy(dlg, 'ui.convert.destroy')
        except Exception as e:
            logs.catch(e, 'ui.open_convert')
            self.announce(t('تعذّر فتح شاشة تحويل الصيغ: ') + errtext.arabic(e), focus=True)

    def pick_recite(self):
        """نافذة اختيار السورة والآيات. بترجع True لو المستخدم أكّد."""
        try:
            dlg, _ = self._run_child(lambda: dialogs.ReciteDialog(self))
            choice = dlg.result
            _safe_destroy(dlg, 'ui.recite.destroy')
            if not choice:
                self.announce(t('اتلغى التصحيح الاسترشادي للتلاوة.'))
                return False
            self.recite_choice = choice
            if choice['first'] == choice['last']:
                span = t('الآية ') + str(choice['first'])
            else:
                span = t('من الآية ') + str(choice['first']) + ' ' + t('إلى الآية ') + str(choice['last'])
            self.announce(t('التصحيح الاسترشادي للتلاوة: سورة ') + choice['name'] + '، ' + span,
            focus=True)
            return True
        except Exception as e:
            logs.catch(e, 'ui.pick_recite')
            self.announce(t('تعذّر فتح اختيار السورة: ') + errtext.arabic(e), focus=True)
            return False

    def tool_label_of(self, key):
        for one in tools.TOOLS:
            if one['key'] == key:
                return one['label']
        return key

    def _show_text_result(self, job):
        """بند ١٦: نافذة نص التفريغ فيها نسخ الأول وبعده حفظ كملف نصي، وبعدها تقفل."""
        try:
            pick = [f for f in (self.res_files or []) if f.lower().endswith('.txt')]
            if not pick:
                return
            path = pick[-1]
            with open(path, encoding='utf-8', errors='replace') as f:
                body = f.read()
                # الاسم المقترح من اسم الملف الأصلي، لا من ملف الناتج (كان يطلع نص - نص)
            base = (names.base_of(getattr(job, 'input_path', '') or '')
            or os.path.splitext(os.path.basename(path))[0])
            # ممنوع أي حفظ تلقائي: النص يفضل في مجلد العمل لحد ما يدوس حفظ كملف نص
            note = t('لم يتم الحفظ بعد: اختر «حفظ كملف نص».')
            logs.info('نص التفريغ: جاهز، ولم يُحفظ (لا حفظ تلقائي)')
            self.announce(t('نص التفريغ جاهز.'), focus=True)
            try:
                dflt = self._save_dir_now(ask=False) or ''
            except Exception as e:
                logs.catch(e, 'ui.text_result.dir')
                dflt = ''
            dlg = dialogs.TextSaveDialog(self, t('نص التفريغ'), body, dflt, base,
            note=note)
            self.Hide()
            dlg.ShowModal()
            if dlg.saved:
                self.res_saved = True
            dlg.Destroy()
            self.show_after_result()
        except Exception as e:
            logs.catch(e, 'ui.text_result')

    def start_book_ocr(self, tool):
        """شاشة تحويل الكتب المصوّرة: المصدر والصفحات والمحرك والصيغة، ثم البدء مباشرة."""
        try:
            def make():
                _sel = str(SELECTED.get('path') or '')
                d = dialogs.BookOcrDialog(self, path=_sel if os.path.exists(_sel) else '')
                self.ocr_dlg = d
                return d
            try:
                dlg, _res = self._run_child(make)
            finally:
                self.ocr_dlg = None
            choice = getattr(dlg, 'choice', None)
            _safe_destroy(dlg, 'ui.ocr.destroy')
            if not choice:
                logs.info('تحويل الكتب: أُلغيت قبل البدء')
                self.announce(t('لم يبدأ.'), focus=True)
                return False
            self.ocr_choice = choice
            src = str(choice.get('path') or '')
            try:
                SELECTED['path'] = src
            except Exception as e:
                logs.catch(e, 'ui.ocr.selected')
            out = self._work_dir(tool)
            try:
                os.makedirs(out, exist_ok=True)
            except Exception as e:
                logs.catch(e, 'ui.ocr.workdir')
                self.announce(t('تعذّر إنشاء مجلد العمل: ') + errtext.arabic(e), focus=True)
                return False
            if not self.ensure_ocr_model(tool):
                return False
            self.clip_seconds = 0.0
            self.start_job(tool, src, out, None)
            return True
        except Exception as e:
            logs.catch(e, 'ui.start_book_ocr')
            self.announce(t('تعذّر بدء تحويل الكتاب: ') + errtext.arabic(e), focus=True)
            return False

    def ensure_ocr_model(self, tool):
        """ملفات محرك التحويل: سؤال واحد وتنزيل بشريط، وبعدها العملية تبدأ لوحدها."""
        try:
            miss = models.plan_missing('bookocr')
            if not miss:
                return True
            mb = models.plan_bytes(miss) / (1024.0 * 1024.0)
            q = (t('تنزيل ملفات محرك تحويل الكتب') + '، '
                 + texts.ar_num(int(round(mb))) + ' ' + t('ميجابايت'))
            logs.info('تنزيل محرك تحويل الكتب: %.0f ميجا | %d ملف' % (mb, len(miss)))
            if not self._ask(q, t('تنزيل'), t('تنزيل'), t('إلغاء')):
                logs.info('تنزيل محرك تحويل الكتب: تراجع المستخدم قبل البدء')
                self.announce(t('لم يُنزَّل محرك التحويل، فلم يبدأ شيء.'), focus=True)
                return False
            out = self._work_dir(tool)
            self.start_download(tool, str(SELECTED.get('path') or ''), out, miss, None)
            return False
        except Exception as e:
            logs.catch(e, 'ui.ensure_ocr_model')
            return True

    def _show_ocr_result(self, job):
        """نص الكتاب في نافذة نص: نسخ، وحفظ، والحفظ يكتب كل صفحات الكتاب."""
        try:
            files = [f for f in (self.res_files or [])
                     if f.lower().endswith(('.txt', '.md'))]
            if not files:
                return
            files.sort()
            parts = []
            for p in files:
                try:
                    with open(p, encoding='utf-8', errors='replace') as f:
                        parts.append(f.read())
                except Exception as e:
                    logs.catch(e, 'ui.ocr.read')
            body = '\n\n'.join(parts)
            base = (names.base_of(getattr(job, 'input_path', '') or '')
                    or os.path.splitext(os.path.basename(files[0]))[0])
            if len(files) == 1:
                note = t('لم يتم الحفظ بعد: اختر «حفظ كملف نص».')
            else:
                note = (t('عدد الملفات: ') + texts.ar_num(len(files))
                        + t('. الحفظ يكتبها كلها في مجلد الحفظ.'))
            logs.info('نص الكتاب: جاهز | الملفات=%d | لم يُحفظ بعد' % len(files))
            self.announce(t('نص الكتاب جاهز.') + ' ' + note, focus=True)
            try:
                dflt = self._save_dir_now(ask=False) or ''
            except Exception as e:
                logs.catch(e, 'ui.ocr.dir')
                dflt = ''
            dlg = dialogs.TextSaveDialog(self, t('نص الكتاب'), body, dflt, base,
                                         note=note,
                                         files=files if len(files) > 1 else None)
            self.Hide()
            dlg.ShowModal()
            if dlg.saved:
                self.res_saved = True
            dlg.Destroy()
            self.show_after_result()
        except Exception as e:
            logs.catch(e, 'ui.ocr_result')

    def _show_recite_report(self, job):
        """بيفتح تقرير التصحيح الاسترشادي للتلاوة في نافذة نص، وبيقول أهم سطر فيه."""
        try:
            files = list(self.res_files or [])
            pick = [f for f in files if 'التصحيح الاسترشادي للتلاوة' in os.path.basename(f) and f.lower().endswith('.txt')]
            if not pick:
                pick = [f for f in files if f.lower().endswith('.txt')]
            if not pick:
                return
            txt = pick[-1]
            with open(txt, encoding='utf-8', errors='replace') as f:
                body = f.read()
            rows = [ln.strip() for ln in body.splitlines() if ln.strip()]
            if not rows:
                first = t('لا توجد أخطاء.')
            elif len(rows) == 1:
                first = rows[0]
            else:
                first = t('عدد الأخطاء: ') + texts.ar_num(len(rows))
                # ممنوع حفظ تلقائي للتقرير: يفضل في مجلد العمل، والحفظ بزرار في نفس الشاشة
                # ٢.٣.١٩٧: لا يوجد ملف CSV للتلاوة، ملف نص واحد فقط
            extra = []
            self.announce((first or t('التقرير جاهز.')) + '\n'
            + t('التقرير جاهز، واحفظه بزر «حفظ كملف نص».'), focus=True)
            try:
                dflt = self._save_dir_now(ask=False) or ''
            except Exception as e:
                logs.catch(e, 'ui.recite_report.dir')
                dflt = ''
            self.Hide()
            dialogs.TextSaveDialog(self, t('التصحيح الاسترشادي للتلاوة'), body, dflt,
            names.base_of(getattr(job, 'input_path', '') or '') or t('تقرير'),
            note=t('لم يتم الحفظ بعد: اختر «حفظ كملف نص».'),
            extra=extra).ShowModal()
            self.show_after_result()
        except Exception as e:
            logs.catch(e, 'ui.recite_report')

    def _extra(self, tool, voice):
    # النطاق يتجمّع هنا ويتحط في الآخر، عشان أي أداة ما تفقدوش
        rng_a, rng_b = self.current_range()
        extra = {}
        if tool.get('kind') == 'pymss':
        # القديم كان مثبّت cpu دايمًا، وبنمشي على نفس الطريقة.
            extra['device'] = 'cpu'
        if tool['kind'] == 'ffmpeg' and tool.get('op') == 'convert':
            c = self.current_target()
            extra = {'ext': c['ext'], 'args': c['args'], 'alt': c['alt']}
        if tool.get('kind') == 'bookocr':
            ch = getattr(self, 'ocr_choice', None) or {}
            extra = {'pages': str(ch.get('pages') or ''),
                     'fmt': str(ch.get('fmt') or 'txt')}
        if tool.get('kind') == 'recite':
            ch = getattr(self, 'recite_choice', None) or {}
            extra = {'surah': int(ch.get('surah') or 1),
            'first': int(ch.get('first') or 1),
            'last': int(ch.get('last') or 1)}
        if tool['kind'] in ('tts', 'audiobook'):
        # التشكيل وضبط المستوى مكانهم نافذة الأصوات، مش تبويب الإعدادات
            extra = {'voice': voice or ttsengine.pick_voice(None),
            'speed': str(self.tbSpeed.GetValue()),
            'tashkeel': '1' if settings.flag('tashkeel') else '0',
            'gap': '0'}
            # تنظيف الفراغات: مطفأ افتراضيًا، وبيتبعت مع أدوات الصوت اللي بتخرج ستيم صوت
        try:
            if (getattr(gaps, 'ENABLED', False) and settings.flag('gapsClean')
            and tool.get('kind') in ('pymss', 'deepfilter', 'mossformer')):
                extra['gaps'] = '1'
        except Exception as e:
            logs.catch(e, 'ui.extra.gaps')
            # النطاق آخر حاجة: لو فرع أداة استبدل extra، النطاق ما يضيعش
        if (rng_a is not None and rng_b is not None
                and tool.get('kind') != 'bookocr'):
            extra['range_a'] = rng_a
            extra['range_b'] = rng_b
            logs.info('النطاق المبعوت للعامل: من %.1f إلى %.1f ثانية | الأداة=%s'
            % (float(rng_a), float(rng_b), tool.get('key')))
        else:
            logs.info('النطاق المبعوت للعامل: المقطع كامل | الأداة=%s' % tool.get('key'))
        return extra

    def start_job(self, tool, src, out, voice=None):
        try:
            logs.info('مرحلة: بدء العملية tool=%s src=%s out=%s'
            % (tool.get('key'), os.path.basename(src or ''), out))
            # حماية من أي إعادة تشغيل متكررة للمحرك: لو فيه عملية شغالة بالفعل،
            # ما نبدأش واحدة تانية، ونقول للمستخدم مرة واحدة.
            if self.job is not None and self.job.running:
                self.announce(t('توجد عملية قائمة بالفعل.'),
                focus=True)
                return
            extra = self._extra(tool, voice)
            try:
                rng_a, rng_b = self.current_range()
                if rng_a is not None and rng_b is not None:
                    logs.progress('بدء الفصل | الأداة: %s | المقطع: %s | النطاق: من %.1f إلى %.1f ثانية'
                    % (tool.get('key'), os.path.basename(src or ''),
                    rng_a, rng_b))
                else:
                    logs.progress('بدء الفصل | الأداة: %s | المقطع: %s | النطاق: المقطع كامل'
                    % (tool.get('key'), os.path.basename(src or '')))
            except Exception as e:
                logs.catch(e, 'ui.start.progress_log')
            self.job = engine.Separation(tool['key'], src, out, model=tool.get('model', 'leap_voc'),
            extra=extra)
            self.job.start()
            logs.info('مرحلة: العامل اشتغل (%s)'
            % ('دائم' if getattr(self.job, 'shared', False) else 'عادي'))
            self._open_proc(tool)
            self.started_at = time.time()
            self.last_pct = -1
            self.last_spoken = -1
            _reset_pct_announce()
            self.got_progress = False
            self.engine_started = False
            self.gauge.SetValue(0)
            self.res_files = []
            self._show_actions(running=True)
            self._sync()
            self.timer.Start(500)
            if settings.flag('keepAwake'):
                win.set_awake(True)
            self.announce(t('بدأ %s.') % t(tool['label']), focus=True)
        except Exception as e:
            logs.catch(e, 'ui.start_job')
            try:
                if self.job is not None:
                    self.job.stop()
            except Exception as e2:
                logs.catch(e2, 'ui.start_job.stop')
            self.job = None
            self._reset_layers('فشل البدء')
            self.fail(t('تعذّر البدء العملية: ') + errtext.arabic(e), 'start_job')

    def _open_proc(self, tool):
        """تظهر شاشة العملية لوحدها، والرئيسية تختفي."""
        try:
            self._close_proc()
            self.proc_win = ProcWindow(self, t(tool['label']),
            media_seconds=self.clip_seconds,
            tts=str((tool or {}).get('key') or '') in ('tts', 'audiobook'))
            self._show_overlay(self.proc_win)
            # التركيز يبدأ على سطر الحالة/الشريط، والتاب بيلف على العناصر.
            try:
                self.proc_win.preparing()
                self.proc_win.focus_state()
            except Exception as e:
                logs.catch(e, 'ui.open_proc.focus')
        except Exception as e:
            logs.catch(e, 'ui.open_proc')
            self.fail(t('تعذّر فتح شاشة العملية: ') + errtext.arabic(e), 'open_proc')

    def _show_overlay(self, panel):
        """يعرض لوحة واحدة فوق التبويبات جوه نفس النافذة، ويهدم أي لوحة سابقة."""
        try:
            old = getattr(self, 'overlay', None)
            self.overlay = None
            if old is not None and old is not panel:
                self._destroy_panel(old)
            if not self.IsShown():
                self.Show()
            panel.SetSize(self.GetClientSize())
            try:
                self.notebook.Hide()
            except Exception as e:
                logs.catch(e, 'ui.overlay.notebook_hide')
            panel.Show(True)
            panel.Layout()
            self.overlay = panel
            try:
                panel.Raise()
            except Exception as e:
                logs.catch(e, 'ui.overlay.raise')
            if hasattr(panel, 'focus_first'):
                try:
                    panel.focus_first()
                except Exception as e:
                    logs.catch(e, 'ui.overlay.focus')
            left = sum(1 for attr in ('proc_win', 'result_win', 'overlay')
            if getattr(self, attr, None) is not None)
            logs.info('فتح: %s | المراجع=%d'
            % (str(panel.GetName() or 'لوحة'), left))
            return True
        except Exception as e:
            logs.catch(e, 'ui.overlay.show')
            return False

    def _hide_overlay(self):
        """يهدم اللوحة فعليًا (لا يخفيها فقط)، ويصفّر كل مرجع إليها."""
        try:
            panel = getattr(self, 'overlay', None)
            name = ''
            try:
                name = str(panel.GetName() or '') if panel is not None else ''
            except Exception:
                name = ''
                # المرجع يتفضّى أولًا وقبل أي نداء على العنصر
            self.overlay = None
            if panel is not None:
                self._destroy_panel(panel)
                # كل مرجع لأي لوحة/نافذة يتصفّر
            for attr in ('proc_win', 'result_win', 'overlay'):
                try:
                    setattr(self, attr, None)
                except Exception:
                    pass
            try:
                self.notebook.Show(True)
                self.notebook.Layout()
                self.Layout()
            except Exception as e:
                logs.catch(e, 'ui.overlay.notebook_show')
            left = sum(1 for attr in ('proc_win', 'result_win', 'overlay')
            if getattr(self, attr, None) is not None)
            logs.info('إغلاق: %s | دُمِّرت=True | المراجع المتبقية=%d'
            % (name or 'لوحة', left))
            return True
        except Exception as e:
            logs.catch(e, 'ui.overlay.hide')
            return False

    def on_char_hook(self, evt):
        """Esc يرجع أو يوقف، وأي مفتاح تاني يروح للوحة المعروضة (عملية أو نتيجة).

        wx بيبعت EVT_CHAR_HOOK للنافذة العليا الأول، فده بيضمن إن Enter وEsc
        والتاب والأسهم توصل للوحة قبل أي عنصر جواها.
        """
        try:
            code = evt.GetKeyCode()
        except Exception:
            code = None
            # ٢.٣.١٩٦: المسافة لا تضغط أي زر في الشاشة الرئيسية؛ الإنتر هو الذي يفعّل
        try:
            from .dialogs import eat_space_on_button
            if eat_space_on_button(evt):
                return
        except Exception as e:
            logs.catch(e, 'ui.space_guard')
        panel = getattr(self, 'overlay', None)
        if panel is not None and getattr(panel, '_own_hook', False):
        # اللوحة استقبلت المفتاح بنفسها: أي نداء تاني معناه تنفيذ مزدوج
            return
        handler = getattr(panel, 'on_key', None) if panel is not None else None
        if handler is not None:
            try:
                handler(evt)
            except Exception as e:
                logs.catch(e, 'ui.char_hook')
                try:
                    evt.Skip()
                except Exception:
                    pass
            return
        try:
            if code == getattr(wx, 'WXK_ESCAPE', 27):
                running = ((self.job is not None and self.job.running) or
                (self.pv is not None and self.pv.running) or
                (self.dl is not None and self.dl.is_alive()))
                if running:
                    self._esc_while_running()
                    return
                    # رجوع عام: قفل سطر الرابط، أو رجوع من الإعدادات للرئيسية
                if self.gb_link.IsShown():
                    self.cancel_link()
                    return
                if self.notebook.GetSelection() == TAB_SET:
                    self.notebook.SetSelection(TAB_MAIN)
                    self.announce(t('تم الرجوع إلى الشاشة الرئيسية.'))
                    return
        except Exception as e:
            logs.catch(e, 'ui.char_hook.esc')
        if self._accel_fallback(evt):
            return
        evt.Skip()

    def on_main_size(self, evt=None):
        """تكبير/تصغير النافذة: اللوحة المعروضة تاخد نفس المقاس."""
        try:
            panel = getattr(self, 'overlay', None)
            if panel is not None:
                panel.SetSize(self.GetClientSize())
                panel.Layout()
        except Exception as e:
            logs.catch(e, 'ui.overlay.size')
        try:
            if evt is not None:
                evt.Skip()
        except Exception:
            pass

    def _close_panels(self, reason='إغلاق'):
        """مسار التنظيف الوحيد: يهدم كل اللوحات ويصفّر المراجع، مهما كان سبب الإنهاء.

        لو مفيش لوحة مفتوحة يرجع بلا شغل وبلا سطر: تكرار النداء في الإلغاء
        الواحد ما يعملش شغل تاني ولا يكتب سطر تاني.
        """
        if not any(getattr(self, a, None) is not None
        for a in ('proc_win', 'result_win', 'overlay')):
        # مفيش لوحة مفتوحة: يكفي ضمان ظهور الرئيسية، بلا سطر في السجل
            try:
                self.notebook.Show(True)
                self.notebook.Layout()
                self.Layout()
            except Exception as e:
                logs.catch(e, 'ui.close_panels.idle')
            return True
        destroyed = {'proc': False, 'result': False, 'preview': False}
        for attr, key in (('proc_win', 'proc'), ('result_win', 'result')):
            panel = getattr(self, attr, None)
            try:
                setattr(self, attr, None)
            except Exception:
                pass
            if panel is not None:
                try:
                    self._destroy_panel(panel)
                    destroyed[key] = True
                except RuntimeError:
                    pass
                except Exception as e:
                    logs.catch(e, 'ui.close_panels.' + key)
        panel = getattr(self, 'overlay', None)
        self.overlay = None
        if panel is not None:
            try:
                self._destroy_panel(panel)
            except RuntimeError:
                pass
            except Exception as e:
                logs.catch(e, 'ui.close_panels.overlay')
        try:
            self.notebook.Show(True)
            self.notebook.Layout()
            self.Layout()
        except Exception as e:
            logs.catch(e, 'ui.close_panels.notebook')
        left = sum(1 for attr in ('proc_win', 'result_win', 'overlay')
        if getattr(self, attr, None) is not None)
        logs.info('%s: دُمِّرت لوحة العملية=%s | لوحة النتيجة=%s | المراجع المتبقية=%d'
        % (reason, destroyed['proc'], destroyed['result'], left))
        return left == 0

    def tajweed_items_if_wanted(self):
        """ملفات نموذج الغنة والقلقة لو المستخدم موافق عليه (بلا سؤال هنا).

        السؤال نفسه بيتجمّع مع سؤال نموذج التفريغ في رسالة واحدة، عشان
        المستخدم ما يتسألش مرتين وينزّل حاجتين ورا بعض.
        """
        try:
            items = models.tajweed_missing()
        except Exception as e:
            logs.catch(e, 'ui.tajweed_model.missing')
            return []
        if not items:
            return []
        if settings.flag('tajweedModelNo'):
            logs.info('نموذج الغنة والقلقة: رفضه المستخدم قبل ذلك، لا سؤال')
            return []
        return items

    @staticmethod
    def _mb(items):
        """الحجم بالميجا العادية (١٠٠٠×١٠٠٠) كما يراه المستخدم في الويندوز."""
        try:
            return models.plan_bytes(items) / 1000000.0
        except Exception:
            return 0.0

    def download_question(self, tool, miss, extra):
        """سطر واحد: اسم النموذج وحجمه، بلا أي شرح.

        قرار أبو بدر: «قصّرها لأقصى درجة: سطر واحد فيه اسم النموذجين وحجمهم».
        """
        if miss and extra:
            return (t('ملف تفريغ التلاوة %.0f ميجا، وملف التجويد %.0f ميجا.')
            % (self._mb(miss), self._mb(extra)))
        if extra:
            return t('ملف التجويد %.0f ميجا.') % self._mb(extra)
        return t('التنزيل المطلوب: %.0f ميجا.') % self._mb(miss)

    def ask_tajweed_model(self):
        """نموذج الغنة والقلقلة اختياري: يسأل مرة واحدة، والرفض يُحفظ فلا يتكرر."""
        try:
            items = models.tajweed_missing()
        except Exception as e:
            logs.catch(e, 'ui.tajweed_model.missing')
            return []
        if not items:
            return []
        if settings.flag('tajweedModelNo'):
            logs.info('نموذج التجويد: رفضه المستخدم قبل ذلك، لا سؤال')
            return []
        try:
            mb = models.plan_bytes(items) / (1024.0 * 1024.0)
        except Exception:
            mb = 0.0
        q = (t('ملف الغنة والقلقلة اختياري، حجمه %.0f ميجا.') % mb + '\n'
        + t('يدقق كشف الغنة والقلقلة في التصحيح الاسترشادي للتلاوة، وبدونه تعمل الأداة '
        'بالتحليل الصوتي وحده.') + '\n\n' + t('أنزّله الآن؟'))
        if self._ask(q, t('ملف الغنة والقلقلة')):
            return items
        try:
            settings.set('tajweedModelNo', True)
        except Exception as e:
            logs.catch(e, 'ui.tajweed_model.save')
        return []

    def _abort_start(self, reason, message=None):
        """إلغاء أو رفض بعد اختيار ملف: ما يفضلش ملف محمّل ولا وظيفة ولا زر بدء.

        البرنامج يرجع كأنه فُتح للتو: لا مقطع محمّل، لا وظيفة، ولا «بدء» ظاهر،
        وآخر ملف محفوظ يُبطل. كل مسار إلغاء في البدء يمرّ من هنا.
        """
        if getattr(self, '_aborting', False):
            logs.info('إلغاء البدء: طلب مكرر أثناء الإلغاء، تُجوهل | السبب=%s' % reason)
            return 0
        self._aborting = True
        left = 0
        try:
            try:
                left = self._clear_loaded(reason)
            except Exception as e:
                logs.catch(e, 'ui.abort.clear')
                # الطبقات تُهدم مرة واحدة من _teardown_after_cancel، لا من هنا كذلك
            try:
                self._teardown_after_cancel(reason)
            except Exception as e:
                logs.catch(e, 'ui.abort.teardown')
            try:
                self._drop_work_dir(reason)
            except Exception as e:
                logs.catch(e, 'ui.abort.work')
            try:
                shown = bool(self.btnGo.IsShown())
            except Exception:
                shown = False
            logs.info('بعد الإلغاء: الملف=%r | زر البدء ظاهر=%s'
            % (SELECTED.get('path') if isinstance(SELECTED, dict) else '',
            shown))
        finally:
        # القفل يُفتح في كل الأحوال، وإلا أي خطأ يمنع أي إلغاء بعد كده
            self._aborting = False
        logs.info('إلغاء البدء: انتهى | مرة واحدة | السبب=%s' % reason)
        if message:
            self.announce(message, focus=True)
        return left

    def _clear_loaded(self, reason='إلغاء'):
        """بعد الإلغاء: ما يفضلش ملف محمّل ولا وظيفة ولا مقبض مفتوح.

        البرنامج يرجع كأنه فُتح للتو: زر «بدء» ما يظهرش، والمرجع للوظيفة يتفضّى.
        """
        handles = 0
        job = getattr(self, 'job', None)
        if job is not None:
            proc = getattr(job, 'proc', None)
            if proc is not None:
                handles += 1
                try:
                    if proc.poll() is None:
                        proc.kill()
                except Exception as e:
                    logs.catch(e, 'ui.clear.kill')
            try:
                if getattr(job, 'running', False):
                    job.stop()
            except Exception as e:
                logs.catch(e, 'ui.clear.stop')
        self.job = None
        dl = getattr(self, 'dl', None)
        if dl is not None:
            try:
                if getattr(dl, 'is_alive', lambda: False)():
                    dl.stop()
                    handles += 1
            except Exception as e:
                logs.catch(e, 'ui.clear.download')
        try:
            if isinstance(SELECTED, dict):
                SELECTED['path'] = ''
        except Exception as e:
            logs.catch(e, 'ui.clear.selected')
        try:
        # الإلغاء يُبطل آخر ملف محفوظ، فلا يبدأ شيء من ملف قديم
            if settings.get('lastInput'):
                settings.set('lastInput', '')
        except Exception as e:
            logs.catch(e, 'ui.clear.last_input')
        for attr, val in (('pending', None), ('pv_pending', None),
        ('res_files', []), ('res_saved', False),
        ('range_choice', (None, None)),
        ('clip_seconds', 0.0), ('res_index', 0),
        ('got_progress', False), ('engine_started', False)):
            try:
                setattr(self, attr, val)
            except Exception as e:
                logs.catch(e, 'ui.clear.' + attr)
        left = sum(1 for attr in ('job', 'pending', 'pv_pending')
        if getattr(self, attr, None) is not None)
        logs.info('%s: الملف المحمّل=None | الوظيفة=None | المقابض المفتوحة=%d'
        % (reason, handles + left))
        try:
        # الزر والحقول تُخفي فورًا: المسح وحده ما يغيّرش الشاشة
            self._refresh_sel()
        except Exception as e:
            logs.catch(e, 'ui.clear.refresh')
        return handles + left

    def _visible_action_buttons(self):
        """عدد أزرار العملية الظاهرة الآن — لازم يكون صفر بعد أي إلغاء."""
        return len(self._visible_button_names())

    def _panel_button_names(self, panel):
        """أسماء أزرار لوحة (شاشة عملية/نتيجة) الظاهرة الآن، من شجرة العناصر."""
        out = []
        try:
            kids = list(panel.GetChildren())
        except Exception:
            return out
        for w in kids:
            try:
                if not w.IsShown():
                    continue
            except Exception:
                continue
            try:
                label = w.GetLabel()
            except Exception:
                label = ''
            if label:
                out.append(str(label))
                continue
            for name in self._panel_button_names(w):
                out.append(name)
        return out

    def _visible_button_names(self):
        """أسماء كل الأزرار الظاهرة الآن — بالاسم لا بالعدد.

        العدد لوحده ما يقولش مين فضل؛ السجل لازم يسمّي الأزرار عشان نعرف المسار.
        """
        names = []
        for w in list(getattr(self, '_action_buttons', []) or []):
            try:
                if w is not None and w.IsShown():
                    try:
                        names.append(str(w.GetLabel() or w.GetName() or '?'))
                    except Exception:
                        names.append('?')
            except Exception:
                pass
        for attr in ('proc_win', 'result_win', 'overlay'):
            panel = getattr(self, attr, None)
            if panel is None:
                continue
            for name in self._panel_button_names(panel):
                names.append(name)
        return names

    def _clear_result_ui(self, reason='إلغاء'):
        """القاعدة الوحيدة لكل إلغاء وفشل ورجوع: تمسح النتيجة وأزرارها كلها.

        ممنوع أي مسار يلمس أزرار النتيجة لوحده: كلهم يمرّون من هنا، وبعدها
        يتكتب سطر واحد بأسماء الأزرار الظاهرة (لازم يكون فاضي).
        """
        try:
            self.res_files = []
            self.res_saved = False
            self.res_index = 0
        except Exception as e:
            logs.catch(e, 'ui.clear_result.state')
        try:
        # اللوحات المفتوحة (شاشة العملية، شاشة النتيجة، الغلاف) تتهدم فعليًا
            self._close_panels(reason)
        except Exception as e:
            logs.catch(e, 'ui.clear_result.panels')
        try:
            self._hide_overlay()
        except Exception as e:
            logs.catch(e, 'ui.clear_result.overlay')
        try:
            self._show_actions(running=False, results=False, failed=False)
        except Exception as e:
            logs.catch(e, 'ui.clear_result.actions')
        try:
            self._refresh_sel()
        except Exception as e:
            logs.catch(e, 'ui.clear_result.refresh')
        try:
            self.pg_main.Layout()
        except Exception as e:
            logs.catch(e, 'ui.clear_result.layout')
        try:
        # النتيجة اترمت: مجلد عملها وكل مؤقتاتها مابقاش لهم لازمة
            try:
                closer = getattr(self, '_close_result_player', None)
                if closer is not None:
                    closer('النتيجة اترمت')
            except Exception as e:
                logs.catch(e, 'ui.clear_result.player')
            for d in list(getattr(self, '_pending_clean', set()) or []):
                tempdirs.drop(d, 'النتيجة اترمت')
            self._pending_clean = set()
            self._drop_work_dir('النتيجة اترمت')
            tempdirs.cleanup('النتيجة اترمت')
        except Exception as e:
            logs.catch(e, 'ui.clear_result.temps')
        names = self._visible_button_names()
        logs.info('تنظيف النتيجة: المسار=%s | أزرار ظاهرة=[%s]'
        % (reason, '، '.join(names) if names else ''))
        return names

    def _teardown_after_cancel(self, reason='إلغاء'):
        """الإلغاء يهدم كل الشاشات: شاشة العملية، لوحة النتيجة، وكل أزرارها.

        بعد الإلغاء ما يفضلش زر مركون جنب الشاشة الرئيسية — لا حفظ ولا معاينة
        ولا صوت — ولا زر لا يعمل.
        """
        proc = getattr(self, 'proc_win', None) is not None
        res = getattr(self, 'result_win', None) is not None
        try:
        # نتائج التشغيل الملغى ما تبقاش أساسًا لأزرار الحفظ
            self.res_files = []
            self.res_saved = False
        except Exception as e:
            logs.catch(e, 'ui.cancel.res_files')
        try:
        # مسار التنظيف الوحيد: يهدم اللوحات ويرجّع الأزرار
            self._reset_layers(reason)
        except Exception as e:
            logs.catch(e, 'ui.cancel.reset')
            # القاعدة الوحيدة: مسح النتيجة وأزرارها، وسطر بأسمائها
        left = len(self._clear_result_ui(reason) or [])
        logs.info('إلغاء: هُدمت شاشة العملية=%s | لوحة النتيجة=%s | أزرار باقية=%d'
        % (proc, res, left))
        return left

    def _reset_layers(self, reason='إغلاق', keep_results=False):
        """مسار التنظيف الوحيد لكل إنهاء: يهدم اللوحات، يرجّع الأزرار، يزامن الحالة.

        أزرار النتيجة ما ترجعش من هنا لوحدها: اللي عايزها يطلبها صريحًا
        (`keep_results=True`)، وإلا أي إلغاء كان بيرجّع أزرار نتيجة قديمة.
        """
        try:
            self.timer.Stop()
        except Exception as e:
            logs.catch(e, 'ui.reset.timer')
        try:
            self.beep_timer.Stop()
        except Exception as e:
            logs.catch(e, 'ui.reset.beep')
        if settings.flag('keepAwake'):
            try:
                win.set_awake(False)
            except Exception as e:
                logs.catch(e, 'ui.reset.awake')
        try:
            clean = self._close_panels(reason)
        except RuntimeError:
        # لوحة مدمَّرة سلفًا: مفيش خطأ يستاهل الإزعاج
            clean = True
        try:
            self._show_actions(running=False,
            results=bool(self.res_files) if keep_results else False)
        except Exception as e:
            logs.catch(e, 'ui.reset.actions')
        try:
            self._sync()
        except Exception as e:
            logs.catch(e, 'ui.reset.sync')
        try:
            _names = self._visible_button_names()
            logs.info('تنظيف الطبقات: المسار=%s | أزرار ظاهرة=[%s]'
            % (reason, '، '.join(_names) if _names else ''))
        except Exception as e:
            logs.catch(e, 'ui.reset.log')
        return clean

    def _close_proc(self):
        """تقفل شاشة العملية وترجع الرئيسية: نفس مسار التنظيف الوحيد."""
        return self._reset_layers('إغلاق شاشة العملية')

    def _open_download_screen(self, tool=None, title=None, kind='model'):
        """شاشة التنزيل: نفس شاشة العملية — شريط ونسبة ومنقضي ومتبقي وزر إيقاف.

        نفس الشاشة للنموذج والصوت: التنزيل من غير شاشة كان بيخلّي المستخدم
        ما يعرفش هو وصل لفين.
        """
        try:
            self._close_proc()
            self._dl_kind = kind
            if title is None:
                title = t('تنزيل ملف ') + t((tool or {}).get('label') or '')
            self.proc_win = ProcWindow(self, title, media_seconds=0.0)
            self.proc_win.started_at = time.time()
            self._show_overlay(self.proc_win)
            self.proc_win.preparing()
            self.proc_win.focus_state()
            logs.info('شاشة التنزيل: فُتحت | النوع=%s | الأداة=%s'
            % (kind, (tool or {}).get('key', '-')))
        except Exception as e:
            logs.catch(e, 'ui.download_screen')

    def _download_busy(self):
        """تنزيل شغّال؟ نقول للمستخدم بالكلام، بدل ما الزر يبقى معطّل من غير تفسير."""
        try:
            dl = self.dl
            if dl is None or not dl.is_alive():
                return False
            self.announce(t('التنزيل جارٍ الآن. للإنهاء اضغط إيقاف العملية.'), focus=True)
            return True
        except Exception as e:
            logs.catch(e, 'ui.download_busy')
            return False

    def start_download(self, tool, src, out, files, voice=None):
        try:
            if self.dl is not None and self.dl.is_alive():
                self.announce(t('التنزيل جارٍ الآن. للإنهاء اضغط إيقاف العملية.'), focus=True)
                return
        # بنحفظ الصوت المختار مع الطلب: من غيره بعد التنزيل بيرجع للصوت الافتراضي
            self.pending = (tool, src, out, voice)
            self._dl_tool = tool
            self._dl_voice = ''
            # الشريط يظهر قبل بدء التنزيل بنسبة صفر، مش بعده
            self._open_download_screen(tool)
            self.dl = download.Job(files, models.model_dir())
            self.dl.start()
            self.last_pct = -1
            self.dl_started = time.time()
            self.dl_said = -1
            self.gauge.SetValue(0)
            self._sync()
            # زر الإيقاف يظهر أثناء التنزيل: كل تنزيل له مخرج
            try:
                self._show_actions(running=True)
            except Exception as e:
                logs.catch(e, 'ui.start_download.actions')
            self.timer.Start(500)
            # ١.٢.٢٨: الحجم قيل في السؤال، فلا يُعاد في الإعلان
            self.announce(t('بدأ التنزيل.'), focus=True)
        except Exception as e:
            logs.catch(e, 'ui.start_download')
            self.dl = None
            self._sync()
            self.fail(t('تعذّر البدء التنزيل: ') + errtext.arabic(e), 'start_download')

    def on_beep(self, evt):
        """صفارة «الشغل شغال» كل 20 ثانية: إجبارية، بنغمة عالية مختلفة عن صفارة الخطأ.

        الخطأ 300 هرتز × 4، والشغل 900 هرتز × 120 مللي — الصوتين ما يتلخبطوش.
        """
        try:
            busy = ((self.job is not None and self.job.running) or
            (self.pv is not None and self.pv.running) or
            (self.dl is not None and self.dl.is_alive()))
            if not busy:
                self.beep_timer.Stop()
                return
            win.beep_seq([(900, 120)])
        except Exception as e:
            logs.catch(e, 'ui.beep')

    def on_timer(self, evt):
        try:
            if self._watch_download():
                return
            if self.job is None:
                self.timer.Stop()
                return
            self._poll_job(self.job)
            self._log_progress()
            if self.job.finished:
                self.timer.Stop()
                self._finish()
        except Exception as e:
            logs.catch(e, 'ui.timer')

    def _poll_job(self, job):
        for ev in job.poll():
            kind = ev.get('event')
            if kind == 'stage':
            # مرحلة جديدة: تتكتب دايماً، عشان يعرف إيه اللي بيحصل
                msg = str(ev.get('msg', ''))
                if 'المحرك يعمل' in msg:
                    self.engine_started = True
                self.announce(msg)
            elif kind == 'progress':
                pct = int(ev.get('pct') or 0)
                self.got_progress = True
                left = ev.get('left')
                pw = getattr(self, 'proc_win', None)
                # شريط واحد بس: شاشة العملية لو مفتوحة، وإلا شريط الرئيسية
                if pw is not None:
                # الوقت المتبقي بيتحدّث حتى لو النسبة زي ما هي
                    if pct != self.last_pct or left is not None:
                        pw.pct(pct, left=left)
                if pct != self.last_pct:
                    self.last_pct = pct
                    if pw is None:
                        self.gauge.SetValue(max(0, min(100, pct)))
                    self._status_time(pct)
            elif kind == 'fatal':
                self.announce(t('فشل: ') + str(ev.get('msg', '')), focus=True)

    def _offer_model_download(self, reason):
        """نموذج ناقص ورا الفشل؟ يعرض تنزيله ويبدأه، بدل ما يقف على رسالة."""
        try:
            tool = self.current_tool()
            key = tool.get('key')
            voice = ttsengine.pick_voice(settings.get('voice'))
            need_voice = tool.get('kind') in ('tts', 'audiobook')
            miss = (ttsengine.plan_all() if need_voice
            else models.plan_missing(key))
            if not miss and not _model_reason(reason):
                return False
            if not miss:
                miss = models.only_binaries(models.download_items(key))
            if not miss:
                return False
            mb = models.plan_bytes(miss) / (1024.0 * 1024.0)
            logs.info('فشل بسبب النموذج: عرض التنزيل | الأداة=%s | ملفات=%d | %.0f ميجا'
            % (key, len(miss), mb))
            q = (t('نموذج %s غير مكتمل على هذا الجهاز، وحجمه %.0f ميجابايت. '
            'هل تريد تنزيله الآن؟') % (t(tool['label']), mb))
            if not self._ask(q, t('تنزيل'), t('تنزيل'), t('إلغاء')):
                self.announce(t('لم أُنزّل النموذج.'), focus=True)
                return False
            self.pending_pick = True
            self.start_download(tool, '', '', list(miss), voice)
            return True
        except Exception as e:
            logs.catch(e, 'ui.offer_model_download')
            return False

    def _status_time(self, pct):
        """نسبة قصيرة فقط على الشاشة وللقارئ. الوقت المتبقي في شاشة العملية."""
        try:
            if not self.started_at:
                return
            line = t('النسبة ') + '%d%%' % int(pct)
            self.SetStatus(line)
            self._say_reader(line)
            if getattr(self, 'proc_win', None) is not None:
                self.proc_win.pct(int(pct))
        except Exception as e:
            logs.catch(e, 'ui.status_time')

    def _save_rate(self, rc, files, elapsed):
        """يحفظ معدل المعالجة الحقيقي (ثواني لكل ثانية صوت) لآخر عملية ناجحة."""
        if rc not in (0, None) or not files:
            return
        pw = getattr(self, 'proc_win', None)
        media = float(getattr(pw, 'media_seconds', 0) or 0) if pw is not None else 0.0
        if media <= 1:
            return
        start = getattr(pw, '_engine_at', 0) if pw is not None else 0
        work = (time.time() - start) if start else float(elapsed or 0)
        if work <= 1:
            return
        rate = round(work / media, 3)
        if 0.2 < rate < 1000:
            settings.set('sepRate', rate)
            logs.info('معدل المعالجة المحفوظ: %.2f ثانية لكل ثانية صوت' % rate)

    def _log_progress(self):
        """سطر في السجل كل ٥ ثواني: النسبة وحدها، بلا وقت ولا تقدير."""
        job = self.job
        if job is None or not job.running:
            return
        now = time.time()
        if now - self.last_log_ts < 5:
            return
        self.last_log_ts = now
        pct = max(0, min(100, self.last_pct))
        shown = 0
        rate = 0.0
        pw = getattr(self, 'proc_win', None)
        if pw is not None:
            try:
                shown = int(getattr(pw, '_disp_pct', 0) or 0)
                rate = float(pw._rate())
            except Exception:
                pass
        if shown and not getattr(pw, 'tts', False):
            logs.info('تقدم: تقديري %d%% (معدل محفوظ %.1f) | حقيقي %d%%'
            % (shown, rate, pct))
        else:
            logs.info('تقدم: %d%%' % pct)
        if not getattr(self, 'got_progress', False) and (now - self.started_at) >= 3:
            if getattr(self, 'engine_started', False):
                self._say_reader(t('المحرك يعمل'))
            else:
                self._say_reader(t('يجري تجهيز المحرك'))

    def _download_text(self, dl, pct):
        """نص تقدّم التنزيل: النسبة والحجم من الإجمالي والمنقضي والمتبقي."""
        try:
            done = float(getattr(dl, 'done', 0) or 0) / (1024.0 * 1024.0)
        except Exception:
            done = 0.0
        try:
            total = float(getattr(dl, 'total', 0) or 0) / (1024.0 * 1024.0)
        except Exception:
            total = 0.0
        try:
            spent = max(0.0, time.time() - float(getattr(self, 'dl_started', 0) or 0))
        except Exception:
            spent = 0.0
        left = None
        if pct >= 3 and spent > 1:
            left = spent * (100.0 - pct) / float(pct)
        kind = getattr(self, '_dl_kind', 'model')
        label = {'voice': 'جارٍ تنزيل الصوت: ',
        'tashkeel': 'جارٍ تنزيل نموذج التشكيل: '}.get(kind, 'جارٍ تنزيل النموذج: ')
        txt = download_progress_text(done, total, spent, pct, left, label)
        # المحاولة الحالية: لما التنزيل يعيد المحاولة المستخدم لازم يعرف
        try:
            att = int(getattr(dl, 'attempt', 0) or 0)
            tries = int(getattr(dl, 'attempts', 0) or 0)
        except Exception:
            att, tries = 0, 0
        if tries > 1 and 0 < att <= tries:
            txt += t(' — المحاولة ') + _ar_num(att) + t(' من ') + _ar_num(tries)
        return txt, done, total, spent, left

    def _watch_download(self):
        dl = self.dl
        if dl is None:
            return False
        pct = dl.percent
        if pct != self.last_pct:
            self.last_pct = pct
            self.gauge.SetValue(pct)
            txt, done, total, spent, left = self._download_text(dl, pct)
            pw = getattr(self, 'proc_win', None)
            if pw is not None:
                try:
                    pw.pct(pct, say=False)
                    pw.lbl_state.SetLabel(txt)
                    pw.set_name(pw.lbl_state, txt)
                except Exception as e:
                    logs.catch(e, 'ui.download.proc')
                    # سطر السجل المطلوب: الأداة والملف والحجم والنسبة
            try:
                cur_file = ''
                acc = 0
                for f in (getattr(dl, 'files', None) or []):
                    acc += int(f.get('size') or 0)
                    if int(getattr(dl, 'done', 0) or 0) <= acc:
                        cur_file = f.get('name') or ''
                        break
                logs.info('تنزيل النموذج: الأداة=%s | الحجم=%d | نسبة=%d%%'
                % ((getattr(self, '_dl_tool', None) or {}).get('key', '?'),
                int(getattr(dl, 'total', 0) or 0), int(pct)))
            except Exception as e:
                logs.catch(e, 'ui.download.log')
            try:
                self.lSel.Show()
                self.lSel.SetLabel(txt)
                self.set_name(self.lSel, txt)
                self.pg_main.Layout()
            except Exception as e:
                logs.catch(e, 'ui.download.text')
            logs.info('تنزيل النموذج: %s | %.1f من %.1f ميجا | منقضي %.0f | متبقي %s'
            % (txt, done, total, spent,
            '؟' if left is None else '%.0f' % left))
            # إعلان كل ١٠٪ لا مع كل تحديث: بلا إزعاج وبلا صمت
            if int(pct // 10) != getattr(self, 'dl_said', -1):
                self.dl_said = int(pct // 10)
                if getattr(self, '_dl_kind', 'model') == 'voice':
                    who = getattr(self, '_dl_voice', '') or ''
                    self.announce(t('جارٍ تنزيل صوت ') + who + '… '
                    + _ar_num(int(pct)) + '٪')
                else:
                    label = (getattr(self, '_dl_tool', None) or {}).get('label') or ''
                    self.announce(t('جارٍ تنزيل ملف ') + t(label) + '… '
                    + _ar_num(int(pct)) + '٪')
        if not dl.finished:
            return True
        self.dl = None
        pending, self.pending = self.pending, None
        self._sync()
        if dl.error:
            logs.info('تنزيل النموذج: فشل | السبب=%s' % dl.error)
            # الفشل كان بيسيب شاشة التنزيل وأزرارها مفتوحة: المسار الوحيد ينضّفها
            try:
                self._clear_loaded('فشل التنزيل')
            except Exception as e:
                logs.catch(e, 'ui.download.fail_clear')
            self._clear_result_ui('فشل التنزيل')
            try:
                _tries = int(getattr(dl, 'attempts', 0) or 0)
            except Exception:
                _tries = 0
            if _tries > 1:
                _msg = t('لم يكتمل التنزيل بعد ') + _ar_num(_tries) + t(' محاولات: ') + dl.error
            else:
                _msg = t('لم يكتمل التنزيل: ') + dl.error
                # ٢.٣.٢٠١: فشل التنزيل يفتح نافذة التقرير المشتركة، مش إعلان صوتي بس
            self.fail(_msg, 'download')
            return True
        if dl.stopped:
            logs.info('تنزيل النموذج: أُلغيت بأمر المستخدم')
            # الإلغاء يرجّع البرنامج كأنه فُتح للتو: لا ملف محمّل ولا زر بدء
            try:
                self._clear_loaded('إلغاء تنزيل النموذج')
            except Exception as e:
                logs.catch(e, 'ui.download.stop_clear')
            self._clear_result_ui('إلغاء تنزيل النموذج (تأكيد)')
            self.announce(t('أُلغيت عملية التنزيل.'), focus=True)
            return True
        try:
        # الشريط يتشال بعد النجاح، ومعاه شاشة التنزيل
            self._hide_overlay()
        except Exception as e:
            logs.catch(e, 'ui.download.close_done')
        if getattr(self, '_dl_kind', 'model') == 'voice':
        # تنزيل صوت: خلص خلاص، مفيش عملية بتستناه
            logs.info('تنزيل الصوت: تم | %s' % (getattr(self, '_dl_voice', '') or ''))
            # ١.٢.٢١: تحقق من البصمات بعد التنزيل، وقول للمستخدم النسخة متطابقة
            # قبل ما يبدأ أي تحويل. التحقق ده مرة واحدة بعد التنزيل بس.
            _key = str(getattr(self, '_dl_voice_key', '') or '')
            _bad = []
            try:
                if _key:
                    _bad = [f for f in ttsengine.voice_missing(_key)]
            except Exception as e:
                logs.catch(e, 'ui.voice_verify')
            if _bad:
                logs.info('تنزيل الصوت: البصمة غير مطابقة | الصوت=%s | الملفات=[%s]'
                % (_key, '، '.join('%s (%s)' % (r['name'], r['why'])
                for r in _bad)))
                self.announce(t('الصوت المنزّل نسخة قديمة وغير متوافق. '
                'احذفه من الإعدادات ثم نزّله مرة أخرى.'), focus=True)
                return True
            logs.info('تنزيل الصوت: البصمة مطابقة لكل الملفات | الصوت=%s' % (_key or '-'))
            self.announce(t('تم تنزيل الصوت. النسخة متطابقة.'), focus=True)
            return True
        try:
            self.lSel.Hide()
            self._show_actions(running=False)
            self._refresh_sel()
        except Exception as e:
            logs.catch(e, 'ui.download.done')
            # سطر التشخيص المطلوب بعد مسار النجاح كمان: لازم يبان فاضي
        try:
            _names = self._visible_button_names()
            logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
            % ('انتهاء تنزيل النموذج', '، '.join(_names) if _names else ''))
        except Exception as e:
            logs.catch(e, 'ui.download.done_log')
        self.announce(t('تم تنزيل الملف.'))
        self.refresh_tashkeel()
        if getattr(self, '_reopen_tts', False):
        # ١.٢.٢٦: بعد تنزيل المحرك ترجع شاشة الأصوات تلقائيًا
        # ١.٢.٢٨: بلا إعلان ثانٍ؛ تم تنزيل الملف. فوق كفاية
            self._reopen_tts = False
            _entry = str(getattr(self, '_reopen_tts_entry', 'choose') or 'choose')
            self._reopen_tts_entry = ''
            # ١.٢.٢٨: مربع الكتابة يفتح على طول لو المدخل كان أدخل النص
            wx.CallAfter(lambda: self.open_tts(step=_entry, focus_text=(_entry == 'text')))
            return True
        if getattr(self, 'pending_pick', False):
        # تنزيل نموذج قبل اختيار الملف: نفتح الاختيار تلقائيًا بعد اكتماله
            self.pending_pick = False
            self.announce(t('اكتمل التنزيل.'), focus=True)
            wx.CallAfter(self.on_pick_any)
            return True
        self.announce(t('خلص التنزيل. ببدأ العملية.'), focus=True)
        if pending:
            self.start_job(*pending)
        return True

    def _finish(self):
        self._reset_layers('انتهاء العملية')
        job, self.job = self.job, None
        try:
        # ملفات الوظيفة (job.json/progress) انتهت حاجتها بمجرد ما المحرك خلص
            if job is not None:
                tempdirs.drop(getattr(job, 'tmp_dir', ''), 'انتهاء العملية')
        except Exception as e:
            logs.catch(e, 'ui.finish.temp')
        self.beep_timer.Stop()
        self._sync()
        elapsed = time.time() - self.started_at if self.started_at else 0
        files = job.result_files()
        rc = getattr(job, 'rc', None)
        try:
            self._save_rate(rc, files, elapsed)
        except Exception as e:
            logs.catch(e, 'ui.save_rate')
        reason = str(job.error or '')
        if not reason and not files:
            if rc in (0, None):
                reason = t('المحرك خرج بدون أي ملف ناتج.')
            else:
                reason = t('المحرك توقف بكود ') + str(rc) + t(' بدون أي ملف ناتج.')
        elif not reason and rc not in (0, None):
            reason = t('المحرك رجّع كود خطأ ') + str(rc) + t(' بعد أن كتب ملفات.')
        if reason:
            self._reset_layers('فشل العملية')
            self._show_actions(running=False, results=False, failed=True)
            # فشل العملية: مجلد العمل وملفاته الجزئية لا يبقون على القرص
            self._drop_work_dir('فشل العملية')
            # لو السبب نموذج ناقص: يتعرض تنزيله ويبدأ، بدل ما العملية تقف على رسالة
            if self._offer_model_download(reason):
                return
            msg = t('فشل: ') + reason
            try:
                tail = job.worker_tail()
            except Exception as e:
                logs.catch(e, 'ui.finish.tail')
                tail = ''
            if tail:
                msg += '\n' + t('آخر ما قاله المحرك: ') + tail
            if files:
                msg += '\n' + t('توجد ملفات في المجلد، لكن المحرك لم يكمل بنجاح.')
            msg += '\n' + t('السجل: ') + logs.log_path()
            self.fail(msg + '\n' + t('كود المحرك: ') + str(rc), 'finish')
            return
        if self.clip_seconds > 1 and elapsed > 1:
            rates = dict(settings.get('rates') or {})
            rates[job.tool_key] = round(elapsed / self.clip_seconds, 4)
            try:
                logs.info('معدل جديد: الأداة=%s | المنقضي=%.1f | المدة المعالجة=%.1f | المعدل=%.4f'
                % (job.tool_key, elapsed, self.clip_seconds,
                rates[job.tool_key]))
            except Exception as e:
                logs.catch(e, 'ui.rate.log')
            settings.set('rates', rates)
        self.res_files = files
        self.run_tool_key = str(getattr(job, 'tool_key', '') or '')
        self.saved_paths = set()
        if getattr(job, 'tool_key', '') == 'recite':
            self._show_recite_report(job)
        if getattr(job, 'tool_key', '') == 'transcribe':
            self._show_text_result(job)
        if getattr(job, 'tool_key', '') == 'bookocr':
            self._show_ocr_result(job)
        self.res_saved = False
        self.gauge.SetValue(100)
        if settings.flag('keepAwake'):
            win.set_awake(False)
        logs.info('مرحلة: انتهى العمل بعد %s، وعدد النواتج %d'
        % (self.fmt_span(elapsed), len(self.res_files or [])))
        out_paths = [r['path'] for r in self._result_rows()] or list(self.res_files or [])
        names = '\n'.join(os.path.basename(f) for f in out_paths[:12])
        # ممنوع نقول المجلد: مجلد الحفظ والملفات مش هناك: النواتج بتفضل في
        # مجلد عمل مؤقت لحد ما المستخدم يدوس حفظ (إلا النص والتقرير اللي
        # بيتكتبوا في المجلد فورًا). الكلام بيتقال على حسب مكان الملفات فعلًا.
        try:
            _save = os.path.realpath(self.save_dir())
            in_save = bool(out_paths) and all(
            os.path.dirname(os.path.realpath(f)) == _save for f in out_paths)
        except Exception as e:
            logs.catch(e, 'ui.finish.where')
            in_save = False
        if in_save:
            where = t('المجلد: ') + self.save_dir()
        else:
            where = t('النواتج جاهزة، وتُحفظ من شاشة النتيجة بزر الحفظ.')
        self.announce(t('تمت العملية بنجاح') + '.\n' + where
        + '\n' + (names or t('(لا يوجد ملفات)')), focus=True)
        win.beep_ready()
        rows = self._result_rows(self.run_tool_key)
        if rows and job.tool_key not in ('transcribe', 'recite', 'bookocr'):
            self.open_result_window(t(self.tool_label_of(job.tool_key)) + ' — ' + t('النتيجة'),
            rows, getattr(job, 'input_path', ''))

    def _result_rows(self, tool_key=None):
        """صفوف شاشة النتيجة: الصوت أولًا، ثم ناتج الأداة، ثم الأصل (يُضاف في الشاشة)."""
        rows = []
        tool_key = tool_key or str(getattr(self, 'run_tool_key', '') or '')
        if not tool_key:
            try:
                tool_key = (self.current_tool() or {}).get('key')
            except Exception:
                tool_key = None
        seen_vocals = False
        for st in self._stems(tool_key):
            if not st['key']:
                continue
            key = st['key']
            if key == 'vocals' and not seen_vocals:
                label = t('الصوت')
                seen_vocals = True
            elif key == 'second' and tool_key == 'silence':
            # إزالة الصمت: ناتجها الوحيد هو الصوت نفسه (قرار أبو بدر)
                label = t('الصوت')
            elif key == 'vocals':
                label = t('الناتج الثاني')
            else:
                label = kind_display(key, tool_key)
                # label للعرض (الصدى)، وkind_label لأسماء الملفات المحفوظة (صدى)
            rows.append({'key': key, 'path': st['path'], 'label': label,
            'kind_label': kind_label(key, tool_key) or label})
            # الترتيب الطبيعي لكل أداة: الصوت أولًا، ثم بقية الستيمات بترتيب النموذج
        order = list(TOOL_STEM_KEYS.get(tool_key or '', ()))

        def _rank(row):
            k = row['key']
            if k in order:
                return order.index(k)
            return len(order) + (0 if k == 'vocals' else 1)

        rows.sort(key=_rank)
        return rows

    def open_result_window(self, title, rows, source_path='', tool_key=''):
        """بيفتح شاشة النتيجة المستقلة، والرئيسية تختفي وراها."""
        try:
            self._close_proc()
            self.result_win = ResultWindow(self, title, rows, source_path,
            tool_key=tool_key or str(
            getattr(self, 'run_tool_key', '') or ''))
            self._show_overlay(self.result_win)
        except Exception as e:
            logs.catch(e, 'ui.result_window')
            # ممنوع البرنامج يفضل من غير شاشة ظاهرة
            try:
                self._hide_overlay()
            except Exception as e2:
                logs.catch(e2, 'ui.result_window.show')
            self.announce(t('تعذّر فتح شاشة النتيجة: ') + errtext.arabic(e), focus=True)

    def show_after_result(self):
        """بعد إغلاق شاشة النتيجة: التبويبات ترجع، والنتيجة تتصفّر لو حُفظت."""
        try:
        # الملف لازم يبقى مقفول قبل ما نمسح مجلد العمل
            try:
                closer = getattr(self, '_close_result_player', None)
                if closer is not None:
                    closer('رجوع من شاشة النتيجة')
            except Exception as e:
                logs.catch(e, 'ui.after_result.player')
            for d in list(getattr(self, '_pending_clean', set()) or []):
                try:
                    shutil.rmtree(d, ignore_errors=True)
                    logs.info('مجلد العمل: حُذف بعد إغلاق النتيجة | المسار=%s' % d)
                except Exception as e:
                    logs.catch(e, 'ui.clean_work.after')
            self._pending_clean = set()
            win_ = getattr(self, 'result_win', None)
            if win_ is not None:
            # فك تدريجي بخطوات مسجلة: أي انهيار native بيبان عنده آخر خطوة
                try:
                    win_._teardown('إغلاق شاشة النتيجة')
                except Exception as e:
                    logs.catch(e, 'ui.result_win.teardown')
                try:
                    win_.Destroy()
                except Exception as e:
                    logs.catch(e, 'ui.result_win.destroy')
                self.result_win = None
            self._hide_overlay()
            # الرئيسية ترجع ظاهرة ومركّزة دايمًا، مش بس لو كانت مخفية
            try:
                self.Show(True)
                self.Raise()
                self.notebook.Show(True)
                self.Layout()
            except Exception as e:
                logs.catch(e, 'ui.after_result.show')
            self.notebook.SetSelection(TAB_MAIN)
            self.cMode.SetFocus()
            try:
                logs.info('رجوع: النافذة الرئيسية ظاهرة=%s | التركيز=%s'
                % (bool(self.IsShown()), ux.describe_focus()))
            except Exception as e:
                logs.catch(e, 'ui.after_result.log')
            if self.res_saved:
                self.res_files = []
                self.res_saved = False
                # الرجوع للرئيسية = شاشة نضيفة: النتيجة تترمى وأزرارها تتشال.
                # الحفظ مكانه جوه شاشة النتيجة، ومفيش أزرار مركونة على الرئيسية.
            self._clear_result_ui('رجوع من شاشة النتيجة')
        except Exception as e:
            logs.catch(e, 'ui.show_after_result')

    def _close_result_player(self, reason=''):
        """يقفل مشغّل النتيجة قبل حذف مجلد العمل.

        السبب اللي اتشاف على ويندوز: المشغّل (MCI) بيفضل ماسك الملف الصوتي،
        فحذف المجلد بيفشل بـ«تعذّر حذف المؤقت»، ويتمسح بعد كده عند الكنس.
        """
        w = getattr(self, 'result_win', None)
        pl = getattr(w, 'player', None) if w is not None else None
        if pl is None:
            return False
        try:
            pl.close()
            logs.info('المشغّل: أُغلق قبل التنظيف | السبب=%s' % (reason or '-'))
            return True
        except Exception as e:
            logs.catch(e, 'ui.player.close_before_clean')
            return False

    def _stems(self, tool_key=None):
        """ملفات الناتج وأدوارها لكل أداة. الصوت أولًا، وملفات النص لها دورها."""
        tk = tool_key or str(getattr(self, 'run_tool_key', '') or '')
        if not tk:
            try:
                tk = (self.current_tool() or {}).get('key') or ''
            except Exception:
                tk = ''
        try:
            roles = list(TOOL_STEM_KEYS.get(tk, ()))
        except Exception:
            roles = []
        files = [f for f in (self.res_files or [])
        if os.path.splitext(f)[1].lower() in AUDIO_EXTS]
        docs = [f for f in (self.res_files or [])
        if os.path.splitext(f)[1].lower() in DOC_EXTS] if 'text' in roles else []
        rows = []
        for f in files:
            n = os.path.basename(f).lower()
            # اللاحقة اللي بعد آخر - هي الأصدق: صوت سلمى - موسيقى موسيقى،
            # مش صوت، لأن صوت جزء من اسم الملف الأصلي.
            tail = n.rsplit(' - ', 1)[-1] if ' - ' in n else n
            key = ''
            if 'طبول' in tail or 'drums' in tail:
                key = 'drums'
            elif 'باص' in tail or 'bass' in tail:
                key = 'bass'
            elif 'جيتار' in tail or 'guitar' in tail:
                key = 'guitar'
            elif 'بيانو' in tail or 'piano' in tail:
                key = 'piano'
            elif 'بقية الآلات' in tail:
                key = 'other'
            elif 'صمت' in tail or 'silence' in tail:
            # ناتج إزالة الصمت: صوت بدون صمت، لا صوت
                key = 'second'
            elif 'ضجيج' in tail or 'noise' in tail:
                key = 'noise'
            elif 'no breath' in tail or 'no reverb' in tail:
                key = 'vocals'
            elif any(w in tail for w in ('أنفاس', 'صدى', 'تردد', 'breath', 'reverb')):
            # الناتج المفصول بأسماء الأدوات: أنفاس، صدى، تردد
                key = 'second'
            elif 'vocal' in tail or 'صوت' in tail or 'voice' in tail:
                key = 'vocals'
            elif ('music' in tail or 'other' in tail or 'instrum' in tail
            or 'موسيقى' in tail or 'no_vocal' in tail or 'karaoke' in tail
            or 'بدون صوت' in tail):
                key = 'music'
                # لا تصنيف من الاسم الكامل: اسم الملف الأصلي نفسه قد يحتوي صوت
                # فيصير ملف الموسيقى صوت ويحفظه زر حفظ الصوت. العيب كان هنا.
            rows.append({'key': key, 'path': f})
            # الأدوار الناقصة تتأخذ من الأداة نفسها بالترتيب، لا من النص
        if roles and len(rows) <= len(roles):
            taken = set(r['key'] for r in rows if r['key'])
            free = [k for k in roles if k not in taken and k != 'text']
            for r in rows:
                if not r['key'] and free:
                    r['key'] = free.pop(0)
                    # ملفان بنفس المفتاح مستحيل: التاني بياخد الدور التاني
        seen = set()
        for r in rows:
            if r['key'] and r['key'] in seen:
                for k in roles or ('music', 'noise'):
                    if k not in seen and k != 'text':
                        r['key'] = k
                        break
            if r['key']:
                seen.add(r['key'])
        named = [r for r in rows if r['key']]
        if not named and len(rows) >= 2:
            rows[0]['key'] = 'vocals'
            rows[1]['key'] = 'music'
        elif named and len(rows) == 2:
            other = [r for r in rows if not r['key']]
            if other:
                other[0]['key'] = 'music' if named[0]['key'] == 'vocals' else 'vocals'
        for f in docs:
            rows.append({'key': 'text', 'path': f})
        return rows

    def _peak_db(self, path):
        """أعلى ذروة في الملف بالديسيبل من ffmpeg. بترجّع None لو القياس فشل."""
        rc, so, se = ff.run(['-hide_banner', '-nostdin', '-i', path, '-af', 'volumedetect',
        '-f', 'null', '-'])
        for line in (se or '').splitlines():
            if 'max_volume:' in line:
                try:
                    return float(line.split('max_volume:')[1].split('dB')[0].strip())
                except Exception as e:
                    logs.catch(e, 'ui.peak_parse')
        return None

    def _save_gain(self, path):
        """حماية قبل الحفظ مثل القديم: لو الذروة عالية، بننزّل المستوى شوية."""
        try:
            peak = self._peak_db(path)
            if peak is None:
                logs.info(t('لا يوجد قياس ذروة من ffmpeg'))
                return [], t('لا يوجد قياس ذروة من ffmpeg')
            name = os.path.basename(path)
            if peak > -0.1:
                drop = round(peak + 1.0, 1)
                logs.info('حماية من القطع: %s | الذروة %.1f dB | خفض المستوى %.1f dB'
                % (name, peak, drop))
                return ['-af', 'volume=-%.1fdB' % drop], ''
            logs.info('قياس الذروة: %s | %.1f dB | لا شيء يتغير' % (name, peak))
            return [], ''
        except Exception as e:
            logs.catch(e, 'ui.save_gain')
            return [], ''

    def _save_args(self, fmt, quality):
        q = {'high': 0, 'mid': 1, 'low': 2}.get(quality, 1)
        if fmt == 'MP3':
            return ['-c:a', 'libmp3lame', '-b:a', ['320k', '192k', '128k'][q]]
        if fmt == 'OGG':
            return ['-c:a', 'libvorbis', '-q:a', ['7', '5', '3'][q]]
        if fmt == 'FLAC':
            return ['-c:a', 'flac']
        return ['-c:a', 'pcm_s16le']


    def save_which(self, which, ask=False, dlg_parent=None):
        """حفظ من شاشة النتيجة: زر واحد = مخرج واحد فقط."""
        stems = self._stems()
        if not stems:
            self.announce(t('لا يوجد نتيجة جاهزة للحفظ.'), focus=True)
            return
        if which == 'all':
            sel = [s for s in stems if s['key']] or list(stems)
        elif which == 'vocals':
            sel = [s for s in stems if s['key'] == 'vocals']
        elif which == 'second':
            sel = [s for s in stems if s['key'] and s['key'] != 'vocals'][:1]
        else:
            sel = [s for s in stems if s['key'] == which]
        if not sel:
            self.announce(t('لا يوجد ملف لهذا الزر في هذه النتيجة.'), focus=True)
            return
        items = [(s['path'], kind_label(s['key'], (self.current_tool() or {}).get('key'))) for s in sel]
        self._save_items(items, which, ask=ask, dlg_parent=dlg_parent)

    def save_one(self, path, kind_label='', dlg_parent=None, copy_only=False):
        """يحفظ ملفًا واحدًا بعينه (زر حفظ صف واحد)، والشاشة تبقى مفتوحة.

        copy_only=True (زر الأصل): نسخة، بلا نقل وبلا إعادة تسمية لملف المستخدم.
        """
        if not (path and os.path.isfile(path)):
            self.announce(t('لا يوجد ملف لهذا الزر في هذه النتيجة.'), focus=True)
            return
        self._save_items([(path, kind_label or t('ناتج'))], 'one',
        dlg_parent=dlg_parent, keep_ui=True,
        move_ok=not copy_only)

    def save_rows(self, rows, dlg_parent=None):
        """«حفظ الكل»: كل صفوف النتيجة مرة واحدة. الأصل لا يُحفظ ولا يُنسخ."""
        items = []
        for r in (rows or []):
            p = r.get('path') or ''
            if str(r.get('key') or '') == 'original':
                continue
            if p and os.path.isfile(p):
                items.append((p, r.get('kind_label') or kind_label(r.get('key'))))
        if not items:
            self.announce(t('لا يوجد نتيجة جاهزة للحفظ.'), focus=True)
            return
        self._save_items(items, 'all', dlg_parent=dlg_parent, keep_ui=True)

    def _clean_work_dirs(self, items):
        """يحذف مجلد العمل المؤقت بعد الحفظ مباشرة — لا ملفات معلّقة على القرص."""
        try:
            base = os.path.realpath(paths.work_sub('work') or '')
        except Exception:
            return
        dirs = set()
        for path, _kind in items:
            try:
                d = os.path.realpath(os.path.dirname(path))
            except Exception:
                continue
            if d.startswith(base + os.sep):
                dirs.add(d)
        if getattr(self, 'result_win', None) is not None:
        # شاشة النتيجة لسه مفتوحة وأزرار الاستماع بتقرأ من ملفات مجلد العمل
            try:
                self._pending_clean = set(getattr(self, '_pending_clean', set())) | dirs
            except Exception as e:
                logs.catch(e, 'ui.clean_work.pending')
            logs.info('مجلد العمل: تأجيل الحذف — شاشة النتيجة مفتوحة')
            return
        for d in dirs:
            try:
                shutil.rmtree(d, ignore_errors=True)
                logs.info('حذف مؤقت: المسار=%s | السبب=انتهاء الحاجة بعد الحفظ' % d)
            except Exception as e:
                logs.catch(e, 'ui.clean_work')

    def _save_items(self, items, which, ask=False, dlg_parent=None, keep_ui=False,
    move_ok=True):
        """قلب الحفظ: كل مسار يُحفظ مرة واحدة، بالاسم الموحّد، وبلا نسخة ثانية.

        keep_ui=True: الشاشة التي طلبت الحفظ تبقى كما هي (شاشة النتيجة).
        """
        fmt = settings.get('fmt') or 'WAV'
        quality = settings.get('quality') or 'mid'
        ext = '.' + fmt.lower()
        # المجلد يُقرأ وقت الحفظ من الإعدادات، لا من قيمة مخزّنة عند الإقلاع
        out_dir = self._save_dir_now(ask=True)
        if not out_dir:
            win.beep_no_dir()
            return
            # ممنوع الملف نفسه مرتين: المسار الحقيقي هو المفتاح
        seen = set()
        uniq = []
        for path, kind in items:
            try:
                real = os.path.realpath(path)
            except Exception:
                real = path
            if real in seen:
                logs.info('حفظ: تجاهل تكرار | الملف=%s' % os.path.basename(path))
                continue
            seen.add(real)
            uniq.append((path, kind))
        saved = []
        for path, kind in uniq:
            base = _strip_kind_tail(names.base_of(path))
            tail = ' - ' + kind
            if base.endswith(tail):
                base = base[:-len(tail)].rstrip()
            src_ext = os.path.splitext(path)[1].lower()
            doc = src_ext not in AUDIO_EXTS
            fname = names.legacy_name(base, kind, src_ext if doc else ext)
            dest = os.path.join(out_dir, fname)
            try:
                same_file = os.path.realpath(path) == os.path.realpath(dest)
            except Exception:
                same_file = False
            if same_file:
            # الملف نفسه بالاسم المطلوب: لا نسخ ولا كتابة فوق نفسه
                logs.info('حفظ: الملف بالاسم الصحيح أصلًا | الملف=%s' % fname)
                self.announce(t('الملف موجود بالفعل في مجلد الحفظ.'), focus=True)
                saved.append(dest)
                continue
            try:
                same_folder = os.path.dirname(os.path.realpath(path)) == os.path.realpath(out_dir)
            except Exception:
                same_folder = False
            if same_folder and move_ok:
            # الناتج أصلًا في مجلد الحفظ: نعيد تسميته بدل كتابة نسخة تانية
                if os.path.realpath(path) == os.path.realpath(dest):
                    logs.info('حفظ: الملف بالاسم الصحيح أصلًا | الملف=%s' % fname)
                    saved.append(dest)
                    continue
                if os.path.exists(dest):
                    d = wx.MessageDialog(self, t('الملف موجود بالفعل: ') + fname + '\n'
                    + t('أستبدله؟'), t('الملف موجود'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                    ans = d.ShowModal()
                    d.Destroy()
                    if ans != wx.ID_YES:
                        self.announce(t('لم يُحفظ: الملف موجود بالفعل.'), focus=True)
                        continue
                logs.info('كتابة ملف: المسار=%s | المستدعي=_save_items | السبب=إعادة تسمية في مجلد الحفظ'
                % dest)
                try:
                    os.replace(path, dest)
                except Exception as e:
                    logs.catch(e, 'ui.save.rename')
                    self.announce(t('تعذّر حفظ الملف: ') + errtext.arabic(e), focus=True)
                    continue
                try:
                    logs.info('حفظ نهائي: المجلد=%s | الملف=%s'
                    % (out_dir, os.path.basename(dest)))
                    logs.info('حفظ: الزر=%s | الملف=%s | الحجم=%d | إعادة تسمية=True'
                    % (which, os.path.basename(dest), os.path.getsize(dest)))
                except Exception as e:
                    logs.catch(e, 'ui.save.log')
                    # مسارات النتائج تتبع الاسم الجديد حتى لا تبقى تشير إلى ملف قديم
                try:
                    self.res_files = [dest if os.path.realpath(f) == os.path.realpath(path) else f
                    for f in (self.res_files or [])]
                except Exception as e:
                    logs.catch(e, 'ui.save.res_files')
                saved.append(dest)
                continue
            if ask:
                dlg = wx.FileDialog(dlg_parent or self, t('حفظ باسم'), defaultDir=out_dir,
                defaultFile=fname, wildcard='*' + ext + '|*' + ext,
                style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
                if dlg.ShowModal() != wx.ID_OK:
                    dlg.Destroy()
                    self.announce(t('اتلغى الحفظ.'))
                    return
                dest = dlg.GetPath()
                dlg.Destroy()
            elif os.path.exists(dest):
                d = wx.MessageDialog(self, t('الملف موجود بالفعل: ') + fname + '\n'
                + t('أستبدله؟'), t('الملف موجود'),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                ans = d.ShowModal()
                d.Destroy()
                if ans != wx.ID_YES:
                    self.announce(t('لم يُحفظ: الملف موجود بالفعل.'), focus=True)
                    continue
            logs.info('كتابة ملف: المسار=%s | المستدعي=_save_items | السبب=حفظ الزر=%s'
            % (dest, which))
            if doc:
            # ملف نصي أو مستند: نسخة كما هي، بلا ترميز صوت
                try:
                    shutil.copyfile(path, dest)
                except Exception as e:
                    logs.catch(e, 'ui.save.copy')
                    self.announce(t('تعذّر حفظ الملف: ') + errtext.arabic(e), focus=True)
                    continue
            else:
                extra_filters, peak_note = self._save_gain(path)
                if peak_note:
                    self.announce(peak_note)
                rc, so, se = ff.run(['-hide_banner', '-nostdin', '-y', '-i', path]
                + extra_filters
                + self._save_args(fmt, quality) + [dest])
                if rc != 0:
                    self.announce(t('فشل الحفظ: ') + (se or '')[-200:], focus=True)
                    return
            try:
                logs.info('حفظ نهائي: المجلد=%s | الملف=%s'
                % (out_dir, os.path.basename(dest)))
                logs.info('حفظ: الزر=%s | الملف=%s | الحجم=%d'
                % (which, os.path.basename(dest), os.path.getsize(dest)))
            except Exception as e:
                logs.catch(e, 'ui.save.log')
            saved.append(dest)
        try:
            logs.info('حفظ: انتهى | الزر=%s | عدد=%d' % (which, len(saved)))
        except Exception as e:
            logs.catch(e, 'ui.save.count')
        if saved:
            _cw = getattr(self, '_clean_work_dirs', None)
            if _cw is not None:
                _cw(uniq)
                # كل مسار محفوظ يُسجَّل: زر واحد يحفظ صفه، والنتيجة كلها تُعدّ محفوظة
                # فقط عندما تُحفظ كل صفوفها
            try:
                got = set(getattr(self, 'saved_paths', set()) or set())
                for src_path, _kind in uniq:
                    try:
                        got.add(os.path.realpath(src_path))
                    except Exception:
                        got.add(src_path)
                self.saved_paths = got
            except Exception as e:
                logs.catch(e, 'ui.save.saved_paths')
            self.res_saved = bool(self._all_saved())
            body = (t('تم الحفظ في مجلد ') + out_dir + '\n'
            + '\n'.join(os.path.basename(x) for x in saved))
            self.announce(body, focus=True)
            d = wx.MessageDialog(dlg_parent or self, body, t('تم الحفظ'), wx.OK | wx.ICON_INFORMATION)
            self.set_name(d, t('تم الحفظ'))
            d.ShowModal()
            d.Destroy()
            if keep_ui:
            # الشاشة التي طلبت الحفظ تبقى مفتوحة: لا إغلاق تلقائي ولا تبديل تبويب
                logs.info('حفظ: الشاشة باقية مفتوحة | الزر=%s | عدد=%d' % (which, len(saved)))
                return
            self.gauge.SetValue(0)
            self._show_actions(running=False, results=False)
            self.notebook.SetSelection(TAB_MAIN)
            self._focus_main()

    def _all_saved(self):
        """هل حُفظت كل صفوف النتيجة؟ الأصل لا يُحسب ولا يُحفظ."""
        try:
            stems = [x for x in self._stems() if x['key']]
        except Exception as e:
            logs.catch(e, 'ui.all_saved.stems')
            stems = []
        if not stems:
            return bool(getattr(self, 'res_saved', False))
        got = set(getattr(self, 'saved_paths', set()) or set())
        for one in stems:
            try:
                if os.path.realpath(one['path']) not in got:
                    return False
            except Exception:
                return False
        return True

    def _duration_arrived(self, path, secs):
        """الطول وصل من الخلفية: نحدّث سطر المعلومات لو نفس الملف ما زال مختارًا."""
        try:
            cur = SELECTED.get('path') if isinstance(SELECTED, dict) else ''
            if not cur or os.path.abspath(str(cur)) != os.path.abspath(str(path or '')):
                return False
            if not secs:
                return False
            logs.info('الطول وصل من الخلفية: %.1f ثانية | الملف=%s'
            % (float(secs), os.path.basename(str(path))))
            self._refresh_sel(quiet=True)
            return True
        except Exception as e:
            logs.catch(e, 'ui.duration_arrived')
            return False

    def _no_range_tool(self):
        """أدوات بلا نطاق: تحويل الصيغ، والنص إلى كلام، والكتاب إلى صوت، والتلاوة."""
        try:
            tool = self.current_tool() or {}
            if tool.get('key') == 'convert':
                return True
                # ٢.٣.٢٠٠: التلاوة بلا نطاق: الملف ← السورة والآيات ← بدء
            if tool.get('kind') == 'recite':
                return True
            return tool.get('kind') in ('tts', 'audiobook')
        except Exception as e:
            logs.catch(e, 'ui.no_range_tool')
            return False

    def open_source_preview(self, path=None):
        """تفتح شاشة المعاينة على المقطع المختار، وفيها عنصرا البداية والنهاية."""
        src = path or (SELECTED.get('path') if isinstance(SELECTED, dict) else '') or ''
        if not src or not os.path.isfile(src):
            return None
            # الطول من الذاكرة المؤقتة بس: ممنوع أي قراءة على خيط الواجهة هنا.
            # لو مش معروف، الشاشة تفتح فورًا والقراءة تحصل في الخلفية وتكمّل القوائم.
        total = 0.0
        try:
            total = float(ff.cached_duration(src) or 0.0)
        except Exception as e:
            logs.catch(e, 'ui.preview.duration')
        logs.info('شاشة تحديد الجزء: seconds=%r | من_الذاكرة=%r | المصدر=%s'
        % (total, total, os.path.basename(src or '')))
        try:
            dlg = dialogs.RangeDialog(self, src, seconds=total)
        except Exception as e:
            logs.catch(e, 'ui.open_source_preview')
            return None
        if total <= 0:
        # الشاشة فتحت خلاص: الطول يتقرأ في الخلفية ويوصل للشاشة المفتوحة
            try:
                ff.probe_async(src, lambda secs, d=dlg: d.set_duration(secs))
            except Exception as e:
                logs.catch(e, 'ui.preview.probe_async')
        try:
            dlg.ShowModal()
        finally:
            try:
                self.range_choice = dlg.current_range()
            except Exception as e:
                logs.catch(e, 'ui.preview.range')
                self.range_choice = (None, None)
            try:
                a, b = self.range_choice
                if a is not None and b is not None:
                    logs.info('النطاق المختار: من %.1f إلى %.1f ثانية' % (a, b))
                else:
                    logs.info('النطاق المختار: المقطع كامل')
            except Exception:
                pass
            try:
                go = bool(getattr(dlg, 'start_now', False))
            except Exception:
                go = False
            try:
                dlg.Hide()
            except Exception:
                pass
            try:
                dlg.Destroy()
            except Exception as e:
                logs.catch(e, 'ui.preview.destroy')
            dlg = None
            logs.info('إغلاق: شاشة تحديد الجزء | دُمِّرت=True | المراجع المتبقية=0')
        if go:
            try:
                self.on_start()
            except Exception as e:
                logs.catch(e, 'ui.preview.start')
        else:
        # إغلاق شاشة النطاق من غير بدء = إلغاء صريح: الملف يُرمى والبدء يختفي
            self._clear_loaded('إلغاء اختيار الملف')
            try:
                self._refresh_sel()
                self.pg_main.Layout()
            except Exception as e:
                logs.catch(e, 'ui.preview.cancel_refresh')
        return self.range_choice

    def on_preview(self, evt=None):
        """زرار «معاينة» بيفتح نافذة المعاينة بدل مشغل ويندوز."""
        try:
            files = [f for f in (self.res_files or []) if os.path.isfile(f)]
            if not files:
                if self.res_files:
                # المسارات موجودة في القائمة لكن الملفات اختفت من القرص
                    self.announce(t('ملفات النتيجة لم تعد موجودة على القرص. أعد تنفيذ العملية.'),
                    focus=True)
                else:
                    self.announce(t('لا يوجد نتيجة تتسمع.'), focus=True)
                return
            i = int(getattr(self, 'res_index', 0) or 0)
            if i >= len(files):
                i = 0
            try:
                dialogs.PreviewDialog(self, files[i]).ShowModal()
            except Exception as e:
                logs.catch(e, 'ui.preview_dialog')
                ok, why = win.play(files[i])
                if not ok:
                    self.announce(t('ليس قادر أشغل المقطع: ') + why, focus=True)
        finally:
        # إغلاق المعاينة ما يغيّرش أزرار الرئيسية: بنسجّل الحال بالاسم للتأكيد
            try:
                _names = self._visible_button_names()
                logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
                % ('إغلاق المعاينة', '، '.join(_names) if _names else ''))
            except Exception as e:
                logs.catch(e, 'ui.preview.log')

    def on_stop(self, evt=None):
        running = ((self.job is not None and self.job.running) or
        (self.pv is not None and self.pv.running) or
        (self.dl is not None and self.dl.is_alive()))
        if not running:
            if self.gb_link.IsShown():
                self.cancel_link()
                return
            self.announce(t('لا يوجد عملية قائمة.'), focus=True)
            return
        d = wx.MessageDialog(self, t('هل تريد إيقاف العملية؟'), t('تأكيد الإيقاف'),
        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        ans = d.ShowModal()
        d.Destroy()
        if ans != wx.ID_YES:
            return
        if self.dl is not None and self.dl.is_alive():
        # إلغاء تنزيل النموذج: نطلب الإيقاف، ونهدم الشاشة والأزرار فورًا
        # (قبل كده كان بيرجع والشاشة وأزرارها لسه مفتوحة لحد ما المؤقت يلاحظ)
            try:
                self.dl.stop()
            except Exception as e:
                logs.catch(e, 'ui.cancel.dl_stop')
            try:
                self._clear_loaded('إلغاء تنزيل النموذج')
            except Exception as e:
                logs.catch(e, 'ui.cancel.dl_clear')
            self._clear_result_ui('إلغاء تنزيل النموذج')
            self.gauge.SetValue(0)
            self.announce(t('أُلغيت عملية التنزيل.'), focus=True)
            return
        if self.pv is not None and self.pv.running:
            self.pv.stop()
            self.pv = None
            self.pv_pending = None
        if self.job is not None and self.job.running:
            self.job.stop()
        self._clear_loaded('إلغاء')
        try:
            self.timer.Stop()
            self.beep_timer.Stop()
        except Exception as e:
            logs.catch(e, 'ui.cancel.timers')
        try:
            self._reset_layers('إلغاء')
        except Exception as e:
            logs.catch(e, 'ui.cancel.reset_first')
        try:
            self._teardown_after_cancel('إلغاء')
            self._refresh_sel()
            self.gauge.SetValue(0)
        except Exception as e:
            logs.catch(e, 'ui.cancel.teardown')
        self.announce(t('أُلغيت العملية.'), focus=True)
        win.beep(2)

        # أدوار النواتج لكل أداة، بالترتيب — تُستخدم بدل التخمين من أسماء الملفات
    TOOL_STEM_KEYS = dict(TOOL_STEM_KEYS)

    SAVE_LABELS = {
    'fast': ('حفظ الصوت', 'حفظ الموسيقى', 'حفظ الكل'),
    'dereverb': ('حفظ الصوت', 'حفظ الصدى', 'حفظ الكل'),
    'breath': ('حفظ الصوت', 'حفظ الأنفاس', 'حفظ الكل'),
    'dereverb2': ('حفظ الصوت', 'حفظ التردد', 'حفظ الكل'),
    'denoise': ('حفظ الصوت', 'حفظ الضجيج', 'حفظ الكل'),
    'silence': ('حفظ الصوت', '', ''),
    'transcribe': ('حفظ كملف نص', '', ''),
    'stems6': ('حفظ الصوت', 'حفظ الموسيقى', ''),
    }

    def _apply_save_labels(self):
        """كل أداة وأسماء أزرار الحفظ بتاعتها، مثل ما هو مكتوب في الدليل."""
        try:
            tool = self.current_tool()
            one, two, allb = self.SAVE_LABELS.get(tool['key'],
            ('حفظ الصوت', 'حفظ الناتج الثاني', 'حفظ الكل'))
            self.btnSaveVocals.SetLabel(self.k(one, ['save1']))
            self.set_name(self.btnSaveVocals, self.k(one, ['save1']))
            if tool['key'] in TEXT_RESULT_TOOLS:
            # نتيجتها نص: الزرار اسمه حفظ كملف نص في كل الأدوات، مفيش حفظ باسم
                self.btnSaveAs.SetLabel(self.k('حفظ كملف نص', ['saveas']))
                self.set_name(self.btnSaveAs, self.k('حفظ كملف نص', ['saveas']))
            if two:
                self.btnSaveMusic.SetLabel(self.k(two, ['save2']))
                self.set_name(self.btnSaveMusic, self.k(two, ['save2']))
            if allb:
                self.btnSaveAll.SetLabel(self.k(allb, ['save3']))
                self.set_name(self.btnSaveAll, self.k(allb, ['save3']))
        except Exception as e:
            logs.catch(e, 'ui.save_labels')

    def _show_actions(self, running=False, results=False, failed=False):
        try:
            for w in self._action_buttons:
                w.Hide()
            if running:
                self.btnStop.Show()
            elif failed:
                self.btnReport.Show()
                self.btnCopyReport.Show()
            elif results:
            # الحفظ داخل شاشة النتيجة/المعاينة فقط: لا يوجد أي زر حفظ في الشاشة الرئيسية
                self.btnPreview.Show()
            self.pg_main.Layout()
        except Exception as e:
            logs.catch(e, 'ui.show_actions')


    def _sync(self):
        # التنزيل الخلفي مش سبب لتعطيل اختيار الملف: الزر المعطّل من غير سبب
        # بيسمعه المستخدم «غير متاح» وما يعرفش يعمل إيه. اللي بيعطّل الأزرار
        # هو العملية اللي هو طالبها، والتنزيل له زر إيقاف واضح.
        running = ((self.job is not None and self.job.running) or
        (self.pv is not None and self.pv.running))
        for w in [self.cSep, self.cMode, self.btnSep, self.cCvV, self.cCvA,
        self.btnGo]:
            try:
                w.Enable(not running)
            except Exception:
                pass

    def _apply_tray(self):
        want = settings.flag('runInBackground')
        try:
            if want and self.tray is None:
                self.tray = AlfTray(self)
            elif not want and self.tray is not None:
                self.tray.RemoveIcon()
                self.tray.Destroy()
                self.tray = None
        except Exception as e:
            logs.catch(e, 'ui.tray')

    def on_show_request(self, evt=None):
        """طلب إظهار من نسخة تانية: نرفع النافذة ونرجّع التركيز زي ما هو.

        المستخدم ضغط اختصار سطح المكتب والبرنامج شغال: لازم يدخل على نفس
        النافذة ونفس الشاشة اللي هو واقف عليها، مش صفارة.
        """
        try:
            if not logs.take_show_request():
                return
            logs.info('طلب إظهار: النسخة الشغالة بترفع نافذتها')
            self.show_from_tray()
        except Exception as e:
            logs.catch(e, 'ui.show_request')

    def ask_close(self):
        """سؤال إغلاق البرنامج بزرّي «نعم» و«لا». يرجع True لو وافق."""
        try:
            return bool(self._ask(t('هل تريد إغلاق البرنامج؟'), t('إغلاق البرنامج'),
            t('نعم'), t('لا')))
        except Exception as e:
            logs.catch(e, 'ui.ask_close')
            return False

    def show_from_tray(self, evt=None):
        try:
            self.Show()
            self.Raise()
            self.Iconize(False)
        except Exception as e:
            logs.catch(e, 'ui.show_from_tray')
        self._bring_front('من شريط المهام')

    def Destroy(self):
        """النافذة الرئيسية ما تتدمّرش إلا بطلب خروج صريح.

        أي مسار تاني (لوحة نتيجة، شاشة خطأ، مؤقت) لو حاول يدمّرها، الطلب
        يُرفض ويُكتب في السجل — عشان البرنامج ما يقفلش من غير ما المستخدم يقصد.
        """
        if not getattr(self, '_quitting', False):
            try:
                logs.error('محاولة تدمير النافذة الرئيسية من غير طلب خروج — رُفضت')
            except Exception:
                pass
            return False
        return wx.Frame.Destroy(self)

    def quit_app(self, evt=None):
        """طلب خروج: التأكيد والتنظيف في on_close، وبعد الموافقة بس.

        ما بنلمسش `_quitting` هنا: لو المستخدم لغى التأكيد، مفيش أي حاجة
        تتنفذ، والبرنامج يكمل شغله عادي.
        """
        self._close_reason = 'user'
        self._quit_requested = True
        self.Close()

    def ensure_tool_model(self):
        """نموذج الأداة المختارة يُفحص **قبل** أي اختيار ملف — كما في القديم.

        القديم (gui.ps1، السطور 14131–14195 و14505–14516): عند الضغط على أداة
        تنظيف، أول ما يُنفَّذ `ensureModelFiles`: لو النموذج ناقص يسأل
        «نموذج <الاسم> مش موجود على الجهاز، وحجمه <n> ميجا. أنزّله دلوقتي؟»
        بزريّ موافق/إلغاء، وينزّله بشريط تقدّم، **وبعدين** يفتح اختيار الملف.
        والرفض: «ما نزّلتش النموذج، فما بدأتش.» والنموذج موجود ⇒ اختيار الملف فورًا.
        """
        try:
            tool = self.current_tool()
            key = tool.get('key')
            if key == 'transcribe':
            # التفريغ له نافذة نماذج خاصة به (ensure_stt_model)
                return True
            if tool.get('kind') in ('tts', 'audiobook'):
            # ١.٢.٢٦: تنزيل محرك الأصوات من داخل شاشة الأصوات نفسها
                return True
            voice = None
            if tool.get('kind') in ('tts', 'audiobook'):
            # ١.٢.٢٤: المحرك الجديد ملفه مشترك ومرجعه لكل صوت. لا تنزيل
            # تلقائي: سؤال واحد بالحجم، وبعد الموافقة ينزل.
                voice = ttsengine.pick_voice(settings.get('voice'))
                if not voice:
                    self.announce(t('لا يوجد صوت في المحرك.'), focus=True)
                    logs.info('بدء مرفوض: لا يوجد صوت في المحرك | الأداة=%s' % key)
                    return False
            miss = ttsengine.plan_all() if tool.get('kind') in ('tts', 'audiobook') \
            else models.plan_missing(key)
            # التلاوة: نموذج الغنة والقلقلة بيتجمّع مع نموذج التفريغ في سؤال واحد
            extra = []
            if key == 'recite':
                try:
                    extra = self.tajweed_items_if_wanted()
                except Exception as e:
                    logs.catch(e, 'ui.ensure_tool_model.tajweed')
                    extra = []
            if not miss and not extra:
                return True
            if key == 'recite':
            # التلاوة: سؤال واحد بالنموذجين معًا
                q = self.download_question(tool, miss, extra)
            else:
                mb0 = models.plan_bytes(miss) / (1024.0 * 1024.0)
                # قرار المستخدم: الحجم وحده، بلا أسماء ملفات ولا تفاصيل
                q = (t('ملفات %s غير موجودة على هذا الجهاز، وحجمها %.0f ميجابايت. '
                'هل تريد تنزيلها الآن؟')
                % (t(tool['label']), mb0))
            if not self._ask(q, t('تنزيل'), t('تنزيل'), t('إلغاء')):
                self.announce(t('لم يُنزَّل النموذج، فلم يبدأ شيء.'),
                focus=True)
                logs.info('رفض تنزيل نموذج الأداة قبل اختيار الملف: %s' % key)
                return False
            both = list(miss) + list(extra)
            mb = models.plan_bytes(both) / (1024.0 * 1024.0)
            logs.info('تنزيل نموذج الأداة قبل اختيار الملف: %s | %.0f ميجا | %d ملف'
            % (key, mb, len(both)))
            self.pending_pick = True
            self.start_download(tool, '', '', both, voice)
            return False
        except Exception as e:
            logs.catch(e, 'ui.ensure_tool_model')
            return True

    def ensure_stt_model(self):
        """سؤال نموذج التفريغ بيظهر هنا بس: العملية «تفريغ الصوت إلى نص» مختارة والنموذج ليس منزّل."""
        try:
            tool = self.current_tool()
            if tool.get('key') != 'transcribe':
                return True
            if models.stt_ready():
                return True
            if not self._ask(t('نموذج التفريغ غير منزَّل. هل تريد تنزيله الآن؟'),
            'نموذج التفريغ', 'موافق', 'إغلاق', ok_cancel=True):
                return True
            logs.info('تنزيل نموذج التفريغ من اختيار الملف')
            dlg = dialogs.SttModelsDialog(self, auto=True)
            dlg.ShowModal()
            _safe_destroy(dlg, 'ui.stt_dialog.destroy')
            self._focus_main()
            if models.stt_ready():
            # اكتمل التنزيل: نكمّل على شاشة اختيار الملف من غير ضغطة زيادة
                logs.info('نموذج التفريغ جاهز بعد التنزيل: نكمل لاختيار الملف')
                self.announce(t('اكتمل التنزيل.'), focus=True)
                return True
            logs.info('نموذج التفريغ لم يكتمل: ما فيش اختيار ملف')
            return False
        except Exception as e:
            logs.catch(e, 'ui.ensure_stt_model')
            return True

    def _check_libs_once(self):
        """فحص الحزم الحرجة مرة واحدة بعد كل إصدار: لو ناقصة، يقول له بالنص."""
        try:
            marker = os.path.join(paths.data_dir(), 'libs-ok-%s.txt' % version.APP_VERSION)
            if os.path.isfile(marker):
                return
        except Exception as e:
            logs.catch(e, 'ui.libs.marker')
            return

        def work():
            try:
                from . import selfcheck
                ok, why = selfcheck.imports_ok()
            except Exception as e:
                logs.catch(e, 'ui.libs.thread')
                ok, why = True, ''
            if ok:
                try:
                    with open(marker, 'w', encoding='utf-8') as f:
                        f.write('ok')
                except Exception as e:
                    logs.catch(e, 'ui.libs.write')
                return
            logs.error('فحص مكتبات التشغيل عند البدء فشل: ' + str(why))
            try:
                wx.CallAfter(self.fail,
                t('فيه ملفات ناقصة في مكتبات البرنامج، والفصل ليس سيعمل من غيرها: ')
                + str(why), 'libs')
            except Exception as e:
                logs.catch(e, 'ui.libs.callafter')

        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            logs.catch(e, 'ui.libs.start')

    def _log_identity(self):
        """سطر واحد في السجل يثبت أي كود بالظبط قائم، وأي مسار تثبيت."""
        try:
            import alf
            ui_file = '<alf.ui>'
            mt = '' # الكود مشفّر في الذاكرة، مفيش ملف بتاريخ تعديل
            loc = win.install_location()
            logs.info('هوية التشغيل: النسخة=%s | بصمة ui=%s | المجلد=%s | alf=%s | ui=%s (%s) '
            '| بايثون=%s | ملف التشغيل=%s'
            % (version.APP_VERSION, _ui_sha(), paths.app_root(),
            paths.app_root(), ui_file, mt,
            sys.executable, sys.argv[0]))
            logs.info('مسار السجل: %s | مجلد البيانات: %s | مجلد التثبيت المسجل: %s'
            % (logs.log_path(), paths.data_dir(), loc or '(غير مسجل)'))
            # لو البرنامج شغال من مجلد غير اللي المثبت بيكتب فيه، التحديث بيروح
            # لمكان والبرنامج بيقرا من مكان تاني، وده بيخلي التحديثات ما توصلش.
            try:
                if loc and os.path.normcase(os.path.abspath(loc)) != \
                os.path.normcase(os.path.abspath(paths.app_root())):
                    self._two_installs = True
                    logs.info('تحذير: توجد نسختان. البرنامج يعمل من %s، والمثبت يكتب في %s'
                    % (paths.app_root(), loc))
            except Exception as e:
                logs.catch(e, 'ui.identity.two')
        except Exception as e:
            logs.catch(e, 'ui.identity')

    def _startup_checks(self):
        # ١٫٢٫١: تسجيل الجهاز يتجدول الأول، قبل أي خطوة تانية. أي عطل في خطوة
        # بعد كده كان بيمنع التسجيل بالكامل وبصمت (الشاشة بتفتح عادي، والبوت
        # ما بيعرفش الجهاز). دلوقتي مفيش حاجة تمنعه.
        try:
            wx.CallLater(4000, self.register_bg)
        except Exception as e:
            logs.catch(e, 'ui.startup.register')
        try:
            self._log_identity()
        except Exception as e:
            logs.catch(e, 'ui.startup.identity')
        try:
        # مؤقتات جلسة سابقة تُكنس عند الفتح: لا يبقى ملف عمل على القرص
            self._sweep_work_dirs()
        except Exception as e:
            logs.catch(e, 'ui.sweep.startup')
        try:
            self._check_pending_update()
        except Exception as e:
            logs.catch(e, 'ui.startup.pending_update')
        try:
            wx.CallLater(2500, self._check_libs_once)
        except Exception as e:
            logs.catch(e, 'ui.libs.schedule')
        try:
            wx.CallLater(900, self._startup_notices)
        except Exception as e:
            logs.catch(e, 'ui.startup_notices')
            # صندوق ردود المطور: قراءة عند البدء، وبعدها كل نص ساعة
        try:
            wx.CallLater(4000, lambda: self.poll_inbox(True))
            self.inbox_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self.poll_inbox(True), self.inbox_timer)
            self.inbox_timer.Start(30 * 60 * 1000)
        except Exception as e:
            logs.catch(e, 'ui.startup.inbox')
            # تشخيص مؤقت: أبعاد تبويب الإعدادات بعد التخطيط الحقيقي، لا وقت البناء فقط
        try:
            wx.CallLater(300, self._fit_settings)
            wx.CallLater(1600, self._fit_settings)
        except Exception as e:
            logs.catch(e, 'ui.startup.fit')
        try:
            wx.CallLater(2500, lambda: self._diag_settings('بعد الظهور'))
            wx.CallLater(2600, self._diag_tab_order)
        except Exception as e:
            logs.catch(e, 'ui.startup.diag')
            # قياس أحجام النماذج في الخلفية، بعيدًا عن خيط الواجهة
        try:
            wx.CallLater(8000, self.model_sizes_bg)
        except Exception as e:
            logs.catch(e, 'ui.startup.sizes')
        try:
            if settings.flag('updAutoCheck'):
                wx.CallLater(1500, lambda: self.check_update(True))
        except Exception as e:
            logs.catch(e, 'ui.startup_update')

    def _read_update_steps(self):
        """بينقل سجل خطوات التحديث (الذي كتبه سكربت التثبيت) إلى سجل البرنامج."""
        try:
            import os as _os
            p = _os.path.join(paths.data_dir(), 'update-steps.txt')
            if not _os.path.isfile(p):
                return
            with open(p, encoding='utf-8-sig', errors='replace') as f:
                for line in f.read().splitlines():
                    if line.strip():
                        logs.info('خطوة تحديث: ' + line.strip())
            try:
                _os.remove(p)
            except OSError:
                pass
        except Exception as e:
            logs.catch(e, 'ui.update_steps')

    def _check_pending_update(self):
        """لو فيه علامة تحديث من مرة فاتت والنسخة ما اتغيرتش، نقول للمستخدم بالعربي."""
        self._read_update_steps()
        try:
            want = codeupdate.take_marker()
            if not want:
                return
            if updates.is_newer(want):
                logs.info('لم يعمل التحديث: كان المفروض %s والمثبت %s'
                % (want, version.APP_VERSION))
                wx.CallLater(1200, lambda: self.announce(
                t('التحديث الذي نُزِّل لم يُثبَّت.'), focus=True))
            else:
                logs.info('التحديث اشتغل: النسخة الحالية %s' % version.APP_VERSION)
                logs.info('الكود الجديد اتحمّل من الكتلة المشفّرة | النسخة=%s'
                % version.APP_VERSION)
        except Exception as e:
            logs.catch(e, 'ui.pending_update')

    def _weak_cpu_note(self):
        """تنبيه مرة واحدة لو المعالج ضعيف، لكي المستخدم يعرف إن السرعة ليس من البرنامج."""
        try:
            import os as _os
            if settings.flag('weakCpuTold'):
                return
            n = _os.cpu_count() or 4
            if n >= 4:
                settings.set('weakCpuTold', '1')
                return
            settings.set('weakCpuTold', '1')
            self.announce(t('ملاحظة: المعالج عندك بعدد %d أنوية، وهو ضعيف نسبيًا. التحويل والتشكيل سيستغرقان وقتًا أطول من المعتاد، والبرنامج يعمل بشكل سليم.') % n, focus=True)
        except Exception as e:
            logs.catch(e, 'ui.weak_cpu')

    def _startup_notices(self):
        """شاشة إشعارات عند بدء التشغيل: بتظهر بس لو فيه إشعارات فعلية."""
        wx.CallAfter(self._weak_cpu_note)
        # النسخة القديمة: نافذة عند فتح البرنامج زي القديم بالظبط
        wx.CallAfter(self._old_copy_offer)
        wx.CallAfter(self._two_installs_note)

        def work():
            rows = self.notices_unread()
            if not rows:
                return
                # ممنوع أي نافذة إشعارات تفتح لوحدها: إعلان صوتي واحد في التشغيل
            logs.info('إشعارات: %d إشعارًا غير مقروء، وإعلان صوتي واحد بلا نافذة'
            % len(rows))
            wx.CallAfter(self.announce,
            t('يوجد رد من المطور، وهو محفوظ في شاشة الإشعارات.'))
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            logs.catch(e, 'ui.startup_notices.thread')

    def on_close(self, evt):
    # إغلاق جاي وإحنا في نص الإغلاق: ما نكررش التنظيف ولا نسأل تاني
        if getattr(self, '_closing', False):
            return
            # ٢.٣.١٩٩: تحويل نص قائم في شاشة الأصوات يمنع الخروج حتى يوقف أو ينتهي
            # ٢.٣.٢٠١: تحويل صيغ قائم يمنع الخروج كذلك، وإلا المحرك يفضل شغال
        _conv = getattr(self, 'conv_dlg', None)
        try:
            _conv_busy = bool(_conv is not None and getattr(_conv, 'job', None) is not None
            and _conv.job.running)
        except Exception as e:
            logs.catch(e, 'ui.close.conv')
            _conv_busy = False
        if _conv_busy:
            self.announce(t('يوجد تحويل صيغ قائم.'),
            focus=True)
            logs.info('إغلاق البرنامج مرفوض: تحويل صيغ قائم')
            return
        _tts = getattr(self, 'tts_dlg', None)
        try:
            _tts_busy = bool(_tts is not None and getattr(_tts, 'job', None) is not None
            and _tts.job.running)
        except Exception as e:
            logs.catch(e, 'ui.close.tts')
            _tts_busy = False
        if _tts_busy:
            self.announce(t('يوجد تحويل نص قائم.'),
            focus=True)
            logs.info('إغلاق البرنامج مرفوض: تحويل نص قائم في شاشة الأصوات')
            return
        running = ((self.job is not None and self.job.running) or
        (self.dl is not None and self.dl.is_alive()) or
        (self.pv is not None and self.pv.running))
        # ١.٢.٢١: سبب الإغلاق: مستخدم أو تحديث أو خطأ. إغلاق التحديث لا يسأل.
        reason = str(getattr(self, '_close_reason', '') or '') or 'user'
        self._close_reason = reason
        logs.info('إغلاق البرنامج: السبب=%s | عملية قائمة=%s'
        % (reason, 'نعم' if running else 'لا'))
        quit_now = bool(getattr(self, '_quit_requested', False) or
        getattr(self, '_quitting', False) or reason == 'update')
        if not quit_now:
        # ١.٢.١٥: أي إغلاق بيسأل سؤالًا صريحًا بزرّي نعم ولا
            if not self.ask_close():
                logs.info('إغلاق البرنامج: أُلغي من المستخدم')
                return
            self._quit_requested = True
            quit_now = True
        if (self.res_files and not self.res_saved and not running
        and reason != 'update'):
            ans = _ask_save_now(self, 'تأكيد الخروج')
            logs.info('سؤال الحفظ عند الإغلاق: القرار=%s' % ans)
            if ans == 'cancel':
            # إلغاء معناها ما تقفلش: النتيجة لسه محتاجة تتحفظ، فما نمسحهاش
                logs.info('تنظيف: المسار=%s | أزرار ظاهرة=[%s]'
                % ('إلغاء الإغلاق (البرنامج ما زال مفتوحًا)',
                '، '.join(self._visible_button_names())))
                _abort_quit(self)
                return
            if ans == 'save':
                self.save_which('all')
                if not self.res_saved:
                    _abort_quit(self)
                    return
                    # حفظ وعدم الحفظ: النتيجة خلصت، فالشاشة وأزرارها تتشال قبل الخروج
            self._clear_result_ui('عدم الحفظ' if ans != 'save' else 'حفظ عند الإغلاق')
        if running and settings.flag('confirmClose') and reason != 'update':
            d = wx.MessageDialog(self, t('فيه عملية قائمة. تقفل البرنامج وتوقفها؟'),
            t('تأكيد الخروج'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            if d.ShowModal() != wx.ID_YES:
                d.Destroy()
                return
            d.Destroy()
        if running:
            for j in (self.job, self.pv):
                try:
                    if j is not None and j.running:
                        j.stop()
                except Exception as e:
                    logs.catch(e, 'ui.close.stop')
            try:
                if self.dl is not None:
                    self.dl.stop()
            except Exception as e:
                logs.catch(e, 'ui.close.dl')
            if settings.flag('keepAwake'):
                win.set_awake(False)
                # من هنا بس: إغلاق فعلي. علامة الإغلاق تمنع أي تكرار مهما اتضغط الاختصار
        self._closing = True
        self._quit_requested = False
        try:
            self._reset_layers('إغلاق البرنامج')
        except Exception as e:
            logs.catch(e, 'ui.close.reset')
            # إغلاق النافذة: النتيجة وأزرارها تتصفّر، حتى لو البرنامج فضل في الشريط
        try:
            self._clear_result_ui('إغلاق النافذة')
        except Exception as e:
            logs.catch(e, 'ui.close.clear_result')
        try:
            if self.tray is not None:
                self.tray.RemoveIcon()
                self.tray.Destroy()
        except Exception as e:
            logs.catch(e, 'ui.close.tray')
            # التنظيف وقتل العمليات الفرعية: مرة واحدة، وبعد التأكيد بس
        _cleanup_before_exit(self)
        # ده المسار الوحيد المسموح فيه تدمير النافذة الرئيسية
        self._quitting = True
        self.Destroy()
        # الخروج الفعلي: لو فيه أي نافذة أو الشريط ماسك البرنامج، ما يفضلش شغال
        _ensure_exit()

        # ---------------- نافذة نطاق الفصل ----------------
def _ui_sha(short=12):
    """بصمة ملف ui.py: تثبت إن اللي شغال هو الكود الجديد فعلًا مش نسخة قديمة.

    رقم النسخة لوحده ممكن يتحدث والملفات ما تتغيرش؛ البصمة تكشف الفرق.
    """
    try:
        import hashlib
        from . import data_dat
        blob = data_dat.raw_blob()
        return hashlib.sha256(blob).hexdigest()[:int(short)]
    except Exception as e:
        logs.catch(e, 'ui.ui_sha')
        return '?'


def _press_focused(win_obj):
    """الإنتر ينفّذ الزر الذي عليه التركيز في أي شاشة. بيرجع True لو نفّذ شيء."""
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
        logs.catch(e, 'ui.press_focused')
    return False


def _ask_save_now(parent, title):
    """سؤال الحفظ قبل الإغلاق: أزرار صريحة، والافتراضي «عدم الحفظ».

    القديم كان بيسأل نعم/لا والافتراضي «لا». أي افتراضي بيحفظ معناه إن ضغطة
    واحدة بالغلط (Enter) تحفظ من غير ما المستخدم يقصد.
    """
    dlg = None
    try:
        dlg = wx.Dialog(parent, title=t(title), size=(540, 200))
        _rtl(dlg)
        dlg.SetName(t(title))
        msg = wx.StaticText(dlg, pos=(14, 14), size=(500, 44),
        label=t('توجد نتيجة لم تُحفظ بعد. هل تريد حفظها؟'))
        msg.SetName(t('توجد نتيجة لم تُحفظ بعد. هل تريد حفظها؟'))
        ans = {'v': 'cancel'}
        b_save = wx.Button(dlg, label=t('حفظ'), pos=(14, 80), size=(160, 44))
        b_save.SetName(t('حفظ'))
        b_no = wx.Button(dlg, label=t('عدم الحفظ'), pos=(186, 80), size=(160, 44))
        b_no.SetName(t('عدم الحفظ'))
        b_cancel = wx.Button(dlg, label=t('إلغاء'), pos=(358, 80), size=(160, 44))
        b_cancel.SetName(t('إلغاء'))

        def pick(v):
            ans['v'] = v
            try:
                dlg.EndModal(wx.ID_OK)
            except Exception:
                try:
                    dlg.Destroy()
                except Exception:
                    pass
        b_save.Bind(wx.EVT_BUTTON, lambda e: pick('save'))
        b_no.Bind(wx.EVT_BUTTON, lambda e: pick('nosave'))
        b_cancel.Bind(wx.EVT_BUTTON, lambda e: pick('cancel'))
        dlg.Bind(wx.EVT_CLOSE, lambda e: pick('cancel'))
        dlg.Bind(wx.EVT_CHAR_HOOK,
        lambda e: (pick('cancel') if e.GetKeyCode() == getattr(wx, 'WXK_ESCAPE', 27)
        else e.Skip()))
        # الافتراضي عدم الحفظ: أسلم زرار لو المستخدم دوس Enter من غير ما يقصد
        b_no.SetFocus()
        dlg.Centre()
        dlg.ShowModal()
        return ans['v']
    except Exception as e:
        logs.catch(e, 'ui.ask_save_now')
        return 'cancel'
    finally:
        try:
            if dlg is not None:
                dlg.Destroy()
        except Exception:
            pass


def _klabel(owner, label, slots):
    """اسم الزر مع اختصاره، ويرجع للاسم وحده إذا لم تكن الشاشة الأم كاملة."""
    try:
        return owner.k(label, slots)
    except Exception:
        return t(label)


class ResultWindow(wx.Panel):
    """شاشة النتيجة: لوحة جوه النافذة الرئيسية نفسها، لا يوجد نافذة تانية ولا Alt+Tab.

    الصفوف: الصوت أولًا، ثم ناتج الأداة، ثم الأصل آخرًا. كل زر سماع يشغّل ملفه هو
    من خلال المشغّل المشترك (`player.Player`)، وكل زر حفظ يحفظ صفه وحده والشاشة
    تبقى مفتوحة. الأصل لا يُحفظ ولا يُنسخ.
    """

    def __init__(self, parent, title, rows, source_path='', tool_key=''):
        wx.Panel.__init__(self, parent, size=parent.GetClientSize())
        self.tool_key = tool_key or str(getattr(parent, 'run_tool_key', '') or '')
        self.SetName(title)
        _rtl(self)
        self.parent = parent
        self.rows = list(rows or [])
        self.source_path = source_path or ''
        self.cur = 0
        self.saved_any = False
        self.length = 0
        self._pos = 0
        from .player import Player
        self.player = Player(say=self._say, volume=80)

        what = '، '.join(str(r.get('label') or '') for r in self.rows if r.get('label'))
        line = t('تمت العملية بنجاح. النتيجة جاهزة') + (': ' + what if what else '') + '.'
        self.lbl = wx.StaticText(self, pos=(14, 12), size=(640, 28), label=line)
        self.set_name(self.lbl, line)
        self.lbl_time = wx.StaticText(self, pos=(14, 44), size=(640, 24), label='')
        self.set_name(self.lbl_time, t('الوقت'))

        # الأدوات اللي شاشتها الكلاسيكية: صوت، أصل، ناتج + أربعة أزرار حفظ
        self.classic = self.tool_key in CLASSIC_RESULT_TOOLS
        self.btns = []
        self.play_btns = []
        self.play_rows = []
        self.save_btns = []
        self.btn_orig = None
        self.btn_save_all = None
        self.btn_close = None
        self.vocals_path = ''
        for row in self.rows:
            if row.get('key') == 'vocals':
                self.vocals_path = row.get('path') or ''
                break

                # تحويل النص أو الكتاب إلى كلام: لا صف الأصل في شاشة النتيجة.
                # الأصل ملف نص أو كتاب، ولا يُشغَّل كصوت، وكان المشغّل يفشل في فتحه.
                # قرار أبو بدر: تبقى الصوت وحفظ الصوت وإغلاق فقط.
        self.show_orig = (bool(self.source_path) and os.path.isfile(self.source_path)
        and self.tool_key not in ('tts', 'audiobook'))

        # كل صفوف الشاشة: النواتج أولًا، ثم الأصل آخرًا
        self.all_rows = [dict(r) for r in self.rows]
        if self.show_orig:
            self.all_rows.append({'key': 'original', 'path': self.source_path,
            'label': t('الأصل'), 'kind_label': t('الأصل')})

        y = 78
        self.btn_save_music = None
        if self.classic:
        # الشكل الكلاسيكي (قرار أبو بدر): صفوف الصوت ثم الأصل ثم ناتج
        # الأداة، وأزرار الحفظ: الصوت، ناتج الأداة، الكل، إغلاق.
            y = self._build_classic(y)
        else:
        # زر سماع لكل صف صوتي، باسم الصف نفسه: كل زر يشغّل ملفه هو
            for row in self.rows:
                ext = os.path.splitext(str(row.get('path') or ''))[1].lower()
                if ext not in AUDIO_EXTS:
                    continue
                b = wx.Button(self, label=row['label'], pos=(14, y), size=(300, 40))
                self.set_name(b, row['label'])
                b.Bind(wx.EVT_BUTTON, lambda e, r=row: self._play_row_obj(r))
                self.play_btns.append(b)
                self.play_rows.append(row)
                self.btns.append(b)
                y += 48
            if self.show_orig:
                self.btn_orig = wx.Button(self, label=_klabel(self.parent, 'الأصل', ['listen3']),
                pos=(14, y), size=(300, 40))
                self.set_name(self.btn_orig, _klabel(self.parent, 'الأصل', ['listen3']))
                self.btn_orig.Bind(wx.EVT_BUTTON, lambda e: self.play_source())
                self.btns.append(self.btn_orig)
                y += 48

                # زر حفظ لكل صف بما فيهم الأصل، والشاشة تبقى مفتوحة.
                # حفظ الكل يبقى منفصلًا ويحفظ النواتج وحدها.
            for row in self.all_rows:
                label = t('حفظ ') + str(row.get('label') or '')
                b = wx.Button(self, label=label, pos=(14, y), size=(300, 40))
                self.set_name(b, label)
                b.Bind(wx.EVT_BUTTON, lambda e, r=row: self.save_row(r))
                self.save_btns.append(b)
                self.btns.append(b)
                y += 48
            if self.tool_key == 'stems6':
            # فصل التراكات: حفظ الموسيقى يحفظ كل الآلات اللي ما عدا الصوت
            # في ضغطة واحدة، كل آلة في ملفها المستقل.
                if len(self._music_rows()) > 0:
                    self.btn_save_music = wx.Button(self, label=_klabel(self.parent, 'حفظ الموسيقى', ['save2']),
                    pos=(14, y), size=(300, 40))
                    self.set_name(self.btn_save_music, _klabel(self.parent, 'حفظ الموسيقى', ['save2']))
                    self.btn_save_music.Bind(wx.EVT_BUTTON, lambda e: self.save_music())
                    self.btns.append(self.btn_save_music)
                    y += 48
            elif len(self.rows) > 1:
                self.btn_save_all = wx.Button(self, label=_klabel(self.parent, 'حفظ الكل', ['save3']),
                pos=(14, y), size=(300, 40))
                self.set_name(self.btn_save_all, _klabel(self.parent, 'حفظ الكل', ['save3']))
                self.btn_save_all.Bind(wx.EVT_BUTTON, lambda e: self.save_all())
                self.btns.append(self.btn_save_all)
                y += 48

        self.btn_close = wx.Button(self, label=_klabel(self.parent, 'إغلاق', ['resultclose']),
        pos=(14, y), size=(300, 40))
        self.set_name(self.btn_close, _klabel(self.parent, 'إغلاق', ['resultclose']))
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.parent.show_after_result())
        self.btns.append(self.btn_close)
        y4 = y

        self.hint = wx.StaticText(
        self, pos=(14, y4 + 52), size=(640, 60),
        label=t('سهم يمين وشمال يقدّم ويؤخّر خمس ثوانٍ، وسهم فوق وتحت يعلّي الصوت '
        'ويوطّيه، والإنتر ينفّذ الزر الذي عليه التركيز، والتاب بين الأزرار، '
        'وEsc يرجع إلى الرئيسية.'))
        self.set_name(self.hint, t('اختصارات شاشة النتيجة'))
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        # اللوحة بتستقبل المفاتيح بنفسها: الخطاف الأعلى ما يبعتهاش تاني (كانت بتتنفّذ مرتين)
        self._own_hook = True
        if self.btns:
            self.btns[0].SetFocus()

            # ---------- أدوات ----------
    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'result.set_name')

    def say_state(self, text):
        """نص الحالة على الشاشة فقط: التقديم ومستوى الصوت بلا نطق داخلي."""
        text = str(text or '')
        try:
            self.lbl.SetLabel(text)
            self.set_name(self.lbl, text)
        except Exception as e:
            logs.catch(e, 'result.say.label')
        try:
            a11y.say(text, win=self)
        except Exception as e:
            logs.catch(e, 'result.say.a11y')
        try:
            self.parent.announce_silent(text)
        except Exception as e:
            logs.catch(e, 'result.say.announce')

    def _say(self, text):
        """رسالة للمستخدم: تظهر في سطر الشاشة وتتقال بالكلام."""
        self.say_state(text)

    def focus_first(self):
        """التركيز الابتدائي في شاشة النتيجة على أول زرار، لكي الإنتر يشتغل فورًا."""
        try:
            if self.btns:
                self.btns[0].SetFocus()
                return True
        except Exception as e:
            logs.catch(e, 'result.focus_first')
        return False

    def time_text(self, pos, total):
        def one(ms):
            try:
                sec = max(0, int(ms // 1000))
            except Exception:
                sec = 0
            return '%d:%02d' % (sec // 60, sec % 60)
        return t('الوقت') + ': ' + one(pos) + ' / ' + one(total)

    def _show_time(self):
        try:
            total = self.player.length or self.length
            self.lbl_time.SetLabel(self.time_text(self.player.pos(), total))
        except Exception as e:
            logs.catch(e, 'result.time')

            # ---------- السماع ----------

    def play_source(self):
        if not self.source_path:
            return
        try:
            logs.info('تشغيل: الصف=%s | الملف=%s'
            % (t('الأصل'), os.path.basename(self.source_path)))
        except Exception as e:
            logs.catch(e, 'result.play_source.log')
        self.lbl.SetLabel(t('بسمع الأصل: ') + os.path.basename(self.source_path))
        self._toggle(self.source_path)

    def _toggle(self, path):
        """تشغيل/إيقاف المقطع. أي فشل يظهر في سطر الشاشة ويُقال بالكلام."""
        ok, _why = self.player.toggle(path)
        self.length = self.player.length or self.length
        if ok and self.player.playing:
            self.timer.Start(400)
            self._show_time()
        else:
            self.timer.Stop()

    def _focused_row(self):
        """الصف الذي عليه التركيز الآن: زر استماع أو زر حفظ أو الأصل."""
        try:
            f = wx.Window.FindFocus()
        except Exception:
            f = None
        if f is None:
            return None
        for i, b in enumerate(getattr(self, 'play_btns', [])):
            if f is b and i < len(getattr(self, 'play_rows', [])):
                return self.play_rows[i]
        if f is getattr(self, 'btn_orig', None):
            return {'key': 'original', 'path': self.source_path, 'label': t('الأصل')}
        for i, b in enumerate(getattr(self, 'save_btns', [])):
            if f is b and i < len(self.rows):
                return self.rows[i]
        return None

    def _play_row_obj(self, row):
        """يشغّل صفًا بعينه: الأصل أو أي ناتج، وكل زر يشغّل ملفه هو."""
        if not row:
            return False
        path = row.get('path') or ''
        label = row.get('label') or ''
        try:
            logs.info('تشغيل: الصف=%s | الملف=%s' % (label, os.path.basename(path)))
        except Exception as e:
            logs.catch(e, 'result.play.log')
        if row.get('key') == 'original' or path == self.source_path:
            self.play_source()
            return True
        if os.path.splitext(path)[1].lower() not in AUDIO_EXTS:
            self._say(t('لا يوجد صوت في هذا الصف.'))
            return True
        self.lbl.SetLabel(t('بسمع: ') + label + ' — ' + os.path.basename(path))
        self._toggle(path)
        return True

    def _space_toggle(self):
        """المسافة: تشغيل الصف الذي عليه التركيز بالظبط (الأصل للأصل، والناتج لناتجه)."""
        try:
            row = self._focused_row()
            if row is not None:
                if self._play_row_obj(row):
                    return
            if self.player.path:
                self._toggle(self.player.path)
                return
            if self.play_rows:
                self._play_row_obj(self.play_rows[0])
                return
            self._say(t('لا يوجد مقطع للتشغيل.'))
        except Exception as e:
            logs.catch(e, 'result.space')


    def seek(self, ms):
        """تقديم أو تأخير. الإعلان يقول المكان الجديد بالكلام."""
        try:
            if not self.player.path:
            # الأسهم قبل أول تشغيل: نفتح المقطع الحالي الأول (أو أول ناتج)
                first = self.play_rows[0] if self.play_rows else None
                path = (first or {}).get('path') or self.source_path or ''
                if path and os.path.isfile(path):
                    self._toggle(path)
                else:
                    self._say(t('التقديم غير متاح لهذا المقطع.'))
                    return
            ok, _why = self.player.seek(ms)
            if not ok:
                return
            self._show_time()
            self._say(t('الوقت ') + span_words(self.player.pos() / 1000.0))
        except Exception as e:
            logs.catch(e, 'result.seek')

    def set_volume(self, value):
    # المشغّل هو المسار الوحيد اللي بينطق مستوى الصوت (بأرقام عربية).
    # أي نطق تاني هنا معناه إن NVDA يقول الرقم مرتين.
        self.player.set_volume(value)
        msg = t('مستوى الصوت ') + _ar_num(self.player.volume)
        self.lbl_time.SetLabel(msg)

    def on_timer(self, evt):
        try:
            if not self.player.playing:
                self.timer.Stop()
                return
            self.length = self.player.length or self.length
            self._show_time()
            if self.length and self.player.pos() >= self.length - 150:
                self.player.stop()
                self.timer.Stop()
        except Exception as e:
            logs.catch(e, 'result.timer')

            # ---------- الحفظ ----------
    def save_row(self, row):
        """زر «حفظ <الصف>»: ملف هذا الصف وحده، والشاشة تبقى مفتوحة.

        زر «حفظ الأصل» ينسخ ملف المستخدم ولا ينقله ولا يعيد تسميته أبدًا.
        """
        try:
            orig = str(row.get('key') or '') == 'original'
            self.parent.save_one(row.get('path'), row.get('kind_label') or '',
            dlg_parent=self, copy_only=orig)
            if getattr(self.parent, 'res_saved', False):
                self.saved_any = True
        except Exception as e:
            logs.catch(e, 'result.save_row')

    def _build_classic(self, y):
        """الشكل الكلاسيكي: صفوف «الصوت» ثم ناتج الأداة ثم «الأصل»، وبعدهم الأزرار.

        قرار أبو بدر: الفصل يكون فيها الصوت، الموسيقى، الأصل، وأزرار الحفظ
        وحفظ الكل وإغلاق. وكل أداة بنفس الترتيب: الأصل بعد النواتج دايمًا.
        """
        voc = next((r for r in self.rows if str(r.get('key') or '') == 'vocals'), None)
        sec = next((r for r in self.rows
        if str(r.get('key') or '') not in ('', 'vocals', 'original')), None)
        # أداة ناتجها واحد مش باسم الصوت (زي إزالة الصمت): ناتجها هو الصوت نفسه
        if voc is None and sec is not None:
            voc = dict(sec)
            voc['label'] = t('الصوت')
            voc['kind_label'] = t('صوت')
            sec = None
        orig = None
        if self.show_orig:
            orig = {'key': 'original', 'path': self.source_path,
            'label': t('الأصل'), 'kind_label': t('الأصل')}
        second_name = ''
        if sec is not None:
            second_name = str(sec.get('label') or '') or kind_label(sec.get('key'),
            self.tool_key)
            sec = dict(sec)
            sec['label'] = second_name
            sec['kind_label'] = kind_label(sec.get('key'), self.tool_key) or second_name
        pos = [int(y)]

        def play_btn(row, label):
            b = wx.Button(self, label=label, pos=(14, pos[0]), size=(300, 40))
            self.set_name(b, label)
            if row.get('key') == 'original':
                b.Bind(wx.EVT_BUTTON, lambda e: self.play_source())
                self.btn_orig = b
            else:
                b.Bind(wx.EVT_BUTTON, lambda e, r=row: self._play_row_obj(r))
                self.play_rows.append(row)
                self.play_btns.append(b)
            self.btns.append(b)
            pos[0] += 48

        def save_btn(row, label):
            b = wx.Button(self, label=label, pos=(14, pos[0]), size=(300, 40))
            self.set_name(b, label)
            b.Bind(wx.EVT_BUTTON, lambda e, r=row: self.save_row(r))
            self.save_btns.append(b)
            self.btns.append(b)
            pos[0] += 48

        if voc is not None:
            play_btn(voc, t('الصوت'))
        if sec is not None:
            play_btn(sec, second_name)
        if orig is not None:
            play_btn(orig, t('الأصل'))
        if voc is not None:
            save_btn(voc, t('حفظ الصوت'))
        if sec is not None:
            save_btn(sec, t('حفظ ') + second_name)
        if len(self.rows) > 1:
            self.btn_save_all = wx.Button(self, label=_klabel(self.parent, 'حفظ الكل', ['save3']),
            pos=(14, pos[0]), size=(300, 40))
            self.set_name(self.btn_save_all, _klabel(self.parent, 'حفظ الكل', ['save3']))
            self.btn_save_all.Bind(wx.EVT_BUTTON, lambda e: self.save_all())
            self.btns.append(self.btn_save_all)
            pos[0] += 48
        try:
            logs.info('شاشة النتيجة: الشكل=كلاسيكي | الأداة=%s | الناتج=%s | أزرار=%d'
            % (self.tool_key, second_name or '-', len(self.btns)))
        except Exception as e:
            logs.catch(e, 'ui.result.classic_log')
        return pos[0]

    def _teardown(self, reason=''):
        """فك شاشة النتيجة بخطوات مسجلة قبل التدمير.

        درس من الميدان: كراش native عند إغلاق شاشة النتيجة بعد إزالة الضجيج،
        من غير أي traceback. كل خطوة هنا بتتكتب في السجل، فلو حصل تاني يبان
        آخر خطوة وصلها البرنامج.
        """
        def step(name, fn):
            try:
                fn()
                logs.info('فك شاشة النتيجة: %s | تم' % name)
            except Exception as e:
                logs.catch(e, 'result.teardown.' + name)

        logs.info('فك شاشة النتيجة: بدء | السبب=%s | الأداة=%s'
        % (reason or '-', getattr(self, 'tool_key', '-')))
        # المؤقّت لازم يقف قبل التدمير: مؤقّت شغّال على نافذة بتتدمر = كراش native
        def _stop_timer():
            t = getattr(self, 'timer', None)
            if t is not None:
                t.Stop()
        step('إيقاف المؤقّت', _stop_timer)
        step('إيقاف المشغّل', lambda: getattr(self, 'player', None) and self.player.close())
        step('تفريغ الصفوف', lambda: self.play_rows.clear())
        for attr in ('btn_orig', 'btn_save_all', 'btn_close', 'btn_save_music'):
            w = getattr(self, attr, None)
            if w is not None:
                step('فك ' + attr, lambda w=w: w.Unbind(wx.EVT_BUTTON))
        logs.info('فك شاشة النتيجة: انتهى')

    def _music_rows(self):
        """صفوف الآلات في فصل التراكات: كل الستيمات ما عدا الصوت والأصل."""
        out = []
        for r in (self.rows or []):
            key = str(r.get('key') or '')
            if key in ('', 'vocals', 'original'):
                continue
            if r.get('path') and os.path.isfile(str(r.get('path'))):
                out.append(r)
        return out

    def save_music(self):
        """«حفظ الموسيقى»: كل الآلات في ضغطة واحدة، كل آلة في ملفها المستقل.

        الشاشة تبقى مفتوحة، والصوت لا يُحفظ معها، والأصل لا يُلمس.
        """
        try:
            rows = self._music_rows()
            logs.info('حفظ: الزر=حفظ الموسيقى | عدد الصفوف=%d | الأسماء=[%s]'
            % (len(rows), '، '.join(str(r.get('label') or '') for r in rows)))
            if not rows:
                self._say(t('لا توجد آلات جاهزة للحفظ.'))
                return
            self.parent.save_rows(rows, dlg_parent=self)
            if getattr(self.parent, 'res_saved', False):
                self.saved_any = True
        except Exception as e:
            logs.catch(e, 'result.save_music')

    def save_all(self):
        """«حفظ الكل»: كل صفوف النتيجة مرة واحدة. الأصل لا يُحفظ."""
        try:
            self.parent.save_rows(self.rows, dlg_parent=self)
            if getattr(self.parent, 'res_saved', False):
                self.saved_any = True
        except Exception as e:
            logs.catch(e, 'result.save_all')

    def save(self, which):
        try:
            self.parent.save_which(which, dlg_parent=self)
            if getattr(self.parent, 'res_saved', False):
                self.saved_any = True
        except Exception as e:
            logs.catch(e, 'result.save')

            # ---------- المفاتيح ----------
    def on_key(self, evt):
    # الإنتر ينفّذ الزر الذي عليه التركيز، والمسافة تشغّل وتوقف المقطع فقط،
    # وسهم يمين/شمال تقديم وتأخير خمس ثوانٍ، وفوق/تحت مستوى الصوت،
    # وTab وShift+Tab بين الأزرار، وEsc يرجع للرئيسية.
        try:
            code = evt.GetKeyCode()
            if code == wx.WXK_ESCAPE:
                self.close_panel()
                try:
                    self.parent.announce(t('رجعت للشاشة الرئيسية.'))
                except Exception as e:
                    logs.catch(e, 'result.esc.announce')
                return
            if code == wx.WXK_TAB:
                _tab_move(self, evt)
                return
            if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
                if _press_focused(self):
                    return
            if code in (getattr(wx, 'WXK_SPACE', 32),):
            # المسافة للمقطع فقط: تشغيل وإيقاف. ممنوع تنفّذ أي زرار.
                self._space_toggle()
                return
            right = getattr(wx, 'WXK_RIGHT', 316)
            left = getattr(wx, 'WXK_LEFT', 314)
            up = getattr(wx, 'WXK_UP', 315)
            down = getattr(wx, 'WXK_DOWN', 317)
            if code == right:
                self.seek(5000)
                return
            if code == left:
                self.seek(-5000)
                return
            if code == up:
                self.set_volume(self.player.volume + 10)
                return
            if code == down:
                self.set_volume(self.player.volume - 10)
                return
        except Exception as e:
            logs.catch(e, 'result.key')
        evt.Skip()

    def on_close(self, evt):
        try:
            if getattr(self.parent, 'res_saved', False) is False and self.rows:
                ans = _ask_save_now(self, 'تأكيد الإغلاق')
                if ans == 'cancel':
                    return
                if ans == 'save':
                    self.parent.save_which('all', dlg_parent=self)
                    if not getattr(self.parent, 'res_saved', False):
                        return
        except Exception as e:
            logs.catch(e, 'result.close.ask')
        try:
            self.timer.Stop()
            self.player.close()
        except Exception as e:
            logs.catch(e, 'result.close.player')
        try:
            self.parent.show_after_result()
        except Exception as e:
            logs.catch(e, 'result.show_main')

    def stop_timers(self):
        """إلغاء مؤقتات الإعلان قبل تدمير شاشة النتيجة."""
        try:
            a11y.cancel_timers()
        except Exception as e:
            logs.catch(e, 'result.stop_timers.a11y')

    def close_panel(self):
        """إغلاق شاشة النتيجة: تسأل عن الحفظ، وبعدها ترجع للرئيسية في نفس النافذة."""
        self.on_close(None)


class _FocusText(wx.StaticText):
    """سطر نص قابل للتركيز بالتاب: قارئ الشاشة يوصله وينطق اللي فيه.

    wx.StaticText عادي مش بيدخل في التاب، فبنقول لـwx إنه بيقبل التركيز.
    """

    FORCE_FOCUS = True

    def __init__(self, *a, **k):
        k.pop('style', None)
        wx.StaticText.__init__(self, *a, **k)

    def AcceptsFocus(self):
        return True

    def AcceptsFocusFromKeyboard(self):
        return True


class ProcWindow(wx.Panel):
    """شاشة العملية: لوحة جوه النافذة الرئيسية نفسها، مفيش نافذة تانية ولا Alt+Tab.

    مفيش أي حقل كتابة في الشاشة: كل حاجة سطر نص عادي وشريط واحد.
    """

    def __init__(self, parent, title, media_seconds=0.0, tts=False):
        wx.Panel.__init__(self, parent, size=parent.GetClientSize())
        self.SetName(title)
        self.parent = parent
        _rtl(self)
        self.tool_title = title
        # ١٫٢٫٤٤: مسار تحويل النص ما يستخدمش معدل الفصل في أي تقدير
        self.tts = bool(tts)
        try:
            self.media_seconds = float(media_seconds or 0.0)
        except Exception:
            self.media_seconds = 0.0
        self.started_at = time.time()
        self.stage = ''
        self.history = []
        self.eta = None
        self._eta_text = ''
        self._eta_at = 0.0
        # ١.٢.٣٥: الوقت المتبقي من العامل (ثوانٍ)، وأرضية تمنع الرجوع للخلف
        self._left_secs = None
        self._eta_floor = None
        self._elapsed_shown = -1
        self._pct = 0
        self._said_pct = -1
        self._real_pct = 0
        self._disp_pct = 0
        self._total_est = None
        self._engine_at = 0.0
        self.lbl = wx.StaticText(self, pos=(14, 12), size=(600, 26), label=title)
        self.set_name(self.lbl, title)
        # سطر الحالة: جارٍ الفصل — النسبة، أو آخر مرحلة وصلها المحرك
        self.lbl_state = wx.StaticText(self, pos=(14, 44), size=(600, 26),
        label=self._state_text(0))
        self.set_name(self.lbl_state, self._state_text(0))
        # سطر الوقت المتبقي: جارٍ التحضير قبل أول نسبة من المحرك
        self.lbl_eta = wx.StaticText(self, pos=(14, 74), size=(600, 26),
        label=t('جاري التحضير'))
        self.set_name(self.lbl_eta, t('جاري التحضير'))
        # سطر واحد فوق الشريط: جارٍ الفصل ١٠٠٪، وقابل للتركيز بالتاب
        self.lbl_pct = _FocusText(self, pos=(14, 104), size=(600, 24),
        label=self._bar_text(0))
        self.set_name(self.lbl_pct, self._bar_text(0))
        try:
            self.lbl_pct.Bind(wx.EVT_SET_FOCUS, self._on_pct_focus)
        except Exception as e:
            logs.catch(e, 'proc.pct_focus_bind')
        self.gauge = wx.Gauge(self, range=100, pos=(14, 132), size=(600, 26))
        self.gauge.SetName(t('شريط التقدم'))
        self.gauge.Show(True)
        self.lbl_elapsed = wx.StaticText(self, pos=(14, 166), size=(600, 24),
        label=t('المنقضي: ') + span_words(0))
        self.set_name(self.lbl_elapsed, t('المنقضي: ') + span_words(0))
        self.btn_stop = wx.Button(self, label=_klabel(self.parent, 'إيقاف العملية', ['stop']),
        pos=(14, 200), size=(240, 42))
        self.btn_stop.SetName(_klabel(self.parent, 'إيقاف العملية', ['stop']))
        self.btn_stop.Bind(wx.EVT_BUTTON, lambda e: self.parent.on_stop())
        self.btn_stop.SetFocus()
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        # اللوحة بتستقبل المفاتيح بنفسها: الخطاف الأعلى ما يبعتهاش تاني
        self._own_hook = True
        # ظهور صريح لسطر النص والشريط بعد الترتيب
        try:
            self.lbl_pct.Show(True)
            self.gauge.Show(True)
            self.Layout()
        except Exception as e:
            logs.catch(e, 'proc.layout')
            # تحديث سطر الشريط كل ثانية (بلا إعلان) عشان الوقت المنقضي يتحرك
        self.tick = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._tick, self.tick)
        self.tick.Start(1000)
        self.announce_state(t('شاشة العملية: ') + title)

    def _state_text(self, pct):
        """سطر الحالة: آخر مرحلة من المحرك لو موجودة، وإلا «جارٍ» + اسم العملية."""
        try:
            if self.stage:
                return self.stage
            return t('جارٍ ') + self.tool_title + ' — ' + _ar_num(int(pct)) + '٪'
        except Exception as e:
            logs.catch(e, 'proc.state_text')
            return self.tool_title

    def set_name(self, w, text):
        try:
            w.SetName(text)
        except Exception as e:
            logs.catch(e, 'proc.set_name')

    def announce_state(self, text):
        """نص الحالة على الشاشة، وإعلان للقارئ عبر Accessible على سطر النسبة.

        لا SAPI ولا نطق داخلي: القارئ هو الذي ينطق، ونحن نعطيه الاسم الصحيح
        عبر كائن Accessible حقيقي.
        """
        text = str(text or '')
        # المنطوق قصير فقط: النسبة أو مستوى الصوت أو الوقت. سطر الحالة المركّب لا يُعلن.
        short = _short_say(text)
        if short and short != getattr(self, '_last_said', '') and _pct_announce_allowed(text):
            self._last_said = short
            try:
                a11y.say(short, win=self)
            except Exception as e:
                logs.catch(e, 'proc.say.a11y')
        try:
            par = getattr(self, 'parent', None)
            if par is not None:
                par._in_proc_say = True
                try:
                    par.announce_silent(text)
                finally:
                    par._in_proc_say = False
            else:
                self.lbl_state.SetLabel(text)
        except Exception as e:
            logs.catch(e, 'proc.say.status')

    def _bar_text(self, pct):
        """نص الشريط: العملية والنسبة، وما عُولج من الملف، والمنقضي، والمتبقي."""
        try:
            val = int(pct)
            txt = (t('جارٍ ') + str(self.tool_title or '') + ' '
            + _ar_num(val) + '٪')
            if getattr(self, 'media_seconds', 0) > 1:
                done = self.media_seconds * max(0.0, min(100.0, float(val))) / 100.0
                txt += t(' — تمت معالجة ') + span_words(done) + t(' من الملف')
            start = self._engine_at or self.started_at
            sec = int(max(0.0, time.time() - (start or time.time())))
            txt += t(' — مضى ') + span_words(sec)
            if getattr(self, '_eta_text', ''):
                txt += t(' — ') + self._eta_text
            return txt
        except Exception as e:
            logs.catch(e, 'proc.bar_text')
            return t('جارٍ ')

    DEFAULT_RATE = 8.0

    def _rate(self):
        """ثواني المعالجة لكل ثانية صوت: المعدل المحفوظ من آخر عملية ناجحة."""
        try:
            value = float(settings.get('sepRate') or 0.0)
        except Exception:
            value = 0.0
        return value if value > 0.2 else self.DEFAULT_RATE

    def _estimate_total(self):
        """الزمن الكلي المقدَّر بالثواني من مدة المقطع × المعدل المحفوظ."""
        if getattr(self, 'tts', False):
        # تحويل النص بيتقدّر بإنتاجية الحروف من العامل، لا بمعدل الفصل
            return None
        try:
            media = float(getattr(self, 'media_seconds', 0) or 0)
        except Exception:
            media = 0.0
        if media <= 1:
            return None
        return media * self._rate()

    def _tick(self, evt=None):
        """تحديث دوري: يحرّك الشريط من الثانية الأولى بالمعدل المحفوظ."""
        try:
            real = int(getattr(self, '_real_pct', 0) or 0)
            est = getattr(self, '_total_est', None)
            if not est:
                est = self._estimate_total()
                self._total_est = est
            if real < 100 and est and not getattr(self, 'tts', False):
                start = self._engine_at or self.started_at
                spent = max(0.0, time.time() - (start or time.time()))
                guess = int(100.0 * spent / float(est)) if est else real
                # لا نتجاوز ٩٩ قبل النهاية، ولا نرجع لورا
                guess = max(real, min(99, guess))
                self._show_pct(guess)
            else:
                self._show_pct(max(real, int(getattr(self, '_disp_pct', 0) or 0)))
        except Exception as e:
            logs.catch(e, 'proc.tick')

    def _on_pct_focus(self, evt=None):
        """لما التركيز يوصل سطر النسبة: نعلن النص الحالي بالكامل."""
        try:
            self.announce_state(self.status_line())
        except Exception as e:
            logs.catch(e, 'proc.pct_focus')
        try:
            if evt is not None:
                evt.Skip()
        except Exception:
            pass

    def status_line(self):
        """سطر واحد يقول المرحلة والنسبة والوقت المنقضي، لإعادة سماعه وقت الحاجة."""
        try:
            bar = self._bar_text(self._pct)
            if self.stage:
                return self.stage + ' — ' + bar
            return bar
        except Exception as e:
            logs.catch(e, 'proc.status_line')
            return str(self.tool_title or '')

    def on_key(self, evt):
        """Esc = رجوع، وTab و Shift+Tab ينقلوا التركيز بنفسنا: مفيش حبس تركيز.

        مربع النص متعدد الأسطر بيبلع Tab، والفريم من غير بانل مش حاوية تنقل،
        فبناخد Tab هنا قبل ما يوصل للمربع وبنحرّك التركيز.
        """
        try:
            code = evt.GetKeyCode()
            if code == wx.WXK_ESCAPE:
                self.parent._esc_while_running()
                return
            if code == wx.WXK_TAB:
                _tab_move(self, evt)
                # إعادة سماع الحالة بالتاب: مفيش سطور بتاخد تركيز، فده الطريق ليها
                try:
                    self.announce_state(self.status_line())
                except Exception as e:
                    logs.catch(e, 'proc.tab_say')
                return
            if code in (getattr(wx, 'WXK_RETURN', 13), getattr(wx, 'WXK_NUMPAD_ENTER', 13)):
                if _press_focused(self):
                    return
        except Exception as e:
            logs.catch(e, 'proc.key')
        evt.Skip()

    def push(self, text):
        """آخر مرحلة من المحرك: تظهر في سطر الحالة، وتتحفظ كلها للتقرير."""
        try:
            msg = ' '.join(str(text or '').split())
            if not msg:
                return
            self.history.append(msg)
            changed = (msg[:90] != self.stage)
            self.stage = msg[:90]
            self.lbl_state.SetLabel(self.stage)
            self.set_name(self.lbl_state, self.stage)
            self._elapsed()
            if changed:
                self.announce_state(self.stage)
        except Exception as e:
            logs.catch(e, 'proc.push')

    def _elapsed(self):
        """سطر الوقت المنقضي: بيتحدث كل ثانية، وبيفضل ظاهر قبل أول نسبة."""
        try:
            sec = int(max(0.0, time.time() - self.started_at))
            if sec == self._elapsed_shown:
                return
            self._elapsed_shown = sec
            txt = t('المنقضي: ') + span_words(sec)
            self.lbl_elapsed.SetLabel(txt)
            self.set_name(self.lbl_elapsed, txt)
        except Exception as e:
            logs.catch(e, 'proc.elapsed')

    def preparing(self):
        """قبل أول نسبة من المحرك: الشريط على صفر، والسطر يقول جارٍ تحميل النموذج."""
        try:
            self.started_at = time.time()
            self._pct = 0
            self.gauge.SetValue(0)
            self.stage = ''
            msg = t('جارٍ التحضير…')
            self.lbl_state.SetLabel(msg)
            self.set_name(self.lbl_state, msg)
            self._said_pct = -10
            self.announce_state(msg)
            self.lbl_pct.SetLabel(self._bar_text(0))
            self.set_name(self.lbl_pct, self._bar_text(0))
            eta = t('جاري التحضير')
            self._eta_text = eta
            self._eta_at = time.time()
            self.lbl_eta.SetLabel(eta)
            self.set_name(self.lbl_eta, eta)
            self._elapsed_shown = -1
            self._elapsed()
        except Exception as e:
            logs.catch(e, 'proc.preparing')

    def pct(self, n, say=True, left=None):
        """النسبة الحقيقية من المحرك: تُحفظ، ويُقدَّر بها الزمن الكلي، ثم تُعرض.

        left: الوقت المتبقي بالثواني كما حسبه العامل من متوسط زمن المقطع.
        """
        try:
            val = max(0, min(100, int(n)))
            if left is not None:
                try:
                    left = float(left)
                except Exception:
                    left = None
                if left is not None and left >= 0:
                    self._left_secs = left
            now = time.time()
            self._real_pct = val
            self._real_at = now
            if not self._engine_at:
                self._engine_at = now
            spent = max(0.0, now - (self.started_at or now))
            if val >= 2 and spent > 0:
                raw = spent * 100.0 / float(val)
                self._total_est = (raw if getattr(self, '_total_est', None) is None
                else (0.7 * self._total_est + 0.3 * raw))
            self._show_pct(max(val, getattr(self, '_disp_pct', 0)), say=say)
        except Exception as e:
            logs.catch(e, 'proc.pct')

    def _show_pct(self, val, say=True):
        """يعرض نسبة (حقيقية أو محسوبة بالزمن)، ويعلن العشرات منها فقط."""
        try:
            val = max(0, min(100, int(val)))
            self._disp_pct = val
            self._pct = val
            self.gauge.SetValue(val)
            txt = self._bar_text(val)
            self.lbl_pct.SetLabel(txt)
            self.set_name(self.lbl_pct, txt)
            if say and (val >= self._said_pct + 10 or (val >= 10 and self._said_pct < 0)):
                self._said_pct = val - (val % 10)
                self.announce_state(_ar_num(self._said_pct) + t(' بالمئة'))
            if not self.stage:
                st = self._state_text(val)
                self.lbl_state.SetLabel(st)
                self.set_name(self.lbl_state, st)
            self._elapsed()
            self._eta_update(val)
        except Exception as e:
            logs.catch(e, 'proc.show_pct')

    def _eta_update(self, pct):
        """الوقت المتبقي: من العامل أولًا، وإلا من سرعة النسبة.

        قاعدة المستخدم: الرقم ما يزيدش أبدًا، ولما المقاطع تخلص يبقى صفرًا
        ويتوقف. قبل كده كان محسوبًا من النسبة وحدها، فلما النسبة تقف على ٩٩٪
        كان الرقم يكبر مع الوقت (١٥ ← ٢٢ ثانية) — وده اللي شافه.
        """
        try:
            now = time.time()
            spent = max(0.0, now - self.started_at)
            cand = None
            source = ''
            if getattr(self, 'tts', False):
            # ١٫٢٫٤٤: تقدير واحد فقط، من إنتاجية الحروف المقاسة في الجلسة
                if self._left_secs is None:
                    txt = t('جاري التحضير')
                    if txt != self._eta_text and (now - self._eta_at) >= 2.0:
                        self._eta_text = txt
                        self._eta_at = now
                        self.lbl_eta.SetLabel(txt)
                        self.set_name(self.lbl_eta, txt)
                    return
                cand = max(0.0, float(self._left_secs))
                source = 'الحروف'
            elif self._left_secs is not None:
                cand = max(0.0, float(self._left_secs))
                source = 'المقاطع'
            elif pct >= 3:
                raw = spent * (100.0 - pct) / float(pct)
                self.eta = raw if self.eta is None else (0.7 * self.eta + 0.3 * raw)
                cand = self.eta
                source = 'النسبة'
            else:
                est = self._estimate_total()
                if est:
                    cand = max(0.0, float(est) - spent)
                    source = 'المعدل المحفوظ'
            if cand is None:
                txt = t('جاري التحضير')
            else:
                if pct >= 100:
                    cand = 0.0
                if not getattr(self, 'tts', False):
                # أرضية: أقل رقم وصله، فما يرجعش يزيد مهما حصل
                    if self._eta_floor is None or cand < self._eta_floor:
                        self._eta_floor = cand
                    cand = self._eta_floor
                txt = t('الوقت المتبقي: ') + span_words(max(0, int(round(cand))))
                # التحديث كل ثانيتين على الأكثر، ولو النص اتغير فعلًا
            if txt != self._eta_text and (now - self._eta_at) >= 2.0:
                self._eta_text = txt
                self._eta_at = now
                self.lbl_eta.SetLabel(txt)
                self.set_name(self.lbl_eta, txt)
                logs.progress('%s | النسبة=%d | المصدر=%s | المنقضي=%d'
                % (txt, int(pct), source or '؟', int(spent)))
        except Exception as e:
            logs.catch(e, 'proc.eta')

    def stop_timers(self):
        """إيقاف مؤقّت الشريط وإلغاء مؤقتات الإعلان عند إخفاء شاشة العملية."""
        try:
            self.tick.Stop()
        except Exception as e:
            logs.catch(e, 'proc.stop_timers')
        try:
            a11y.cancel_timers()
        except Exception as e:
            logs.catch(e, 'proc.stop_timers.a11y')

    def focus_first(self):
        """نفس نقطة التركيز الابتدائية لشاشة العملية."""
        return self.focus_state()

    def focus_state(self):
        """التركيز الابتدائي على سطر الحالة/الشريط، لكي القارئ ينطق الحالة أول ما تفتح."""
        try:
            self.lbl_pct.SetFocus()
        except Exception as e:
            logs.catch(e, 'proc.focus_state')
        try:
            self.announce_state(self.status_line())
        except Exception as e:
            logs.catch(e, 'proc.focus_state.say')


class _NoTray(object):
    """بديل وقت ما مكتبة wx تكون من غير دعم أيقونة شريط المهام."""

    def __init__(self, frame):
        raise RuntimeError('لا يوجد دعم لأيقونة شريط المهام في هذه النسخة')


_TrayBase = wx.adv.TaskBarIcon if getattr(wx, 'adv', None) is not None else _NoTray


class AlfTray(_TrayBase):
    """أيقونة شريط المهام وقائمتها: فتح، خروج."""

    def __init__(self, frame):
        _TrayBase.__init__(self)
        self.frame = frame
        try:
            icon = wx.ArtProvider.GetIcon(wx.ART_INFORMATION, wx.ART_TOOLBAR, (16, 16))
            self.SetIcon(icon, version.APP_NAME)
        except Exception as e:
            logs.catch(e, 'tray.icon')
        if getattr(wx, 'adv', None) is not None:
            self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, lambda e: frame.show_from_tray())

    def CreatePopupMenu(self):
        menu = wx.Menu()
        it = menu.Append(wx.ID_ANY, t('فتح'))
        self.Bind(wx.EVT_MENU, lambda e: self.frame.show_from_tray(), it)
        it = menu.Append(wx.ID_ANY, t('خروج'))
        self.Bind(wx.EVT_MENU, lambda e: self.frame.quit_app(), it)
        return menu
