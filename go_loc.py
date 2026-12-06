"""Go PE/ELF 通用：解析 pclntab -> 函数名到文件偏移映射。

用法: python go_loc.py <binary> [函数名过滤正则]
"""
import json
import re
import struct
import sys


class Binary:
    def __init__(self, path):
        self.path = path
        self.data = d = open(path, "rb").read()
        self.is_pe = d[:2] == b"MZ"
        self.sections = []  # (name, vaddr, vsize, foff, fsize)
        self.image_base = 0
        if self.is_pe:
            self._parse_pe()

    def _parse_pe(self):
        d = self.data
        e_lfanew = struct.unpack_from("<I", d, 0x3C)[0]
        assert d[e_lfanew:e_lfanew + 4] == b"PE\0\0", "not PE"
        coff = e_lfanew + 4
        nsec = struct.unpack_from("<H", d, coff + 2)[0]
        opt_size = struct.unpack_from("<H", d, coff + 16)[0]
        opt = coff + 20
        magic = struct.unpack_from("<H", d, opt)[0]
        if magic == 0x20B:
            self.image_base = struct.unpack_from("<Q", d, opt + 24)[0]
        else:
            self.image_base = struct.unpack_from("<I", d, opt + 28)[0]
        self.image_size = struct.unpack_from("<I", d, opt + 56)[0]
        so = opt + opt_size
        for i in range(nsec):
            o = so + i * 40
            name = d[o:o + 8].rstrip(b"\0").decode("latin-1")
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", d, o + 8)
            self.sections.append((name, vaddr, vsize, rawptr, rawsize))

    def off2rva(self, off):
        if not self.is_pe:
            return off
        for name, va, vs, fo, fs in self.sections:
            if fs and fo <= off < fo + min(fs, vs if vs else fs) + 0x1000:
                if fo <= off < fo + fs:
                    return va + (off - fo)
        raise ValueError("off 0x%x 不在任何节内" % off)

    def rva2off(self, rva):
        if not self.is_pe:
            return rva
        for name, va, vs, fo, fs in self.sections:
            if va <= rva < va + max(vs, fs):
                return fo + (rva - va)
        raise ValueError("rva 0x%x 不在任何节内" % rva)

    def va2off(self, va):
        return self.rva2off(va - self.image_base) if self.is_pe else va


def find_pclntab(b):
    d = b.data
    i = 0
    while True:
        i = d.find(b"\xf1\xff\xff\xff\x00\x00", i)
        if i < 0:
            return None
        if i + 72 <= len(d):
            ptr = d[i + 7]
            nfunc = struct.unpack_from("<Q", d, i + 8)[0]
            if ptr == 8 and 1000 < nfunc < 4_000_000:
                return i
        i += 1


def load_funcs(b):
    at = find_pclntab(b)
    if at is None:
        raise SystemExit("pclntab 未找到")
    d = b.data
    nfunc = struct.unpack_from("<Q", d, at + 8)[0]
    text_start = struct.unpack_from("<Q", d, at + 24)[0]
    funcname_off, cu_off, filetab_off, pctab_off, pcln_off = struct.unpack_from("<QQQQQ", d, at + 32)
    pcln = at + pcln_off
    names = at + funcname_off
    out = []
    for k in range(nfunc):
        e = pcln + k * 8
        if e + 8 > len(d):
            break
        entryoff, funcoff = struct.unpack_from("<II", d, e)
        if entryoff == 0xFFFFFFFF:
            break
        fo = pcln + funcoff
        if fo + 8 > len(d):
            continue
        nameoff = struct.unpack_from("<i", d, fo + 4)[0]
        p = names + nameoff
        if not (0 <= nameoff and p < len(d) - 2):
            continue
        end = d.find(b"\0", p, min(p + 300, len(d)))
        if end < 0:
            continue
        nm = d[p:end].decode("utf-8", "replace")
        if not nm:
            continue
        out.append((entryoff, nm))
    return dict(at=at, nfunc=nfunc, text_start=text_start, funcs=out,
                pcln=pcln, funcname=names)


def main():
    path = sys.argv[1]
    pat = sys.argv[2] if len(sys.argv) > 2 else None
    b = Binary(path)
    info = load_funcs(b)
    print("pclntab @0x%x nfunc=%d textStart=0x%x imageBase=0x%x" %
          (info["at"], info["nfunc"], info["text_start"], b.image_base))
    if b.is_pe:
        print("sections:", [(n, hex(va), hex(fo), hex(fs)) for n, va, vs, fo, fs in b.sections[:6]])
    rx = re.compile(pat, re.I) if pat else None
    for off, nm in info["funcs"]:
        if rx and rx.search(nm):
            try:
                fpos = b.va2off(info["text_start"] + off) if b.is_pe else info["text_start"] + off
            except ValueError:
                fpos = -1
            print("  entry+0x%-9x file=0x%-10x %s" % (off, fpos, nm))


if __name__ == "__main__":
    main()
