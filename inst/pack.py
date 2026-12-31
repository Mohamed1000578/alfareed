# -*- coding: utf-8 -*-
"""تجميع حزم بايثون النقية في أرشيفات لتقليل عدد الملفات، بأمان.

بيختار الحزم اللي كل ملفاتها .py فقط (مفيش بيانات ولا امتدادات ثنائية)،
ويستثني أدوات التثبيت، ويبني <name>.zip ويحذف المجلد ويضيف الأرشيف للمسارات.
"""
import os
import shutil
import sys
import zipfile

PAY = sys.argv[1]
LIST = sys.argv[2] if len(sys.argv) > 2 else ''
SP = os.path.join(PAY, 'python', 'Lib', 'site-packages')
PTH = None
for name in os.listdir(os.path.join(PAY, 'python')):
    if name.endswith('._pth'):
        PTH = os.path.join(PAY, 'python', name)

SKIP = {'setuptools', 'pkg_resources', 'pip', 'wheel', 'distutils-precedence.pth'}
# دي بتفتح ملفات جواها بمسار __file__، فلو اتجمّعت الاستيراد بيكسر
NO_PACK = {'pymss', 'pymss_core', 'huggingface_hub', 'torch', 'numpy', 'scipy',
           'sklearn', 'wx', 'onnxruntime', 'av', 'Crypto', 'numba', 'llvmlite'}
packed = []
skipped = []

for name in sorted(os.listdir(SP)):
    full = os.path.join(SP, name)
    if not os.path.isdir(full) or name.endswith('.dist-info') or name == '__pycache__':
        continue
    if name in SKIP:
        skipped.append((name, 'installer tool'))
        continue
    exts = set()
    for dp, _dn, fn in os.walk(full):
        for f in fn:
            exts.add(os.path.splitext(f)[1].lower())
    # الحزم اللي بتقرا ملفات بياناتها بمسار __file__ وقت التشغيل ممنوعة من التجميع
    if name in NO_PACK:
        skipped.append((name, 'reads own data files'))
        continue
    if exts - {'.py', '.pyc', '.txt', '.md', '.typed'}:
        skipped.append((name, 'has ' + ','.join(sorted(exts - {'.py', '.pyc'}))[:40]))
        continue
    if not exts:
        skipped.append((name, 'empty'))
        continue
    # مجلد بلا أي ملف بايثون مش حزمة (مثال: licensing فيه ملف ملاحظات بس)،
    # وتجميعه بيكسر الفحص لأن استيراده كان فاشلًا من الأصل.
    if '.py' not in exts:
        skipped.append((name, 'no python files'))
        continue
    zpath = os.path.join(SP, name + '.zip')
    try:
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for dp, _dn, fn in os.walk(full):
                for f in fn:
                    p = os.path.join(dp, f)
                    if f.endswith('.pyc'):
                        continue
                    z.write(p, os.path.relpath(p, SP))
        shutil.rmtree(full)
        packed.append(name)
    except Exception as e:
        skipped.append((name, 'error %s' % e))

if PTH and packed:
    txt = open(PTH, encoding='utf-8', errors='replace').read().rstrip('\n')
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    for name in packed:
        entry = 'Lib\\site-packages\\%s.zip' % name
        if entry not in lines:
            lines.append(entry)
    open(PTH, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')

if LIST:
    open(LIST, 'w', encoding='utf-8').write('\n'.join(packed))
print('packed %d packages' % len(packed))
print('  ' + ', '.join(packed))
print('skipped %d' % len(skipped))
for n, why in skipped[:40]:
    print('  %-24s %s' % (n, why))
print()
print('_pth now:')
print(open(PTH, encoding='utf-8', errors='replace').read().strip()[:800] if PTH else '-')
