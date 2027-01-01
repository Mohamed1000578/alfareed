# -*- coding: utf-8 -*-
"""يبني حزمة ملفات: كل ملف في الحمولة الجديدة يختلف عن المثبت القديم."""
import hashlib, os, sys, zipfile

def manifest(root):
    m = {}
    for dp, dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace(os.sep, '/')
            h = hashlib.sha256()
            with open(p, 'rb') as fh:
                while True:
                    b = fh.read(1 << 20)
                    if not b: break
                    h.update(b)
            m[rel] = (os.path.getsize(p), h.hexdigest())
    return m

installed, payload, out = sys.argv[1], sys.argv[2], sys.argv[3]
a = manifest(installed); b = manifest(payload)
need = [k for k, v in b.items() if a.get(k) != v]
raw = sum(b[k][0] for k in need)
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as z:
    for k in sorted(need):
        z.write(os.path.join(payload, k), k)
size = os.path.getsize(out)
print('files to send %d | raw %.1f MB | zip %.1f MB' % (len(need), raw / 1e6, size / 1e6))
print('zip sha256', hashlib.sha256(open(out, 'rb').read()).hexdigest())
