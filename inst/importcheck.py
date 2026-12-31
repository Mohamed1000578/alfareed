# -*- coding: utf-8 -*-
"""يتأكد إن كل الحزم اللي البرنامج والمحركات بيستوردوها بتفتح فعلاً."""
import importlib
import sys

MODS = ["Crypto", "PIL", "certifi", "faster_whisper", "numpy", "onnxruntime",
        "pymss", "pypdf", "pypdfium2", "torch", "tqdm", "wx", "librosa",
        "soundfile", "ctranslate2", "av", "numba", "scipy", "sklearn",
        "sympy", "llvmlite", "tokenizers", "huggingface_hub"]

bad = []
for m in MODS:
    try:
        importlib.import_module(m)
        print("OK   ", m)
    except Exception as e:
        bad.append(m)
        print("FAIL ", m, type(e).__name__, str(e)[:140])
print("failed:", bad)
sys.exit(1 if bad else 0)
