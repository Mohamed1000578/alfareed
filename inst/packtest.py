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


SP = os.path.join(PAY, 'python', 'Lib', 'site-packages')
print()
print('=== site-packages: files by extension ===')
ext = {}
extb = {}
for dp, _dn, fn in os.walk(SP):
    for f in fn:
        e = os.path.splitext(f)[1].lower() or '(none)'
        ext[e] = ext.get(e, 0) + 1
        try:
            extb[e] = extb.get(e, 0) + os.path.getsize(os.path.join(dp, f))
        except OSError:
            pass
for e, n in sorted(ext.items(), key=lambda x: -x[1])[:15]:
    print('  %-10s %6d files | %8.1f MB' % (e, n, extb.get(e, 0) / 1048576.0))

print()
print('=== site-packages: top packages by file count ===')
per = {}
for name in os.listdir(SP):
    full = os.path.join(SP, name)
    if os.path.isdir(full):
        n, b = count(full)
        per[name] = (n, b)
for name, (n, b) in sorted(per.items(), key=lambda x: -x[1][0])[:12]:
    print('  %-24s %6d files | %8.1f MB' % (name, n, b / 1048576.0))

print()
print('=== non-runtime candidates ===')
cand = {'include': 0, 'lib_static': 0, 'pyi': 0, 'pdb': 0, 'docs': 0}
for dp, _dn, fn in os.walk(SP):
    for f in fn:
        low = f.lower()
        full = os.path.join(dp, f)
        try:
            sz = os.path.getsize(full)
        except OSError:
            sz = 0
        if '\\include\\' in full.lower() or '/include/' in full.lower():
            cand['include'] += 1
        elif low.endswith(('.lib', '.a')):
            cand['lib_static'] += 1
        elif low.endswith('.pyi'):
            cand['pyi'] += 1
        elif low.endswith('.pdb'):
            cand['pdb'] += 1
        elif low.endswith(('.h', '.hpp')):
            cand['docs'] += 1
print('  include-tree files: %d | .lib/.a: %d | .pyi: %d | .pdb: %d | .h/.hpp: %d'
      % (cand['include'], cand['lib_static'], cand['pyi'], cand['pdb'], cand['docs']))
