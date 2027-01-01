#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patch_linux.py — Antigravity 区域解锁补丁 · Linux / CachyOS 版

对应 Windows 版 patch_win.py（language_server 4 点）+ patch_agy.py（agy 1 点），
目标是 Linux 发行包里的 ELF x86-64 二进制：

  language_server   <安装目录>/resources/bin/language_server    （4 点）
  agy               ~/.gemini/bin/agy 等                        （1 点）

定位原理与 Windows 版一致：解析 Go pclntab（0xFFFFFFF1 魔数）还原函数名 →
函数体内按指令特征定位；agy 用锚字符串 `Account ineligible: %s` 的唯一
RIP 相对引用 + 回溯 0F 84 条件跳转。ELF 不需要重算校验和。

用法：
  python3 patch_linux.py --find                       # 探测本机安装路径
  python3 patch_linux.py <language_server 路径>       # 干跑，只定位不改
  python3 patch_linux.py <language_server 路径> --write
  python3 patch_linux.py <language_server 路径> --restore [备份路径]
  python3 patch_linux.py <agy 路径> [--write|--restore]

依赖：Python 3.8+，仅标准库。写 /opt 等系统目录需要 sudo。
"""

import bisect
import glob
import hashlib
import os
import struct
import sys
from pathlib import Path

# ---------------------------------------------------------------- 锚点与字节

LS_A = ".isAICodeLocationBlocked"
LS_B = ".markAICodeLocationBlocked"
LS_C = ".observeAICodeHTTPRejection"
LS_D = ".ValidateAndOnboardAccount"
LS_D_CALL = ".checkFreeTierEligibility"
LS_D_CALL_FB = ".(*IneligibleTier).GetValidationUrl"

AGY_ANCHOR = b"Account ineligible: %s"

OLD_PROLOG = bytes.fromhex("493b6610")          # Go 序言 cmp rsp,[r14+0x10]
NEW_A = bytes.fromhex("31c0c390")               # xor eax,eax; ret; nop
NEW_B = bytes.fromhex("c3909090")               # ret; nop*3
NEW_C = bytes.fromhex("0f1f440000")             # 5 字节 NOP
NEW_D = bytes.fromhex("660f1f440000")           # 6 字节 NOP
C_TAIL = bytes.fromhex("31c0c9c3")              # call mark 之后的函数尾（消歧）
TEST_RAX_JNE = bytes.fromhex("4885c00f85")      # test rax,rax; jne rel32


def die(msg):
    raise SystemExit(msg)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- ELF / PE 容器

class Container:
    """统一 vaddr <-> 文件偏移映射。ELF 用 PT_LOAD，PE 用节表（便于在 Windows 上交叉验证）。"""

    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            die("文件不存在: %s" % self.path)
        self.data = bytearray(self.path.read_bytes())
        self.loads = []    # (vaddr, file_off, size)
        self.execs = []    # (file_off_start, file_off_end, vaddr_start) 可执行区间
        self.elf_text_addr = None
        head = bytes(self.data[:4])
        if head == b"MZ":
            self._pe()
        elif head == b"\x7fELF":
            self._elf()
        else:
            die("不是 ELF / PE 文件: %s" % self.path)
        if not self.loads:
            die("没有可加载段")

    def _elf(self):
        d = self.data
        if d[4] != 2:
            die("仅支持 64 位 ELF")
        if struct.unpack_from("<H", d, 18)[0] != 0x3E:
            die("仅支持 x86-64 ELF")
        phoff = struct.unpack_from("<Q", d, 0x20)[0]
        phes, phnum = struct.unpack_from("<HH", d, 0x36)
        for i in range(phnum):
            o = phoff + i * phes
            ptype, flags = struct.unpack_from("<II", d, o)
            if ptype != 1:          # PT_LOAD
                continue
            poff, pva = struct.unpack_from("<QQ", d, o + 8)
            pfsz = struct.unpack_from("<Q", d, o + 32)[0]
            if pfsz:
                self.loads.append((pva, poff, pfsz))
                if flags & 0x1:     # PF_X
                    self.execs.append((poff, poff + pfsz, pva))
        # 解析节头取 .text 节地址（pclntab 的 textStart 在 ELF PIE 上为 0，需靠 .text 对齐）
        shoff = struct.unpack_from("<Q", d, 0x28)[0]
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x3A)
        if shoff and shnum and shoff + shnum * shentsize <= len(d):
            stro = shoff + shstrndx * shentsize
            if stro + 0x20 <= len(d):
                shstr_off = struct.unpack_from("<Q", d, stro + 0x18)[0]
                for i in range(shnum):
                    o = shoff + i * shentsize
                    noff = struct.unpack_from("<I", d, o)[0]
                    end = d.find(b"\x00", shstr_off + noff)
                    if end < 0:
                        continue
                    if bytes(d[shstr_off + noff:end]) == b".text":
                        self.elf_text_addr = struct.unpack_from("<Q", d, o + 0x10)[0]
                        break

    def _pe(self):
        d = self.data
        pe = struct.unpack_from("<I", d, 0x3C)[0]
        ibase = struct.unpack_from("<Q", d, pe + 24 + 24)[0]
        nsec = struct.unpack_from("<H", d, pe + 6)[0]
        optsz = struct.unpack_from("<H", d, pe + 20)[0]
        sec = pe + 24 + optsz
        for i in range(nsec):
            o = sec + i * 40
            vsz, va, rsz, ro = struct.unpack_from("<IIII", d, o + 8)
            ch = struct.unpack_from("<I", d, o + 36)[0]
            if rsz:
                self.loads.append((ibase + va, ro, rsz))
                if ch & 0x20000000:     # IMAGE_SCN_MEM_EXECUTE
                    self.execs.append((ro, ro + rsz, ibase + va))

    def v2o(self, v):
        for va, off, sz in self.loads:
            if va <= v < va + sz:
                return off + (v - va)
        return None

    def o2v(self, o):
        for va, off, sz in self.loads:
            if off <= o < off + sz:
                return va + (o - off)
        return None


# ---------------------------------------------------------------- Go pclntab

def find_pclntab(d):
    """扫 0xFFFFFFF1 魔数，返回 (base, header dict)。"""
    magic = struct.pack("<I", 0xFFFFFFF1)
    cands = []
    i = d.find(magic)
    while i >= 0:
        cands.append(i)
        i = d.find(magic, i + 1)
    for base in cands:
        if base + 72 > len(d):
            continue
        if d[base + 4] or d[base + 5]:
            continue
        minlc, ptr = d[base + 6], d[base + 7]
        if ptr != 8 or minlc not in (1, 2, 4):
            continue
        (nfunc, _nfiles, text_start, funcname_off, _cu_off,
         _filetab_off, _pctab_off, pcln_off) = struct.unpack_from("<8Q", d, base + 8)
        if not (1000 <= nfunc <= 5_000_000):
            continue
        if max(funcname_off, pcln_off) >= len(d) - base:
            continue
        return base, {"nfunc": nfunc, "textStart": text_start,
                      "funcname": funcname_off, "pcln": pcln_off}
    die("找不到 Go pclntab（go1.20+ 魔数 0xFFFFFFF1）；若为 go1.18/1.19 构建请反馈")


def load_funcs(b):
    """还原 entryoff -> 函数名。返回 (base, header, funcs, sorted_entryoffs)。"""
    d = b.data
    base, h = find_pclntab(d)
    tab = base + h["pcln"]
    n = h["nfunc"]
    if tab + (n + 1) * 8 > len(d):
        die("pclntab functab 越界")
    # funcoff 基准自检：相对 functab 表头或相对 pclntab 起始，取解析成功率高的
    best, best_ok = None, -1
    for fb in (tab, base):
        ok = 0
        for k in range(min(n, 400)):
            try:
                funcoff = struct.unpack_from("<I", d, tab + k * 8 + 4)[0]
            except struct.error:
                break
            p = fb + funcoff
            if p + 8 > len(d):
                continue
            nameoff = struct.unpack_from("<i", d, p + 4)[0]
            s = base + h["funcname"] + nameoff
            if s <= 0 or s >= len(d):
                continue
            e = d.find(b"\x00", s)
            if e < 0 or e - s > 300 or e - s < 2:
                continue
            try:
                if d[s:e].decode("ascii").isprintable():
                    ok += 1
            except UnicodeDecodeError:
                pass
        if ok > best_ok:
            best, best_ok = fb, ok
    if best_ok < min(n, 400) * 0.8:
        die("pclntab 函数名解析失败（成功率 %d/%d）" % (best_ok, min(n, 400)))

    funcs, ok_total = {}, 0
    for k in range(n):
        entryoff, funcoff = struct.unpack_from("<II", d, tab + k * 8)
        p = best + funcoff
        if p + 8 > len(d):
            continue
        nameoff = struct.unpack_from("<i", d, p + 4)[0]
        s = base + h["funcname"] + nameoff
        if s <= 0 or s >= len(d):
            continue
        e = d.find(b"\x00", s)
        if e < 0 or e - s > 300:
            continue
        try:
            name = d[s:e].decode("ascii")
        except UnicodeDecodeError:
            continue
        if not name:
            continue
        ok_total += 1
        funcs.setdefault(entryoff, name)
    if ok_total < n * 0.8:
        die("pclntab 解析异常：nfunc=%d 成功=%d" % (n, ok_total))
    return base, h, funcs, sorted(funcs)


def exec_cap(b, vaddr):
    for va, off, sz in b.loads:
        if va <= vaddr < va + sz:
            return va + sz
    return None


def body_range(b, eos, text_start, entryoff):
    i = bisect.bisect_left(eos, entryoff)
    if i >= len(eos) or eos[i] != entryoff:
        die("入口 0x%x 不在 functab 中" % entryoff)
    start = text_start + eos[i]
    end = text_start + eos[i + 1] if i + 1 < len(eos) else exec_cap(b, start)
    if end is None:
        die("函数体结束位置无法确定")
    so, eo = b.v2o(start), b.v2o(end - 1)
    if so is None or eo is None:
        die("函数体无法映射到文件偏移（0x%x-0x%x）" % (start, end))
    return so, eo + 1


def call_target(d, i, b):
    """E8 rel32 的目标 vaddr。"""
    rel = struct.unpack_from("<i", d, i + 1)[0]
    v = b.o2v(i)
    if v is None:
        return None
    return v + 5 + rel


# ---------------------------------------------------------------- language_server

def blocked_field(d, s, e):
    """从 B 体内唯一的 `mov byte [reg+disp32],1`（C6 /0 mod=10 imm8==1）反推标志位偏移。"""
    hits = set()
    for i in range(s, e - 7):
        if d[i] == 0xC6 and (d[i + 1] & 0xF8) == 0x80 and d[i + 6] == 0x01:
            disp = struct.unpack_from("<i", d, i + 2)[0]
            if 0x80 <= disp <= 0x2000:
                hits.add(disp)
    if len(hits) != 1:
        die("B 体内 `mov byte [reg+disp32],1` 命中 %d 个，反推不出标志位偏移" % len(hits))
    return hits.pop()


def text_base(b, h):
    """函数 vaddr 基准。ELF 上 textStart 是真实链接地址；
    个别 PE 构建写 0（entryoff 相对 .text 段），此时回退到第一个可执行段 vaddr。"""
    if h["textStart"]:
        return h["textStart"]
    for _o0, _o1, va in b.execs:
        return va
    die("textStart=0 且没有可执行段")


def locate_ls(b):
    d = b.data
    base, h, funcs, eos = load_funcs(b)
    text_start = text_base(b, h)

    def find1(suffix):
        eos_hit = [k for k, n in funcs.items() if n.endswith(suffix)]
        if len(eos_hit) != 1:
            die("函数 %s 命中 %d 个（需要唯一）" % (suffix, len(eos_hit)))
        return eos_hit[0]

    a_eo = find1(LS_A)
    b_eo = find1(LS_B)

    # ELF PIE：pclntab 里 textStart 常为 0，而 runtime.text 不在 .text 节最开头
    # （前面是 glibc 的 _start 桩，本版 0x80 字节）。用 A/B 两个函数的 Go 序言自动对齐真实基准。
    if not h["textStart"] and b.elf_text_addr is not None:
        sec = b.elf_text_addr
        for delta in range(0, 0x4000):
            off = b.v2o(sec + delta + a_eo)
            if off is None or off + 4 > len(d):
                continue
            if bytes(d[off:off + 4]) not in (OLD_PROLOG, NEW_A):
                continue
            offb = b.v2o(sec + delta + b_eo)
            if offb is not None and bytes(d[offb:offb + 4]) in (OLD_PROLOG, NEW_B):
                text_start = sec + delta
                break

    a_s, a_e = body_range(b, eos, text_start, a_eo)
    b_s, b_e = body_range(b, eos, text_start, b_eo)

    cur_a = bytes(d[a_s:a_s + 4])
    cur_b = bytes(d[b_s:b_s + 4])
    if cur_a == NEW_A or cur_b == NEW_B:
        print("该文件已处于补丁状态（A=%s B=%s），无需重复写入。"
              % (cur_a.hex(), cur_b.hex()))
        return None

    if cur_a != OLD_PROLOG:
        die("A 入口序言不符: %s（期望 %s）——函数结构变了" % (cur_a.hex(), OLD_PROLOG.hex()))
    if cur_b != OLD_PROLOG:
        die("B 入口序言不符: %s（期望 %s）" % (cur_b.hex(), OLD_PROLOG.hex()))

    res = {"A": a_s, "B": b_s,
           "A_old": cur_a, "B_old": cur_b}

    fd = blocked_field(d, b_s, b_e)
    print("  标志位偏移 = [obj+0x%x]" % fd)
    if not any(d[i] == 0x0F and d[i + 1] == 0xB6 and (d[i + 2] & 0xF8) == 0x80
               and struct.unpack_from("<i", d, i + 3)[0] == fd
               for i in range(a_s, a_e - 7)):
        die("A 体内找不到 [rcx+0x%x] 的读取，字段偏移或函数结构变了" % fd)

    # C：observeAICodeHTTPRejection 体内 call mark（目标 = B 入口）
    c_eo = find1(LS_C)
    c_s, c_e = body_range(b, eos, text_start, c_eo)
    b_va = text_start + b_eo
    calls = [i for i in range(c_s, c_e - 5)
             if d[i] == 0xE8 and call_target(d, i, b) == b_va]
    if len(calls) != 1:
        flt = [i for i in calls if bytes(d[i + 5:i + 9]) == C_TAIL]
        if len(flt) == 1:
            calls = flt
        else:
            die("C 点（%s 内 call mark）命中 %d 个" % (LS_C, len(calls)))
    res["C"] = calls[0]
    res["C_old"] = bytes(d[calls[0]:calls[0] + 5])

    # D：ValidateAndOnboardAccount 内 call checkFreeTierEligibility（回退 GetValidationUrl）
    d_eo = find1(LS_D)
    d_s, d_e = body_range(b, eos, text_start, d_eo)
    callee = None
    for suffix in (LS_D_CALL, LS_D_CALL_FB):
        try:
            callee = text_start + find1(suffix)
            break
        except SystemExit:
            continue
    d_point = None
    if callee is not None:
        cs = [i for i in range(d_s, d_e - 5)
              if d[i] == 0xE8 and call_target(d, i, b) == callee]
        if len(cs) == 1:
            k = d.find(TEST_RAX_JNE, cs[0], d_e - 6)
            if k >= 0:
                d_point = k + 3
    if d_point is None:
        hits = [k for k in range(d_s, d_e - 6)
                if bytes(d[k:k + 5]) == TEST_RAX_JNE]
        if len(hits) != 1:
            die("D 点锚（%s / %s 调用）无法唯一定位，整函数兜底也命中 %d 个"
                % (LS_D_CALL, LS_D_CALL_FB, len(hits)))
        d_point = hits[0] + 3
    res["D"] = d_point
    res["D_old"] = bytes(d[d_point:d_point + 6])

    if not bytes(res["D_old"]).startswith(b"\x0f\x85"):
        die("D 点原字节不是 0F 85 rel32: %s" % res["D_old"].hex())
    return res


# ---------------------------------------------------------------- agy

def locate_agy(b):
    d = b.data
    pos = []
    i = d.find(AGY_ANCHOR)
    while i >= 0:
        pos.append(i)
        i = d.find(AGY_ANCHOR, i + 1)
    if len(pos) != 1:
        die("锚字符串 %r 命中 %d 个" % (AGY_ANCHOR.decode(), len(pos)))
    sva = b.o2v(pos[0])
    if sva is None:
        die("锚字符串不在可加载段内")

    xrefs = []
    for o0, o1, _va in b.execs:
        for k in range(o0, o1 - 7):
            if d[k] in (0x48, 0x4C) and d[k + 1] == 0x8D and (d[k + 2] & 0xC7) == 0x05:
                rel = struct.unpack_from("<i", d, k + 3)[0]
                if b.o2v(k) + 7 + rel == sva:
                    xrefs.append(k)
    if len(xrefs) != 1:
        die("锚字符串 xref 命中 %d 个" % len(xrefs))
    x = xrefs[0]

    branch = orig_rel = None
    patched = False
    lo = x - 0x140
    for k in range(x - 1, lo, -1):
        if k < 0:
            break
        if d[k] == 0x0F and d[k + 1] == 0x84:
            branch = k
            orig_rel = struct.unpack_from("<i", d, k + 2)[0]
            break
        if d[k] == 0xE9 and d[k + 5] == 0x90:
            branch = k
            orig_rel = struct.unpack_from("<i", d, k + 1)[0] - 1
            patched = True
            break
    if branch is None:
        die("锚点前未找到 0F 84 rel32 条件跳转")
    return {"branch": branch, "orig_rel": orig_rel,
            "patched": patched, "xref": x, "anchor": pos[0]}


# ---------------------------------------------------------------- 写入 / 回滚

def backup_for(path):
    orig = path.with_name(path.name + ".orig")
    if orig.exists() and orig.stat().st_size != path.stat().st_size:
        orig = path.with_name("%s.%d.orig" % (path.name, path.stat().st_size))
    return orig


def do_write(b, edits):
    path, d = b.path, b.data
    for off, old, _new in edits:
        cur = bytes(d[off:off + len(old)])
        if cur != old:
            die("偏移 0x%x 当前字节不符: %s（期望原字节 %s）——文件可能已被改动"
                % (off, cur.hex(), old.hex()))
    for off, _old, new in edits:
        d[off:off + len(new)] = new
    orig = backup_for(path)
    orig.write_bytes(bytes(path.read_bytes()))
    try:
        path.write_bytes(bytes(d))
    except PermissionError:
        die("写入被拒绝（%s 只读或属 root）。用 sudo 运行，并确认 Antigravity 已退出。" % path)
    except OSError as e:
        die("写入失败（%s）。若报 Text file busy，先退出 Antigravity: pkill -f language_server" % e)
    print("备份 -> %s" % orig)
    print("已写入 %d 处改动" % len(edits))
    print("补丁后 sha256  %s" % sha256(path.read_bytes()))


def do_restore(path, backup=None):
    orig = Path(backup) if backup else path.with_name(path.name + ".orig")
    if not orig.exists():
        cands = sorted(path.parent.glob(path.name + ".*.orig"))
        if cands:
            die("找不到 %s；同目录有版本化备份：%s"
                % (orig, ", ".join(c.name for c in cands)))
        die("找不到备份 %s" % orig)
    data = orig.read_bytes()
    try:
        path.write_bytes(data)
    except PermissionError:
        die("写入被拒绝。用 sudo 运行，并确认 Antigravity 已退出。")
    except OSError as e:
        die("写入失败（%s）。若报 Text file busy，先退出 Antigravity。" % e)
    print("已还原自 %s" % orig)
    print("还原后 sha256  %s" % sha256(data))


# ---------------------------------------------------------------- 主流程

def ls_edits(res):
    return [
        (res["A"], res["A_old"], NEW_A),
        (res["B"], res["B_old"], NEW_B),
        (res["C"], res["C_old"], NEW_C),
        (res["D"], res["D_old"], NEW_D),
    ]


def agy_edit(loc):
    rel = loc["orig_rel"] + 1
    new = b"\xe9" + struct.pack("<i", rel) + b"\x90"
    old = b"\x0f\x84" + struct.pack("<i", loc["orig_rel"])
    return [(loc["branch"], old, new)]


def show_ls(res):
    names = {"A": "isAICodeLocationBlocked 恒 false",
             "B": "markAICodeLocationBlocked 空转",
             "C": "去掉 call mark（5 字节 NOP）",
             "D": "onboarding 忽略 ineligible（6 字节 NOP）"}
    print("定位结果（文件偏移）:")
    for k in ("A", "B", "C", "D"):
        print("  %s  0x%-9x %s -> %s   %s"
              % (k, res[k], res[k + "_old"].hex(),
                 dict(A=NEW_A, B=NEW_B, C=NEW_C, D=NEW_D)[k].hex(), names[k]))


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if argv[0] == "--find":
        find_installs()
        return
    path = Path(argv[0])
    action = argv[1] if len(argv) > 1 else ""
    if action not in ("", "--write", "--restore"):
        die("未知参数: %s\n" % action + __doc__)
    if action == "--restore":
        do_restore(path, argv[2] if len(argv) > 2 else None)
        return

    b = Container(path)
    print("文件大小   %d" % len(b.data))
    print("sha256     %s" % sha256(b.data[:0] or path.read_bytes()))

    name = path.name.lower()
    mode = None
    if "agy" in name:
        mode = "agy"
    elif "language" in name:
        mode = "ls"
    if mode is None:
        try:
            locate_ls(b)
            mode = "ls"
        except SystemExit:
            mode = "agy"

    if mode == "ls":
        res = locate_ls(b)
        if res is None:
            return
        show_ls(res)
        if action == "--write":
            do_write(b, ls_edits(res))
    else:
        loc = locate_agy(b)
        tag = "已补丁" if loc["patched"] else "原版 0f84 rel32=0x%x" % loc["orig_rel"]
        print("锚字符串   file 0x%x" % loc["anchor"])
        print("xref       file 0x%x" % loc["xref"])
        print("跳转点     file 0x%x  %s" % (loc["branch"], tag))
        if loc["patched"]:
            if action == "--write":
                print("该文件已处于补丁状态，无需重复写入。")
            return
        print("改动       0f84%08x -> e9%08x90"
              % (loc["orig_rel"] & 0xFFFFFFFF, (loc["orig_rel"] + 1) & 0xFFFFFFFF))
        if action == "--write":
            do_write(b, agy_edit(loc))


def find_installs():
    home = Path.home()
    print("== language_server ==")
    pats = [
        str(home / "antigravity*/resources/bin/language_server"),
        str(home / "Antigravity*/resources/bin/language_server"),
        str(home / "Applications/antigravity*/resources/bin/language_server"),
        str(home / "Applications/Antigravity*/resources/bin/language_server"),
        str(home / "Downloads/antigravity*/resources/bin/language_server"),
        str(home / "Downloads/Antigravity*/resources/bin/language_server"),
        str(home / "下载/Antigravity*/resources/bin/language_server"),
        str(home / ".local/opt/antigravity*/resources/bin/language_server"),
        "/opt/antigravity*/resources/bin/language_server",
        "/usr/share/antigravity*/resources/bin/language_server",
        "/usr/local/share/antigravity*/resources/bin/language_server",
        "/opt/Antigravity*/resources/bin/language_server",
    ]
    found = False
    for p in pats:
        for f in sorted(glob.glob(p)):
            print("  %s  (%d B)" % (f, os.path.getsize(f)))
            found = True
    if not found:
        print("  （未找到；tar.gz 解压后把路径直接传给本脚本）")
    print("== agy CLI ==")
    found = False
    for p in [
        str(home / ".gemini/bin/agy"),
        str(home / ".antigravity/bin/agy"),
        str(home / ".local/share/antigravity/agy/bin/agy"),
        str(home / ".local/share/agy/bin/agy"),
        str(home / ".cache/antigravity/agy/bin/agy"),
        "/usr/local/bin/agy",
        "/usr/bin/agy",
    ]:
        if os.path.isfile(p):
            print("  %s  (%d B)" % (p, os.path.getsize(p)))
            found = True
    if not found:
        print("  （未找到；`which agy` 确认后把路径直接传给本脚本）")
    print("\n用法示例：")
    print("  python3 patch_linux.py <language_server 路径>            # 干跑")
    print("  sudo python3 patch_linux.py <language_server 路径> --write")
    print("  python3 patch_linux.py <agy 路径> --write")


if __name__ == "__main__":
    main()
