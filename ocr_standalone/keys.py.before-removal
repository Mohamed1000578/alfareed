"""جدول الاختصارات: منقول بالحرف من gui.ps1 القديم (جدول shortcuts + مجموعاته).

كل سطر: مفتاح داخلي، الاختصار الافتراضي، اسم الوظيفة، والمكان اللي بتشتغل فيه.
الاختصار اللي المستخدم بيغيره بيتحفظ في shortcuts.json جوه مجلد البيانات.
"""
import json
import os

from . import logs, paths

DEFAULTS = [
{
"slot": "ttsenter",
"keys": "Ctrl+Alt+B",
"func": "أدخل النص",
"where": "شاشة تحويل النص إلى كلام"
},
{
"slot": "ttsbook",
"keys": "Ctrl+Alt+W",
"func": "اختر كتاب txt",
"where": "شاشة تحويل النص إلى كلام"
},
{
"slot": "ttsvoice",
"keys": "Ctrl+Alt+Q",
"func": "اختيار الصوت",
"where": "شاشة تحويل النص إلى كلام"
},
{
"slot": "start",
"keys": "Ctrl+F1",
"func": "بدء العملية",
"where": "الشاشة الرئيسية"
},
{
"slot": "repeat",
"keys": "Ctrl+Enter",
"func": "تكرار آخر عملية",
"where": "الشاشة الرئيسية"
},
{
"slot": "stop",
"keys": "Esc",
"func": "إيقاف العملية مع تأكيد",
"where": "شاشة العملية"
},
{
"slot": "stopnow",
"keys": "Ctrl+Shift+X",
"func": "إيقاف فوري بلا تأكيد",
"where": "شاشة العملية"
},
{
"slot": "srcaudio",
"keys": "Ctrl+Shift+A",
"func": "فصل مقطع صوتي",
"where": "الشاشة الرئيسية"
},
{
"slot": "srcvideo",
"keys": "Ctrl+Shift+V",
"func": "فصل مقطع فيديو",
"where": "الشاشة الرئيسية"
},
{
"slot": "srclink",
"keys": "Ctrl+Shift+L",
"func": "فصل رابط يوتيوب",
"where": "الشاشة الرئيسية"
},
{
"slot": "modesel",
"keys": "Ctrl+Alt+M",
"func": "نوع العملية",
"where": "الشاشة الرئيسية"
},
{
"slot": "fmt",
"keys": "Ctrl+Shift+E",
"func": "صيغة الحفظ",
"where": "الإعدادات"
},
{
"slot": "lang",
"keys": "Ctrl+Shift+K",
"func": "لغة الواجهة",
"where": "الإعدادات"
},
{
"slot": "savesettings",
"keys": "Ctrl+Shift+H",
"func": "حفظ الإعدادات",
"where": "الإعدادات"
},
{
"slot": "cancelsettings",
"keys": "Ctrl+Shift+Z",
"func": "إلغاء الإعدادات",
"where": "الإعدادات"
},
{
"slot": "preview",
"keys": "مسافة",
"func": "معاينة المقطع",
"where": "الشاشة الرئيسية"
},
{
"slot": "recent",
"keys": "Ctrl+R",
"func": "آخر المقاطع",
"where": "الشاشة الرئيسية"
},
{
"slot": "save1",
"keys": "Ctrl+1",
"func": "حفظ الصوت",
"where": "شاشة النتيجة"
},
{
"slot": "save2",
"keys": "Ctrl+2",
"func": "حفظ الموسيقى",
"where": "شاشة النتيجة"
},
{
"slot": "save3",
"keys": "Ctrl+S",
"func": "حفظ الكل",
"where": "شاشة النتيجة"
},
{
"slot": "savetext",
"keys": "Ctrl+4",
"func": "حفظ كملف نص",
"where": "نافذة التفريغ"
},
{
"slot": "copytext",
"keys": "Ctrl+C",
"func": "نسخ النص إلى الحافظة",
"where": "نافذة التفريغ"
},
{
"slot": "report",
"keys": "Ctrl+O",
"func": "إرسال التقرير للمطور",
"where": "الشاشة الرئيسية"
},
{
"slot": "saveas",
"keys": "Ctrl+Shift+O",
"func": "حفظ باسم",
"where": "شاشة النتيجة"
},
{
"slot": "copyreport",
"keys": "Ctrl+Alt+C",
"func": "نسخ التقرير إلى الحافظة",
"where": "الشاشة الرئيسية"
},
{
"slot": "savefolder",
"keys": "Ctrl+Shift+F",
"func": "فتح مجلد الحفظ",
"where": "الشاشة الرئيسية"
},
{
"slot": "models",
"keys": "Ctrl+M",
"func": "النماذج",
"where": "الإعدادات"
},
{
"slot": "copylog",
"keys": "F4",
"func": "نسخ السجل",
"where": "الشاشة الرئيسية"
},
{
"slot": "main",
"keys": "Ctrl+F3",
"func": "الرئيسية",
"where": "الشاشة الرئيسية"
},
{
"slot": "settings",
"keys": "Ctrl+F2",
"func": "الإعدادات",
"where": "الشاشة الرئيسية"
},
{
"slot": "whatsnew",
"keys": "Ctrl+F5",
"func": "الجديد في آخر إصدار",
"where": "أي شاشة"
},
{
"slot": "update",
"keys": "Ctrl+U",
"func": "التحقق من التحديثات",
"where": "أي شاشة"
},
{
"slot": "devcontact",
"keys": "Ctrl+Shift+C",
"func": "التواصل مع المطور",
"where": "أي شاشة"
},
{
"slot": "suggest",
"keys": "Ctrl+Shift+G",
"func": "إرسال اقتراح",
"where": "أي شاشة"
},
{
"slot": "notices",
"keys": "Ctrl+Shift+N",
"func": "الإشعارات",
"where": "أي شاشة"
},
{
"slot": "telegram",
"keys": "Ctrl+Shift+Y",
"func": "تيليجرام المطور",
"where": "أي شاشة"
},
{
"slot": "whatsapp",
"keys": "Ctrl+Shift+W",
"func": "واتساب المطور",
"where": "أي شاشة"
},
{
"slot": "gmail",
"keys": "Ctrl+Shift+U",
"func": "جيميل المطور",
"where": "أي شاشة"
},
{
"slot": "facebook",
"keys": "Ctrl+Shift+T",
"func": "فيسبوك المطور",
"where": "أي شاشة"
},
{
"slot": "voicesay",
"keys": "Ctrl+Shift+Enter",
"func": "تحويل النص إلى كلام",
"where": "نافذة الأصوات"
},
{
"slot": "voiceplay",
"keys": "Alt+Shift+1",
"func": "استماع للصوت المولّد",
"where": "نافذة الأصوات"
},
{
"slot": "voicesave",
"keys": "Alt+Shift+2",
"func": "حفظ الصوت المولّد",
"where": "نافذة الأصوات"
},
{
"slot": "tabs",
"keys": "F6",
"func": "التنقل بين التبويبات",
"where": "الشاشة الرئيسية"
},
{
"slot": "menuabout",
"keys": "Ctrl+Alt+2",
"func": "قائمة حول",
"where": "الشاشة الرئيسية"
},
{
"slot": "about",
"keys": "F1",
"func": "عن البرنامج",
"where": "أي شاشة"
},
{
"slot": "shortcuts",
"keys": "F2",
"func": "اختصارات البرنامج",
"where": "أي شاشة"
},
{
"slot": "tool1",
"keys": "Ctrl+Alt+Shift+1",
"func": "اختيار فصل الصوت عن الموسيقى",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool2",
"keys": "Ctrl+Alt+Shift+2",
"func": "اختيار فصل التراكات",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool3",
"keys": "Ctrl+Alt+Shift+3",
"func": "اختيار إزالة الصدى",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool4",
"keys": "Ctrl+Alt+Shift+4",
"func": "اختيار إزالة التردد",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool5",
"keys": "Ctrl+Alt+Shift+5",
"func": "اختيار إزالة الأنفاس",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool6",
"keys": "Ctrl+Alt+Shift+6",
"func": "اختيار إزالة الصمت",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool7",
"keys": "Ctrl+Alt+Shift+7",
"func": "اختيار إزالة الضجيج",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool8",
"keys": "Ctrl+Alt+Shift+8",
"func": "اختيار تفريغ الصوت إلى نص",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool9",
"keys": "Ctrl+Alt+Shift+9",
"func": "اختيار التصحيح الاسترشادي للتلاوة",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool10",
"keys": "Ctrl+Alt+Shift+0",
"func": "اختيار تحويل النص إلى كلام",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool11",
"keys": "Ctrl+Alt+Shift+F",
"func": "اختيار تحويل الصيغ",
"where": "الشاشة الرئيسية"
},
{
"slot": "tool12",
"keys": "Ctrl+Alt+Shift+O",
"func": "اختيار تحويل الكتب المصوّرة إلى نص",
"where": "الشاشة الرئيسية"
},
{
"slot": "ocrpickfile",
"keys": "Ctrl+Alt+O",
"func": "اختر ملف PDF",
"where": "شاشة تحويل الكتب المصوّرة"
},
{
"slot": "ocrpickdir",
"keys": "Ctrl+Alt+D",
"func": "اختر مجلد صور",
"where": "شاشة تحويل الكتب المصوّرة"
},
{
"slot": "ocrstart",
"keys": "Ctrl+Alt+X",
"func": "ابدأ التحويل",
"where": "شاشة تحويل الكتب المصوّرة"
},
{
"slot": "modetoggle",
"keys": "Ctrl+Shift+M",
"func": "اختيار فصل الصوت عن الموسيقى",
"where": "الشاشة الرئيسية"
},
{
"slot": "guide",
"keys": "F3",
"func": "دليل الاستخدام",
"where": "أي شاشة"
},
{
"slot": "resultnext",
"keys": "Ctrl+Tab",
"func": "العنصر التالي في شاشة النتيجة",
"where": "شاشة النتيجة"
},
{
"slot": "resultprev",
"keys": "Ctrl+Shift+Tab",
"func": "العنصر السابق في شاشة النتيجة",
"where": "شاشة النتيجة"
},
{
"slot": "listen1",
"keys": "Alt+1",
"func": "سماع الصوت",
"where": "شاشة النتيجة"
},
{
"slot": "listen2",
"keys": "Alt+2",
"func": "سماع الناتج الثاني",
"where": "شاشة النتيجة"
},
{
"slot": "listen3",
"keys": "Alt+3",
"func": "سماع الأصل",
"where": "شاشة النتيجة"
},
{
"slot": "outfold",
"keys": "Ctrl+Shift+D",
"func": "فتح مجلد آخر نتيجة",
"where": "الشاشة الرئيسية"
},
{
"slot": "zoom",
"keys": "F11",
"func": "تكبير النافذة واستعادتها",
"where": "أي شاشة"
},
{
"slot": "confirmok",
"keys": "Enter",
"func": "الموافقة على رسالة البدء",
"where": "رسالة البدء"
},
{
"slot": "confirmcancel",
"keys": "Alt+Esc",
"func": "إلغاء رسالة البدء",
"where": "رسالة البدء"
},
{
"slot": "quit",
"keys": "Alt+F4",
"func": "إغلاق البرنامج",
"where": "أي شاشة"
},
{
"slot": "srcfolder",
"keys": "Ctrl+Shift+B",
"func": "فصل مجلد كامل",
"where": "الشاشة الرئيسية"
},
{
"slot": "quality",
"keys": "Ctrl+Shift+Q",
"func": "جودة الصوت الافتراضية",
"where": "الإعدادات"
},
{
"slot": "savedir",
"keys": "Ctrl+Shift+P",
"func": "تغيير مجلد الحفظ",
"where": "الإعدادات"
},
{
"slot": "voiceget",
"keys": "Ctrl+Alt+V",
"func": "تنزيل الصوت المختار أو حذفه",
"where": "الإعدادات"
},
{
"slot": "speed",
"keys": "Ctrl+Alt+S",
"func": "سرعة الصوت",
"where": "الإعدادات"
},
{
"slot": "chk1",
"keys": "Ctrl+Alt+3",
"func": "منع الجهاز من النوم",
"where": "الإعدادات"
},
{
"slot": "chk2",
"keys": "Ctrl+Alt+4",
"func": "تأكيد قبل الإغلاق أثناء العملية",
"where": "الإعدادات"
},
{
"slot": "chk4",
"keys": "Ctrl+Alt+6",
"func": "سماع معاينة بعد ٣٠ ثانية",
"where": "الإعدادات"
},
{
"slot": "chk5",
"keys": "Ctrl+Alt+7",
"func": "يفتح مع الويندوز",
"where": "الإعدادات"
},
{
"slot": "chk6",
"keys": "Ctrl+Alt+8",
"func": "يشتغل في الخلفية",
"where": "الإعدادات"
},
{
"slot": "chk7",
"keys": "Ctrl+Alt+9",
"func": "الإعلان عن التحديث الجديد",
"where": "الإعدادات"
},
{
"slot": "chk8",
"keys": "Ctrl+Alt+0",
"func": "التحقق من التحديثات تلقائيًا",
"where": "الإعدادات"
},
{
"slot": "srcsel",
"keys": "Ctrl+Shift+J",
"func": "كومبو العملية",
"where": "الشاشة الرئيسية"
},
{
"slot": "cvfrom",
"keys": "Ctrl+Alt+F",
"func": 'كومبو «من صيغة»',
"where": "الشاشة الرئيسية"
},
{
"slot": "cvto",
"keys": "Ctrl+Alt+U",
"func": 'كومبو «إلى صيغة»',
"where": "الشاشة الرئيسية"
},
{
"slot": "pickfile",
"keys": "Ctrl+Alt+P",
"func": "اختر ملف",
"where": "الشاشة الرئيسية"
},
{
"slot": "pickbook",
"keys": "Ctrl+Alt+K",
"func": "اختر الكتاب",
"where": "الشاشة الرئيسية"
},
{
"slot": "linkgo",
"keys": "Ctrl+Alt+G",
"func": "فصل رابط يوتيوب",
"where": "الشاشة الرئيسية"
},
{
"slot": "linkcancel",
"keys": "Ctrl+Alt+L",
"func": "إلغاء لوحة الرابط",
"where": "الشاشة الرئيسية"
},
{
"slot": "resultclose",
"keys": "Ctrl+W",
"func": "إغلاق شاشة النتيجة",
"where": "شاشة النتيجة"
},
{
"slot": "dlgclose",
"keys": "Alt+C",
"func": "إغلاق النافذة",
"where": "أي نافذة"
},
{
"slot": "openlog",
"keys": "Ctrl+Alt+J",
"func": "فتح مجلد السجل",
"where": "نافذة النص"
},
{
"slot": "shsave",
"keys": "Ctrl+Alt+H",
"func": "حفظ التغييرات",
"where": "نافذة الاختصارات"
},
{
"slot": "shreset",
"keys": "Ctrl+Alt+R",
"func": "استعادة الاختصارات الافتراضية",
"where": "نافذة الاختصارات"
},
{
"slot": "noticeopen",
"keys": "Ctrl+Alt+N",
"func": "عرض الإشعار",
"where": "نافذة الإشعارات"
},
{
"slot": "updatefull",
"keys": "F9",
"func": "تنزيل المثبت الكامل",
"where": "نافذة التحديث"
},
{
"slot": "modelget",
"keys": "F7",
"func": "تنزيل النموذج المختار",
"where": "نافذة نماذج التفريغ"
},
{
"slot": "previewrew",
"keys": "Ctrl+Alt+Left",
"func": "تأخير خمس ثوانٍ",
"where": "نافذة المعاينة"
},
{
"slot": "previewfwd",
"keys": "Ctrl+Alt+Right",
"func": "تقديم خمس ثوانٍ",
"where": "نافذة المعاينة"
},
{
"slot": "previewvolup",
"keys": "Ctrl+Alt+Up",
"func": "الصوت أعلى",
"where": "نافذة المعاينة"
},
{
"slot": "previewvoldown",
"keys": "Ctrl+Alt+Down",
"func": "الصوت أقل",
"where": "نافذة المعاينة"
},
{
"slot": "ttstext",
"keys": "F8",
"func": "أدخل النص",
"where": "نافذة الأصوات"
},
{
"slot": "ttsretry",
"keys": "Ctrl+Alt+Y",
"func": "إعادة المحاولة",
"where": "نافذة الأصوات"
},
{
"slot": "chktashkeel",
"keys": "Ctrl+Alt+T",
"func": "تشكيل النص قبل القراءة",
"where": "نافذة الأصوات"
},
]

GROUPS = [
{
"name": "أزرار الشاشة الرئيسية",
"slots": [
"pickfile",
"pickbook",
"linkgo",
"linkcancel"
]
},
{
"name": "أزرار شاشة النتيجة والعملية",
"slots": [
"resultclose",
"listen3",
"save2",
"save3",
"stop"
]
},
{
"name": "نافذة النص",
"slots": [
"dlgclose",
"copytext",
"savetext",
"openlog"
]
},
{
"name": "نافذة الاختصارات",
"slots": [
"shsave",
"shreset",
"dlgclose"
]
},
{
"name": "نوافذة الرسائل والتواصل",
"slots": [
"suggest",
"noticeopen",
"telegram",
"email",
"whatsapp",
"confirmok",
"confirmcancel",
"dlgclose"
]
},
{
"name": "نافذة التحديث والنماذج",
"slots": [
"updatefull",
"modelget",
"confirmok",
"confirmcancel",
"dlgclose"
]
},
{
"name": "نافذة المعاينة",
"slots": [
"preview",
"previewrew",
"previewfwd",
"previewvolup",
"previewvoldown",
"save1",
"dlgclose"
]
},
{
"name": "نوافذة الصيغ والأصوات والتلاوة",
"slots": [
"pickfile",
"pickbook",
"ttstext",
"ttsretry",
"voicesay",
"stopnow",
"confirmok",
"confirmcancel",
"dlgclose"
]
},
{
"name": "قوائم الاختيار",
"slots": [
"srcsel",
"cvfrom",
"cvto"
]
},
{
"name": "البدء والإيقاف",
"slots": [
"start",
"repeat",
"stop",
"stopnow"
]
},
{
"name": "الملفات والمصادر",
"slots": [
"preview",
"srcaudio",
"srcvideo",
"srclink",
"recent",
"modesel",
"srcfolder"
]
},
{
"name": "النطاق",
"slots": [
]
},
{
"name": "اختيار الأداة",
"slots": [
"tool1",
"tool2",
"tool3",
"tool4",
"tool5",
"tool6",
"tool7",
"tool8",
"tool9",
"tool10",
"tool11",
"tool12",
"modetoggle"
]
},
{
"name": "الحفظ والنسخ",
"slots": [
"save1",
"save2",
"save3",
"savetext",
"savefolder",
"outfold",
"copytext",
"report",
"saveas",
"copyreport",
"copylog",
"savedir"
]
},
{
"name": "شاشة النتيجة",
"slots": [
"resultnext",
"resultprev",
"listen1",
"listen2",
"listen3"
]
},
{
"name": "الإعدادات",
"slots": [
"settings",
"main",
"fmt",
"lang",
"savesettings",
"cancelsettings",
"quality",
"speed",
"chk1",
"chk2",
"chk4",
"chk5",
"chk6",
"chk7",
"chk8",
"chktashkeel"
]
},
{
"name": "القوايم والنوافذ",
"slots": [
"menuabout",
"about",
"shortcuts",
"guide",
"whatsnew",
"update",
"devcontact",
"suggest",
"notices",
"telegram",
"email",
"whatsapp",
"voicesay",
"voiceplay",
"voicesave",
"tabs",
"zoom",
"quit"
]
},
{
"name": "رسالة البدء",
"slots": [
"confirmok",
"confirmcancel"
]
}
]

def by_slot():
    return dict((row['slot'], row) for row in DEFAULTS)


def label(slot):
    """الاسم اللي بيظهر في محرر الاختصارات: الوظيفة (المكان)."""
    row = by_slot().get(slot)
    if not row:
        return slot
    return '%s (%s)' % (row['func'], row['where'])


def _path():
    return os.path.join(paths.data_dir(), 'shortcuts.json')


def defaults_map():
    return dict((row['slot'], row['keys']) for row in DEFAULTS)


    # مفاتيح افتراضية اتغيّرت: لو الملف المحفوظ لسه فيه القيمة القديمة، نستخدم الجديدة
CHANGED_DEFAULTS = {
'save3': ('Ctrl+3', 'Ctrl+S'),
}


def load():
    """الاختصارات الحالية: الافتراضي، متغير باللي المستخدم حفظه."""
    out = defaults_map()
    try:
        p = _path()
        if os.path.isfile(p):
            with open(p, encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                for slot, keys in data.items():
                    if slot in out and isinstance(keys, str) and keys.strip():
                        old = CHANGED_DEFAULTS.get(slot)
                        if old and keys.strip() == old[0]:
                        # المستخدم ما غيّرش المفتاح بنفسه، فبناخد الافتراضي الجديد
                            out[slot] = old[1]
                        else:
                            out[slot] = keys.strip()
    except Exception as e:
        logs.catch(e, 'keys.load')
    return out


def save(mapping):
    """حفظ جدول الاختصارات بعد التحقق. بيرجع (ok, reason)."""
    base = defaults_map()
    clean = {}
    for slot, keys in mapping.items():
        if slot not in base:
            continue
        clean[slot] = str(keys).strip()
    try:
        p = _path()
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(clean, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
        return True, ''
    except Exception as e:
        logs.catch(e, 'keys.save')
        return False, str(e)
