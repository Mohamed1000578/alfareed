import importlib.util
import os
import sys


def load(root):
    """يحضّر مستورد الكود المشفّر بتاع النسخة المركّبة، زي ما alfareed.pyw بيعمل."""
    p = os.path.join(root, 'alfareed.pyw')
    sys.argv[0] = p
    spec = importlib.util.spec_from_file_location('alfareed_entry', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._load_blobs()
    m._install()
    return m
