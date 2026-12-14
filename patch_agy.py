"""Antigravity CLI（agy.exe）地区资格检查补丁。

背景：agy.exe 独立于 language_server.exe，自己调 cloudcode-pa 的 loadCodeAssist，
服务端对不合资格账号返回 ineligibleTiers，客户端随即报
    Eligibility check failed: Your current account is not eligible for Antigravity,
    because it is not currently available in your location.
    并把本次会话判死（agy 的所有子命令、hub 的用量刷新都跟着失败）。

补丁只改一处 6 字节条件跳转：把 ineligible 分支前的 `je 成功路径` 升级为
`jmp 成功路径`，使 loadCodeAssist 返回的 ineligibleTiers 被忽略。

定位不写死偏移：靠 "Account ineligible: %s" 这条日志字符串的唯一 xref 锚定函数体。

用法:
    python patch_agy.py <agy.exe>                      # 干跑，只打印
    python patch_agy.py <agy.exe> --write              # 写入（自动备份 .orig）
    python patch_agy.py <agy.exe> --restore            # 从 .orig 还原
    python patch_agy.py <agy.exe> --restore <备份文件>  # 指定备份还原
"""
import hashlib
import os
import shutil
import struct
import sys

ANCHOR = b"Account ineligible: %s"


def sections(data):
    e = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, e + 6)[0]
    optsz = struct.unpack_from("<H", data, e + 20)[0]
    base = struct.unpack_from("<Q", data, e + 24 + 24)[0]
    out = []
    p = e + 24 + optsz
    for _ in range(nsec):
        name = data[p:p + 8].rstrip(b"\x00").decode("latin1")
        vsz, va, rsz, ptr = struct.unpack_from("<IIII", data, p + 8)
        out.append((name, va, vsz, ptr, rsz))
        p += 40
    return base, out


def va2off(secs, base, va):
    rva = va - base
    for _n, sva, vsz, ptr, rsz in secs:
        if sva <= rva < sva + max(vsz, rsz):
            off = ptr + (rva - sva)
            if 0 <= off < 1 << 31:
                return off
    return None


def off2va(secs, base, off):
    for _n, sva, vsz, ptr, rsz in secs:
        if ptr <= off < ptr + max(vsz, rsz):
            return base + sva + (off - ptr)
    return None


def find_anchor(data, secs, base):
    i = data.find(ANCHOR)
    if i < 0:
        raise SystemExit("找不到锚字符串 %r" % ANCHOR)
    if data.find(ANCHOR, i + 1) >= 0:
        raise SystemExit("锚字符串不唯一，版本结构变了")
    sva = off2va(secs, base, i)
    return i, sva


def find_xref(data, secs, base, target_va):
    """扫 .text 里的 lea reg,[rip+disp32] 找到指向 target_va 的指令。"""
    text = next(s for s in secs if s[0] == ".text")
    _n, sva, vsz, ptr, rsz = text
    end = min(ptr + rsz, len(data))
    hits = []
    i = ptr
    while i < end - 8:
        b0 = data[i]
        if (b0 == 0x48 or b0 == 0x4C) and data[i + 1] == 0x8D and (data[i + 2] & 0xC7) == 0x05:
            rel = struct.unpack_from("<i", data, i + 3)[0]
            src = base + sva + (i - ptr)
            if src + 7 + rel == target_va:
                hits.append(i)
        i += 1
    if len(hits) != 1:
        raise SystemExit("锚字符串 xref 命中 %d 个，无法唯一定位" % len(hits))
    return hits[0]


def find_branch(data, secs, base, anchor_off):
    """在锚点之前 0x140 字节内取最后一个 `0F 84 rel32`（je 成功路径）。"""
    lo = max(0, anchor_off - 0x140)
    hits = []
    i = lo
    while i < anchor_off - 6:
        if data[i] == 0x0F and data[i + 1] == 0x84:
            rel = struct.unpack_from("<i", data, i + 2)[0]
            hits.append((i, rel))
        i += 1
    if not hits:
        # 已是补丁形态：e9 rel32 90（6 字节）
        for j in range(anchor_off - 7, lo - 1, -1):
            if data[j] == 0xE9 and data[j + 5] == 0x90:
                rel = struct.unpack_from("<i", data, j + 1)[0]
                return j, rel - 1, True
        raise SystemExit("锚点前未找到 `0F 84 rel32`，结构可能变了")
    off, rel = hits[-1]
    return off, rel, False


def pe_checksum(data):
    e = struct.unpack_from("<I", data, 0x3C)[0]
    cso = e + 24 + 0x40
    struct.pack_into("<I", data, cso, 0)
    total = 0
    n = len(data)
    for i in range(0, n - 1, 2):
        total += struct.unpack_from("<H", data, i)[0]
        total = (total & 0xFFFF) + (total >> 16)
    if n % 2:
        total += data[-1]
        total = (total & 0xFFFF) + (total >> 16)
    total = (total & 0xFFFF) + (total >> 16)
    struct.pack_into("<I", data, cso, (total + n) & 0xFFFFFFFF)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    path = sys.argv[1]

    if "--restore" in sys.argv:
        # 允许 `--restore <备份文件>`，不传则用默认 .orig
        extra = [a for a in sys.argv[2:] if not a.startswith("--")]
        src = extra[0] if extra else path + ".orig"
        if not os.path.exists(src):
            cand = sorted(
                (f for f in os.listdir(os.path.dirname(path) or ".")
                 if f.startswith(os.path.basename(path) + ".") and f.endswith(".orig")),
            )
            raise SystemExit("找不到备份 %s%s" % (src, "" if not cand else "；同目录可用备份：" + ", ".join(cand)))
        shutil.copy2(src, path)
        print("已还原自 %s（%d 字节）" % (src, os.path.getsize(src)))
        return

    data = bytearray(open(path, "rb").read())
    base, secs = sections(data)
    a_off, a_va = find_anchor(data, secs, base)
    x_off = find_xref(data, secs, base, a_va)
    off, rel, patched = find_branch(data, secs, base, x_off)

    print("文件大小   %d" % len(data))
    print("sha256     %s" % hashlib.sha256(data).hexdigest())
    print("ImageBase  0x%x" % base)
    print("锚字符串   file 0x%x  va 0x%x" % (a_off, a_va))
    print("xref       file 0x%x" % x_off)
    print("跳转点     file 0x%x  %s" % (off, "已补丁" if patched else "原版 0f84 rel32=0x%x" % rel))

    if patched and "--write" not in sys.argv:
        print("该文件已处于补丁状态，无需重复写入。")
        return

    new = b"\xe9" + struct.pack("<i", rel + 1) + b"\x90"
    print("改动       %s -> %s" % (data[off:off + 6].hex(), new.hex()))

    if "--write" not in sys.argv:
        return

    bak = path + ".orig"
    if os.path.exists(bak) and os.path.getsize(bak) != len(data):
        # 旧备份属于别的构建（agy 自动更新过），另存一份当前版本，避免回滚到错版本
        bak = "%s.%d.orig" % (path, len(data))
        print("检测到旧版本备份，改用 %s" % bak)
    if not os.path.exists(bak):
        open(bak, "wb").write(bytes(data))
        print("备份 -> %s（%d 字节）" % (bak, len(data)))
    data[off:off + 6] = new
    pe_checksum(data)
    open(path, "wb").write(bytes(data))
    print("已写入 6 字节改动，PE 校验和 0x%08X 已刷新" % struct.unpack_from("<I", data, struct.unpack_from("<I", data, 0x3C)[0] + 24 + 0x40)[0])
    print("新 sha256  %s" % hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
