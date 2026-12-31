# -*- coding: utf-8 -*-
"""يبني شجرة اعتماديات الحزم المرفقة ويحدد المستخدم فعليًا والباقي.

بيقرا Requires-Dist من بيانات كل حزمة، ويحسب الإغلاق من الجذور اللي البرنامج
بيستوردها، ويطبع: المستخدم (وحجمه) وغير المستخدم (وحجمه) والإجمالي.
"""
import os
import re
import sys

SP = sys.argv[1]
ROOTS = ['pycryptodome', 'pillow', 'certifi', 'faster-whisper', 'numpy',
         'onnxruntime', 'pymss', 'pypdf', 'pypdfium2', 'torch', 'tqdm',
         'wxpython', 'librosa', 'soundfile', 'ctranslate2', 'av', 'numba',
         'scipy', 'scikit-learn', 'sympy', 'llvmlite']


def norm(n):
    return re.sub(r'[-_.]+', '-', str(n or '')).lower()


def read_meta(d):
    p = os.path.join(d, 'METADATA')
    if not os.path.isfile(p):
        return None, []
    name, deps = '', []
    with open(p, encoding='utf-8', errors='replace') as f:
        for line in f:
            if line.startswith('Name:') and not name:
                name = line.split(':', 1)[1].strip()
            elif line.lower().startswith('requires-dist:'):
                v = line.split(':', 1)[1].strip()
                marker = ''
                if ';' in v:
                    v, marker = v.split(';', 1)
                if 'extra ==' in marker or 'extra==' in marker:
                    continue
                m = re.match(r'([A-Za-z0-9_.\-]+)', v)
                if m:
                    deps.append(norm(m.group(1)))
    return norm(name), deps


def record_size(dist_dir):
    rec = os.path.join(dist_dir, 'RECORD')
    if not os.path.isfile(rec):
        return 0
    total = 0
    base = os.path.dirname(dist_dir)
    with open(rec, encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.rsplit(',', 2)
            if len(parts) != 3:
                continue
            name, _h, size = parts
            try:
                total += int(size)
            except ValueError:
                p = os.path.join(base, name.strip())
                try:
                    total += os.path.getsize(p)
                except OSError:
                    pass
    return total


def dir_size(p):
    t = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                t += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return t


pkgs = {}
for d in sorted(os.listdir(SP)):
    full = os.path.join(SP, d)
    if not os.path.isdir(full) or not d.endswith('.dist-info'):
        continue
    name, deps = read_meta(full)
    if name:
        pkgs[name] = {'deps': deps, 'size': record_size(full)}

top = {}
for d in sorted(os.listdir(SP)):
    full = os.path.join(SP, d)
    if os.path.isdir(full) and not d.endswith('.dist-info'):
        top[d] = dir_size(full)

keep = set()
stack = [norm(r) for r in ROOTS]
while stack:
    n = stack.pop()
    if n in keep:
        continue
    keep.add(n)
    for d in pkgs.get(n, {}).get('deps', []):
        if d not in keep:
            stack.append(d)

print('packages in site-packages: %d' % len(pkgs))
print('roots: %s' % ', '.join(sorted(norm(r) for r in ROOTS)))
print()
print('=== KEPT (needed) ===')
for n in sorted(keep):
    print('  %-28s %8.1f MB' % (n, pkgs.get(n, {}).get('size', 0) / 1048576.0))
print()
print('=== NOT NEEDED (candidates to remove) ===')
gone = 0.0
for n in sorted(set(pkgs) - keep):
    mb = pkgs.get(n, {}).get('size', 0) / 1048576.0
    gone += mb
    print('  %-28s %8.1f MB' % (n, mb))
print()
print('removable dist-info MB: %.1f' % gone)
print()
print('=== top-level dirs in site-packages (size) ===')
for d in sorted(top, key=lambda x: -top[x])[:30]:
    print('  %-30s %8.1f MB' % (d, top[d] / 1048576.0))
