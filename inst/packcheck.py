# -*- coding: utf-8 -*-
"""يتأكد إن الحزم المجمّعة بتستورد بسرعة، وإن وحدات البرنامج بتفتح."""
import importlib
import sys

MODS = sys.argv[1:] or []
bad = []
for m in MODS:
    try:
        importlib.import_module(m)
        print('OK   ', m)
    except Exception as e:
        bad.append(m)
        print('FAIL ', m, type(e).__name__, str(e)[:120])
print('failed:', bad)
sys.exit(1 if bad else 0)
