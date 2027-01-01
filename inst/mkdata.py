# -*- coding: utf-8 -*-
"""يبني data.dat: كل ملفات التثبيت في ملف واحد مشفّر.

داخل الملف (بعد الفك): [u32 عدد الملفات] ثم لكل ملف [u16 طول الاسم][الاسم utf8][u64 الحجم]
ثم بيانات الملفات متتابعة.
الملف نفسه: رأس 64 بايت + جدول قطع + قطع مشفرة AES-256-GCM (zstd قبلها).
"""
import hashlib
import os
import struct
import subprocess
import sys

from Crypto.Cipher import AES

MAGIC = b'ALFDATA1'
SECRET = b'alfareed-data-v1|7f3a|q9|inner|w2z|r8|moh|ayed|klf|31|nd|cb|ult'
CHUNK = 4 * 1024 * 1024


def build_payload(src, outp):
    entries = []
    for dp, dn, fn in os.walk(src):
        for f in sorted(fn):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, src).replace('\\', '/')
            entries.append((rel, os.path.getsize(p), p))
    entries.sort()
    with open(outp, 'wb') as o:
        o.write(struct.pack('<I', len(entries)))
        for rel, size, _ in entries:
            b = rel.encode('utf-8')
            o.write(struct.pack('<H', len(b)))
            o.write(b)
            o.write(struct.pack('<Q', size))
        for rel, size, p in entries:
            with open(p, 'rb') as f:
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        break
                    o.write(chunk)
    return len(entries)


def main():
    src, out, zstd, work = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    os.makedirs(work, exist_ok=True)
    pay = os.path.join(work, 'payload.bin')
    zst = os.path.join(work, 'payload.bin.zst')
    n = build_payload(src, pay)
    subprocess.run([zstd, '-19', '-T0', '-q', '-f', pay, '-o', zst], check=True)
    salt = os.urandom(16)
    key = hashlib.sha256(SECRET + salt).digest()
    data = open(zst, 'rb').read()
    chunks = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)]
    table, body = [], []
    off = 0
    for ch in chunks:
        nonce = os.urandom(12)
        c = AES.new(key, AES.MODE_GCM, nonce=nonce, mac_len=16)
        ct, tag = c.encrypt_and_digest(ch)
        blob = ct + tag
        table.append((off, len(blob), nonce))
        body.append(blob)
        off += len(blob)
    head = MAGIC + struct.pack('<IIQ', 1, CHUNK, len(chunks)) + salt
    head += b'\0' * (64 - len(head))
    with open(out, 'wb') as f:
        f.write(head)
        for o, ln, nonce in table:
            f.write(struct.pack('<QQ', o, ln) + nonce)
        for b in body:
            f.write(b)
    print('files packed: %d' % n)
    print('payload %d -> zstd %d -> data.dat %d bytes | chunks %d' % (
        os.path.getsize(pay), len(data), os.path.getsize(out), len(chunks)))
    print('data.dat sha256 %s' % hashlib.sha256(open(out, 'rb').read()).hexdigest())


if __name__ == '__main__':
    main()
