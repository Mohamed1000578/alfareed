# -*- coding: utf-8 -*-
"""تجربة تقليل عدد الملفات: تجميع مكتبة بايثون القياسية في أرشيف واحد.

يطبع: عدد الملفات لكل منطقة، محتوى ملف المسارات، ثم يبني Lib.zip ويحذف
الملفات اللي اتجمعت، ويجرّب الاستيراد بعد التجميع.
"""
import os
import shutil
import sys
import zipfile

PAY = sys.argv[1]


def count(root):
    n = 0
    b = 0
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            n += 1
            try:
                b += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return n, b


print('=== files by area ===')
for rel in ('python', os.path.join('python', 'Lib'),
            os.path.join('python', 'Lib', 'site-packages'),
            os.path.join('python', 'DLLs'), 'bin', 'models'):
    p = os.path.join(PAY, rel)
    if os.path.isdir(p):
        n, b = count(p)
        print('%-32s %6d files | %8.1f MB' % (rel, n, b / 1048576.0))

print()
print('=== python path config ===')
for name in os.listdir(os.path.join(PAY, 'python')):
    if name.endswith('._pth') or name == 'python311._pth':
        p = os.path.join(PAY, 'python', name)
        print(name, '->', open(p, encoding='utf-8', errors='replace').read().strip()[:300])
