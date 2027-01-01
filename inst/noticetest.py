# -*- coding: utf-8 -*-
"""يتأكد إن إشعار المطور بيتقرا بصوت كامل عند وصوله، بالشكل المطلوب."""
import sys

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

root, bootdir = sys.argv[1], sys.argv[2]
sys.path.insert(0, bootdir)
import alfboot
alfboot.load(root)

from alf import ui

said = []


class Fake:
    def announce(self, text, focus=False):
        said.append(str(text))

    def _inbox_append(self, items):
        pass


res = {'ok': True, 'cursor': 7, 'items': [{'text': 'إشعار تجريبي أول'},
                                          {'text': 'إشعار تجريبي ثانٍ'}]}
ui.MainFrame._got_inbox(Fake(), res)
print('spoken:', said)
if not said:
    print('FAIL: nothing announced')
    raise SystemExit(2)
text = said[-1]
for want in ('إشعار من المطور', 'إشعار تجريبي أول', 'إشعار تجريبي ثانٍ'):
    if want not in text:
        print('FAIL: missing', want)
        raise SystemExit(3)
print('OK: notice text announced in full')
