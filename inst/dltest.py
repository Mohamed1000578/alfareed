# -*- coding: utf-8 -*-
"""قياس فك الضغط وحده: zlib و lzma و zstd على نفس حمولة المثبت.

بيضغط مجلد الحمولة بكل طريقة، ويفكّه، ويطبع: الحجم المضغوط، زمن الفك،
والسرعة بالميجا في الثانية، ونصيب الفك من زمن التثبيت المقاس.
"""
import io
import os
import shutil
import sys
import tarfile
import time

SRC = sys.argv[1]
WORK = sys.argv[2]
INSTALL_SECONDS = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0

os.makedirs(WORK, exist_ok=True)
tar_path = os.path.join(WORK, 'payload.tar')
if not os.path.isfile(tar_path):
    t0 = time.time()
    with tarfile.open(tar_path, 'w') as tf:
        tf.add(SRC, arcname='payload')
    print('tar built in %.1f s' % (time.time() - t0))
raw_size = os.path.getsize(tar_path)
print('payload tar bytes: %d (%.1f MB)' % (raw_size, raw_size / 1048576.0))
print('install seconds measured: %.1f' % INSTALL_SECONDS)
print()

results = []


def bench(name, comp, decomp):
    out = os.path.join(WORK, 'p.' + name)
    t0 = time.time()
    comp(out)
    csize = os.path.getsize(out)
    ct = time.time() - t0
    t0 = time.time()
    total = decomp(out)
    dt = time.time() - t0
    results.append((name, csize, ct, dt, total))
    print('%-6s | compressed %7.1f MB | compress %6.1f s | decompress %6.2f s | %6.0f MB/s out'
          % (name, csize / 1048576.0, ct, dt, (total / 1048576.0) / max(0.001, dt)))


def zlib_comp(path):
    import zlib
    with open(tar_path, 'rb') as f, open(path, 'wb') as o:
        c = zlib.compressobj(9)
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            o.write(c.compress(b))
        o.write(c.flush())


def zlib_dec(path):
    import zlib
    n = 0
    with open(path, 'rb') as f:
        d = zlib.decompressobj()
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            n += len(d.decompress(b))
        n += len(d.flush())
    return n


def lzma_comp(path):
    import lzma
    with open(tar_path, 'rb') as f, lzma.open(path, 'wb', preset=6) as o:
        shutil.copyfileobj(f, o, 1 << 20)


def lzma_dec(path):
    import lzma
    n = 0
    with lzma.open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            n += len(b)
    return n


def zstd_comp(level):
    import zstandard as zstd
    c = zstd.ZstdCompressor(level=level)
    with open(tar_path, 'rb') as f, open(os.path.join(WORK, 'p.zstd%d' % level), 'wb') as o:
        c.copy_stream(f, o)


def zstd_dec(level):
    import zstandard as zstd
    d = zstd.ZstdDecompressor()
    n = 0
    with open(os.path.join(WORK, 'p.zstd%d' % level), 'rb') as f:
        r = d.stream_reader(f)
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            n += len(b)
    return n


bench('zlib', zlib_comp, zlib_dec)
bench('lzma', lzma_comp, lzma_dec)
try:
    import zstandard  # noqa: F401
    for lvl in (3, 19):
        bench('zstd%d' % lvl, lambda p, l=lvl: zstd_comp(l), lambda p, l=lvl: zstd_dec(l))
except Exception as e:
    print('zstd unavailable:', e)

print()
print('=== share of the measured install time ===')
for name, csize, ct, dt, total in results:
    share = (100.0 * dt / INSTALL_SECONDS) if INSTALL_SECONDS else 0.0
    print('%-6s decompress %.2f s = %.0f%% of %.1f s install' % (name, dt, share, INSTALL_SECONDS))
