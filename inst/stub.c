/* data.dat extractor: AES-256-GCM chunks + zstd stream + simple index.
   Usage: stub.exe <data.dat> <dest-dir>
   zstd.dll must sit next to the exe. */
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <bcrypt.h>
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "zstd.h"

#pragma comment(lib, "bcrypt.lib")

#define MAGIC "ALFDATA1"
static const unsigned char SECRET[] =
    "alfareed-data-v1|7f3a|q9|inner|w2z|r8|moh|ayed|klf|31|nd|cb|ult";

static char g_dest[MAX_PATH * 2];
static wchar_t g_destw[MAX_PATH * 2];
static HANDLE g_out = INVALID_HANDLE_VALUE;
static unsigned long long g_left;
static unsigned long long g_count;
static int g_state; /* 0 count, 1 namelen, 2 name, 3 size, 4 data */
static unsigned char g_acc[1080];
static unsigned g_need, g_got;
static char g_name[1024];
static unsigned g_namelen;
static unsigned long long g_total_files, g_total_bytes;
static double g_write_s, g_unpack_s;
static LARGE_INTEGER g_freq;
static double now_s(void) {
    LARGE_INTEGER t; QueryPerformanceCounter(&t);
    return (double)t.QuadPart / (double)g_freq.QuadPart;
}

static FILE *g_prog;
static FILE *g_log;
static void logf_(const char *fmt, ...) {
    va_list ap;
    if (!g_log) g_log = fopen("stub.log", "w");
    if (!g_log) return;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fprintf(g_log, "\n");
    fflush(g_log);
}

static void progress(void) {
    if (!g_prog) return;
    unsigned pct = 0;
    char num[8], ar[16];
    int nn, n = 0;
    if (g_count) pct = (unsigned)((g_total_files * 100ULL) / g_count);
    if (pct > 100) pct = 100;
    /* السطر الأول رقم للفحص، والتاني نص عربي جاهز للعرض: ٤٥٪ */
    nn = _snprintf(num, sizeof num, "%u", pct);
    for (int i = 0; i < nn; ++i) {
        ar[n++] = (char)0xD9;
        ar[n++] = (char)(0xA0 + (num[i] - '0'));
    }
    ar[n++] = (char)0xD9;
    ar[n++] = (char)0xAA;
    ar[n] = 0;
    _fseeki64(g_prog, 0, SEEK_SET);
    fprintf(g_prog, "%u\n%s\n", pct, ar);
    fflush(g_prog);
}

static void die(const char *m) {
    if (g_prog) { _fseeki64(g_prog, 0, SEEK_SET); fprintf(g_prog, "-1\n"); fflush(g_prog); }
    logf_("FATAL %s (winerr %lu)", m, GetLastError());
    fprintf(stderr, "stub: %s (err %lu)\n", m, GetLastError());
    ExitProcess(2);
}

static void mkdirs(const wchar_t *rel) {
    wchar_t buf[MAX_PATH * 2];
    if (!rel || !*rel) {
        CreateDirectoryW(g_destw, NULL);
        return;
    }
    _snwprintf(buf, MAX_PATH * 2, L"%s\\%s", g_destw, rel);
    buf[MAX_PATH * 2 - 1] = 0;
    for (wchar_t *p = buf + wcslen(g_destw) + 1; *p; ++p) {
        if (*p == L'/' || *p == L'\\') {
            wchar_t save = *p;
            *p = 0;
            CreateDirectoryW(buf, NULL);
            *p = save;
        }
    }
    CreateDirectoryW(buf, NULL);
}

static void open_file(const char *rel) {
    wchar_t wrel[MAX_PATH * 2];
    wchar_t wpath[MAX_PATH * 2];
    wchar_t wdir[MAX_PATH * 2];
    if (!MultiByteToWideChar(CP_UTF8, 0, rel, -1, wrel, MAX_PATH * 2)) die("utf8 name");
    size_t base = wcslen(g_destw);
    _snwprintf(wpath, MAX_PATH * 2, L"%s\\%s", g_destw, wrel);
    wpath[MAX_PATH * 2 - 1] = 0;
    for (wchar_t *q = wpath + base; *q; ++q) if (*q == L'/') *q = L'\\';
    wdir[0] = 0;
    if (wcslen(wpath) > base + 1) {
        wcscpy(wdir, wpath + base + 1);
        wchar_t *slash = wcsrchr(wdir, L'\\');
        if (slash) *slash = 0; else wdir[0] = 0;
    }
    mkdirs(wdir);
    g_out = CreateFileW(wpath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (g_out == INVALID_HANDLE_VALUE) {
        char u8[MAX_PATH * 4];
        WideCharToMultiByte(CP_UTF8, 0, wpath, -1, u8, sizeof(u8), NULL, NULL);
        logf_("CreateFileW failed winerr=%lu path=[%s]", GetLastError(), u8);
        fprintf(stderr, "stub: cannot create %s (winerr %lu)\n", u8, GetLastError());
        /* أي فشل لازم يسيب -1 في ملف التقدم، وإلا المثبت يفضل مستني */
        die("create file");
    }
    if (g_total_files < 3) logf_("entry %llu name=[%s] size=%llu", g_total_files, rel, g_left);
}

static void feed(const unsigned char *p, size_t n) {
    while (n) {
        if (g_state == 4) {
            size_t take = (size_t)(n < g_left ? n : g_left);
            if (take) {
                double _t0 = now_s();
                DWORD wrote = 0;
                if (!WriteFile(g_out, p, (DWORD)take, &wrote, NULL) || wrote != (DWORD)take) die("write");
                g_write_s += now_s() - _t0;
            }
            g_left -= take;
            p += take;
            n -= take;
            g_total_bytes += take;
            if (g_left == 0) {
                CloseHandle(g_out);
                g_out = INVALID_HANDLE_VALUE;
                g_state = 1;
                g_need = 2;
                g_got = 0;
            }
            continue;
        }
        size_t take = g_need - g_got;
        if (take > n) take = n;
        memcpy(g_acc + g_got, p, take);
        g_got += (unsigned)take;
        p += take;
        n -= take;
        if (g_got < g_need) continue;
        if (g_state == 0) {
            g_count = g_acc[0] | (g_acc[1] << 8) | ((unsigned long long)g_acc[2] << 16) |
                      ((unsigned long long)g_acc[3] << 24);
            g_state = 1;
            g_need = 2;
        } else if (g_state == 1) {
            g_namelen = g_acc[0] | (g_acc[1] << 8);
            if (g_namelen == 0 || g_namelen >= sizeof(g_name)) die("bad name length");
            g_state = 2;
            g_need = g_namelen;
        } else if (g_state == 2) {
            memcpy(g_name, g_acc, g_namelen);
            g_name[g_namelen] = 0;
            g_state = 3;
            g_need = 8;
        } else if (g_state == 3) {
            g_left = 0;
            for (int i = 7; i >= 0; --i) g_left = (g_left << 8) | g_acc[i];
            open_file(g_name);
            g_total_files++;
            if ((g_total_files & 31) == 0) progress();
            g_state = 4;
            if (g_left == 0) {
                CloseHandle(g_out);
                g_out = INVALID_HANDLE_VALUE;
                g_state = 1;
            }
            g_need = 2;
        }
        g_got = 0;
    }
}

static void sha256(const unsigned char *a, size_t alen, const unsigned char *b, size_t blen,
                   unsigned char out[32]) {
    BCRYPT_ALG_HANDLE h = NULL;
    BCRYPT_HASH_HANDLE hh = NULL;
    DWORD cb = 0, got = 0;
    unsigned char *obj = (unsigned char *)malloc(cb ? cb : 1024);
    if (BCryptOpenAlgorithmProvider(&h, BCRYPT_SHA256_ALGORITHM, NULL, 0) < 0) die("sha open");
    if (BCryptGetProperty(h, BCRYPT_OBJECT_LENGTH, (PUCHAR)&cb, sizeof(cb), &got, 0) < 0) die("sha prop");
    obj = (unsigned char *)realloc(obj, cb);
    if (!obj) die("sha oom");
    if (BCryptCreateHash(h, &hh, obj, cb, NULL, 0, 0) < 0) die("sha create");
    BCryptHashData(hh, (PUCHAR)a, (ULONG)alen, 0);
    BCryptHashData(hh, (PUCHAR)b, (ULONG)blen, 0);
    BCryptFinishHash(hh, out, 32, 0);
    BCryptDestroyHash(hh);
    BCryptCloseAlgorithmProvider(h, 0);
    free(obj);
}

int wmain(int argc, wchar_t **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: stub <data.dat> <dest>\n");
        return 1;
    }
    wcscpy(g_destw, argv[2]);
    WideCharToMultiByte(CP_UTF8, 0, argv[2], -1, g_dest, sizeof(g_dest), NULL, NULL);
    logf_("start: dest=%s", g_dest);
    if (!CreateDirectoryW(g_destw, NULL)) {
        logf_("dest mkdir failed winerr=%lu (183 = already exists)", GetLastError());
    } else {
        logf_("dest created");
    }
    DWORD attrs = GetFileAttributesW(g_destw);
    logf_("dest attrs=0x%lx (0xFFFFFFFF = missing, 0x10 = dir)", attrs);
    {
        wchar_t pp[MAX_PATH * 2];
        _snwprintf(pp, MAX_PATH * 2, L"%s\\alfprog.txt", g_destw);
        pp[MAX_PATH * 2 - 1] = 0;
        g_prog = _wfopen(pp, L"wb");
    }

    FILE *f = _wfopen(argv[1], L"rb");
    if (!f) die("cannot open payload exe");
    _fseeki64(f, 0, SEEK_END);
    long long fsz = _ftelli64(f);
    if (fsz < 24) die("payload exe too small");
    _fseeki64(f, fsz - 24, SEEK_SET);
    unsigned char foot[24];
    if (fread(foot, 1, 24, f) != 24) die("short footer");
    if (memcmp(foot, "ALFPAY1", 8) != 0) die("no payload in exe");
    unsigned long long poff = *(unsigned long long *)(foot + 8);
    unsigned long long plen = *(unsigned long long *)(foot + 16);
    if (poff + plen > (unsigned long long)fsz) die("payload out of range");
    logf_("payload off=%llu len=%llu exe=%lld", poff, plen, fsz);
    _fseeki64(f, (long long)poff, SEEK_SET);
    unsigned char head[64];
    if (fread(head, 1, 64, f) != 64) die("short header");
    if (memcmp(head, MAGIC, 8) != 0) die("bad magic");
    logf_("header ok");
    unsigned chunk = *(unsigned *)(head + 12);
    unsigned long long nchunks = *(unsigned long long *)(head + 16);
    unsigned char salt[16];
    memcpy(salt, head + 24, 16);

    unsigned char key[32];
    sha256(SECRET, sizeof(SECRET) - 1, salt, 16, key);
    logf_("chunks=%llu chunk=%u", nchunks, chunk);

    struct { unsigned long long off, len; unsigned char nonce[12]; } *tab;
    tab = (void *)malloc((size_t)nchunks * sizeof(*tab));
    if (!tab) die("oom");
    for (unsigned long long i = 0; i < nchunks; ++i) {
        unsigned char rec[28];
        if (fread(rec, 1, 28, f) != 28) die("short table");
        tab[i].off = *(unsigned long long *)(rec);
        tab[i].len = *(unsigned long long *)(rec + 8);
        memcpy(tab[i].nonce, rec + 16, 12);
    }
    long base = ftell(f);

    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_KEY_HANDLE kh = NULL;
    DWORD cb = 0, got = 0;
    unsigned char *objbuf = NULL;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_AES_ALGORITHM, NULL, 0) < 0) die("aes open");
    if (BCryptSetProperty(alg, BCRYPT_CHAINING_MODE, (PUCHAR)BCRYPT_CHAIN_MODE_GCM,
                          sizeof(BCRYPT_CHAIN_MODE_GCM), 0) < 0) die("aes gcm");
    if (BCryptGetProperty(alg, BCRYPT_OBJECT_LENGTH, (PUCHAR)&cb, sizeof(cb), &got, 0) < 0) die("aes prop");
    objbuf = (unsigned char *)malloc(cb);
    if (!objbuf) die("aes oom");
    if (BCryptGenerateSymmetricKey(alg, &kh, objbuf, cb, key, 32, 0) < 0) die("aes key");

    ZSTD_DStream *z = ZSTD_createDStream();
    unsigned char *inbuf = (unsigned char *)malloc(chunk + 64);
    unsigned char *outbuf = (unsigned char *)malloc(1 << 20);
    if (!inbuf || !outbuf) die("oom");
    g_state = 0;
    g_need = 4;
    g_got = 0;

    LARGE_INTEGER fq, t0, t1;
    QueryPerformanceFrequency(&fq);
    g_freq = fq;
    QueryPerformanceCounter(&t0);
    for (unsigned long long i = 0; i < nchunks; ++i) {
        if (i == 0 || i + 1 == nchunks) logf_("chunk %llu", i);
        fseek(f, base + (long)tab[i].off, SEEK_SET);
        size_t clen = (size_t)tab[i].len;
        if (fread(inbuf, 1, clen, f) != clen) die("short chunk");
        unsigned char tag[16];
        memcpy(tag, inbuf + clen - 16, 16);
        BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO ai;
        BCRYPT_INIT_AUTH_MODE_INFO(ai);
        ai.pbNonce = tab[i].nonce;
        ai.cbNonce = 12;
        ai.pbTag = tag;
        ai.cbTag = 16;
        ULONG done = 0;
        NTSTATUS st = BCryptDecrypt(kh, inbuf, (ULONG)(clen - 16), &ai, NULL, 0, inbuf, (ULONG)(clen - 16), &done, 0);
        if (st < 0) die("aes decrypt");
        ZSTD_inBuffer inst;
        inst.src = inbuf;
        inst.size = done;
        inst.pos = 0;
        while (inst.pos < inst.size) {
            ZSTD_outBuffer outst;
            outst.dst = outbuf;
            outst.size = 1 << 20;
            outst.pos = 0;
            double _u0 = now_s();
            size_t r = ZSTD_decompressStream(z, &outst, &inst);
            g_unpack_s += now_s() - _u0;
            if (ZSTD_isError(r)) die("zstd");
            if (outst.pos) feed(outbuf, outst.pos);
            if (inst.pos == 0 && outst.pos == 0) break;
        }
    }
    g_total_files = g_count;
    progress();
    if (g_prog) { fclose(g_prog); g_prog = NULL; }
    QueryPerformanceCounter(&t1);
    double secs = (double)(t1.QuadPart - t0.QuadPart) / (double)fq.QuadPart;
    fclose(f);
    logf_("done files=%llu bytes=%llu extract_s=%.2f unpack_s=%.2f write_s=%.2f",
          g_total_files, g_total_bytes, secs, g_unpack_s, g_write_s);
    printf("extract %.2f s\n", secs);
    printf("extracted %llu files, %llu bytes\n", g_total_files, g_total_bytes);
    return 0;
}
