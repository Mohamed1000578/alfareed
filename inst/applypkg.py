# -*- coding: utf-8 -*-
"""يطبق حزمة الملفات بكود البرنامج نفسه (alf.codeupdate.apply_package)."""
import hashlib, os, sys
root, zipp, bootdir = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, bootdir)
import alfboot
alfboot.load(root)
from alf import codeupdate
info = {'sha256': hashlib.sha256(open(zipp, 'rb').read()).hexdigest(),
        'size': os.path.getsize(zipp), 'files': {}}
ok, why = codeupdate.apply_package(zipp, info)
print('apply ok:', ok, '| why:', why)
raise SystemExit(0 if ok else 2)
