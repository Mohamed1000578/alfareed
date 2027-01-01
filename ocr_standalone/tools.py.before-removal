"""سجل الأدوات: الأسماء والترتيب منقولين من البرنامج القديم (modeIds/modeLabels) بالحرف.

kind بيقول إزاي بتتنفذ:
pymss = نموذج بيمشي على محرك pymss (فصل أو تنضيف)
ffmpeg = عملية ffmpeg (تحويل صيغة أو إزالة صمت)
deepfilter = أداة DeepFilterNet3 المستقلة
mossformer = إزالة التردد (محرك خاص)
whisper = تفريغ صوت إلى نص
tts = تحويل نص إلى كلام
"""
TOOLS = [
{'key': 'fast', 'label': 'فصل الصوت عن الموسيقى', 'kind': 'pymss', 'model': 'leap_voc', 'ready': True},
# فصل التراكات: الأداة رقم ٢ في القائمة، كل آلة لوحدها (htdemucs_6s)
{'key': 'stems6', 'label': 'فصل التراكات', 'kind': 'stems6', 'ready': True},
{'key': 'dereverb', 'label': 'إزالة الصدى', 'kind': 'pymss', 'model': 'dereverb_echo', 'ready': True},
{'key': 'dereverb2', 'label': 'إزالة التردد', 'kind': 'mossformer', 'ready': True},
{'key': 'breath', 'label': 'إزالة الأنفاس', 'kind': 'pymss', 'model': 'breath_db', 'ready': True},
{'key': 'silence', 'label': 'إزالة الصمت', 'kind': 'ffmpeg', 'op': 'silence', 'ready': True},
{'key': 'denoise', 'label': 'إزالة الضجيج', 'kind': 'deepfilter', 'ready': True},
{'key': 'transcribe', 'label': 'تفريغ الصوت إلى نص', 'kind': 'whisper', 'ready': True},
{'key': 'recite', 'label': 'التصحيح الاسترشادي للتلاوة', 'kind': 'recite', 'ready': True},
{'key': 'tts', 'label': 'تحويل النص إلى كلام', 'kind': 'tts', 'ready': True},
{'key': 'convert', 'label': 'تحويل الصيغ', 'kind': 'ffmpeg', 'op': 'convert', 'ready': True},
# ٢.٣.١٩٧: تحويل الكتاب رجع جوّه أداة تحويل النص (اختر الكتاب + أدخل النص)،
# ومش خيار مستقل في الكومبو.
{'key': 'audiobook', 'label': 'تحويل كتاب إلى صوت', 'kind': 'audiobook',
'ready': True, 'combo': False},
# تحويل الكتب المصوّرة إلى نص: محرك Nuqta الدقيق، وتسراكت محرك سريع اختياري
{'key': 'bookocr', 'label': 'تحويل الكتب المصوّرة إلى نص', 'kind': 'bookocr',
'ready': True},
]

# العناصر اللي بتظهر في كومبو «نوع العملية» بالترتيب
COMBO = [t for t in TOOLS if t.get('combo', True)]

BY_KEY = {t['key']: t for t in TOOLS}
READY = [t for t in TOOLS if t.get('ready')]

CONVERT_AUDIO = [
('MP3 — جودة عالية ٣٢٠', 'mp3', ['-c:a', 'libmp3lame', '-b:a', '320k'], []),
('MP3 — جودة متوسطة ١٩٢', 'mp3', ['-c:a', 'libmp3lame', '-b:a', '192k'], []),
('MP3 — جودة أقل ١٢٨', 'mp3', ['-c:a', 'libmp3lame', '-b:a', '128k'], []),
('M4A — AAC جودة عالية ٢٥٦', 'm4a', ['-c:a', 'aac', '-b:a', '256k'], []),
('M4A — AAC جودة متوسطة ١٩٢', 'm4a', ['-c:a', 'aac', '-b:a', '192k'], []),
('M4A — ALAC بدون فقد', 'm4a', ['-c:a', 'alac'], []),
('AAC خام — ١٩٢', 'aac', ['-c:a', 'aac', '-b:a', '192k', '-f', 'adts'], []),
('OPUS — جودة عالية ١٢٨', 'opus', ['-c:a', 'libopus', '-b:a', '128k'], []),
('OPUS — جودة متوسطة ٩٦', 'opus', ['-c:a', 'libopus', '-b:a', '96k'], []),
('FLAC — بدون فقد', 'flac', ['-c:a', 'flac', '-compression_level', '5'], []),
('WAV — بدون ضغط', 'wav', ['-c:a', 'pcm_s16le'], []),
('AIFF — بدون ضغط', 'aiff', ['-c:a', 'pcm_s16be'], []),
('WMA — جودة متوسطة ١٩٢', 'wma', ['-c:a', 'wmav2', '-b:a', '192k'], []),
('OGG — جودة عالية', 'ogg', ['-c:a', 'libvorbis', '-q:a', '6'], []),
('OGG — جودة متوسطة', 'ogg', ['-c:a', 'libvorbis', '-q:a', '4'], []),
]

CONVERT_VIDEO = [
('MP4 — نفس الجودة', 'mp4',
['-c:v', 'libx264', '-crf', '20', '-preset', 'veryfast', '-c:a', 'aac', '-b:a', '192k'],
['-c:v', 'mpeg4', '-q:v', '4', '-c:a', 'aac', '-b:a', '192k']),
('MP4 — جودة أعلى', 'mp4',
['-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-c:a', 'aac', '-b:a', '192k'],
['-c:v', 'mpeg4', '-q:v', '2', '-c:a', 'aac', '-b:a', '192k']),
('MP4 — جودة أقل وحجم أصغر', 'mp4',
['-c:v', 'libx264', '-crf', '26', '-preset', 'veryfast', '-c:a', 'aac', '-b:a', '128k'],
['-c:v', 'mpeg4', '-q:v', '8', '-c:a', 'aac', '-b:a', '128k']),
('MKV — نسخ بدون إعادة ترميز', 'mkv', ['-c', 'copy'], ['-c', 'copy']),
('WEBM — جودة متوسطة', 'webm',
['-c:v', 'libvpx-vp9', '-crf', '32', '-b:v', '0', '-c:a', 'libopus', '-b:a', '128k'],
['-c:v', 'libvpx', '-b:v', '1M', '-c:a', 'libvorbis', '-q:a', '4']),
('WMV — ويندوز ميديا', 'wmv',
['-c:v', 'wmv2', '-b:v', '2M', '-c:a', 'wmav2', '-b:a', '192k'],
['-c:v', 'wmv2', '-b:v', '1M', '-c:a', 'wmav2', '-b:a', '128k']),
('3GP — للموبايل القديم', '3gp',
['-c:v', 'libx264', '-crf', '28', '-preset', 'veryfast', '-vf', 'scale=352:288',
'-c:a', 'aac', '-b:a', '96k', '-ar', '22050', '-ac', '1'],
['-c:v', 'mpeg4', '-q:v', '6', '-vf', 'scale=352:288', '-c:a', 'aac', '-b:a', '96k',
'-ar', '22050', '-ac', '1']),
('MP4 — للموبايل، دقة وصغر', 'mp4',
['-c:v', 'libx264', '-crf', '26', '-preset', 'veryfast', '-vf', 'scale=-2:720',
'-c:a', 'aac', '-b:a', '128k'],
['-c:v', 'mpeg4', '-q:v', '6', '-vf', 'scale=-2:720', '-c:a', 'aac', '-b:a', '128k']),
]


def _target(name, ext, args, alt, kind):
    return {'name': name, 'ext': ext, 'args': args, 'alt': alt, 'kind': kind}


CONVERT_TARGETS = ([_target(n, e, a, al, 'audio') for n, e, a, al in CONVERT_AUDIO] +
[_target(n, e, a, al, 'video') for n, e, a, al in CONVERT_VIDEO])

VIDEO_INPUT_EXT = ('.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v', '.flv', '.ts', '.wmv', '.3gp')


def get(key):
    return BY_KEY.get(key)

