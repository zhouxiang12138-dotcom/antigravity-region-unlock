"""Antigravity Windows x64 language_server.exe 四处补丁（2.37 / 2.38 / 2.39 通用）。

定位不依赖硬编码偏移：先用 pclntab 拿函数入口，再在函数体内按指令特征定位。
用法:
    python patch_win.py <language_server.exe> [--write] [--restore]
"""
import bisect
import os
import shutil
import struct
import sys

from go_loc import Binary, load_funcs

TEXT2FILE = None  # (text_va, text_off)


def setup(b):
    global TEXT2FILE
    name, va, vs, fo, fs = b.sections[0]
    assert name == ".text", name
    TEXT2FILE = (va, fo)


def foff(entryoff):
    va, fo = TEXT2FILE
    return fo + entryoff


def rva(foff_):
    va, fo = TEXT2FILE
    return va + (foff_ - fo)


def find_func(info, suffix):
    hits = [(eo, nm) for eo, nm in info["funcs"]
            if nm.endswith("." + suffix) and "deferwrap" not in nm]
    if len(hits) != 1:
        raise SystemExit("%s 命中 %d 个，无法唯一定位" % (suffix, len(hits)))
    return hits[0]


def func_space(info, entryoff):
    """当前函数到下一个函数入口之间的字节数（作为搜索上界，避免越界误命中）。"""
    ents = sorted(eo for eo, _ in info["funcs"])
    i = bisect.bisect_right(ents, entryoff) - 1
    if i + 1 < len(ents):
        return ents[i + 1] - entryoff
    return 0x1000


def locate(b, info):
    res = {}
    eo, nm = find_func(info, "markAICodeLocationBlocked")
    res["B"] = foff(eo)

    eo, nm = find_func(info, "isAICodeLocationBlocked")
    res["A"] = foff(eo)

    # 先判是否已经是补丁状态：已打过再跑会命中这里，而不是报"序言不符"这种误导信息
    if b.data[res["A"]:res["A"] + 4] == bytes.fromhex("31c0c390") or \
       b.data[res["B"]:res["B"] + 4] == bytes.fromhex("c3909090"):
        raise SystemExit("该文件已处于补丁状态（A 或 B 已是跳转/ret 字节），无需重复写入。\n"
                         "要还原原版：python patch_win.py \"<exe>\" --restore")

    assert b.data[res["B"]:res["B"] + 4] == bytes.fromhex("493b6610"), "B 入口序言不符"
    assert b.data[res["A"]:res["A"] + 4] == bytes.fromhex("493b6610"), "A 入口序言不符"
    body = b.data[res["A"]:res["A"] + 0x1400]
    # 字段偏移随版本漂移：2.37/2.38 = 0x189，2.39 = 0x199
    if not any(sig in body for sig in (bytes.fromhex("0fb68189010000"),
                                       bytes.fromhex("0fb68199010000"))):
        raise SystemExit("A 缺少 [rcx+0x189/0x199] 读取，字段偏移可能又变了")

    eo, nm = find_func(info, "observeAICodeHTTPRejection")
    start = foff(eo)
    cend = min(start + 0x1800, start + func_space(info, eo))
    target = rva(res["B"])
    d = b.data
    hits = []
    i = start
    while i < cend:
        if d[i] == 0xE8:
            rel = struct.unpack_from("<i", d, i + 1)[0]
            if rva(i) + 5 + rel == target and d[i + 5:i + 9] == bytes.fromhex("31c0c9c3"):
                hits.append(i)
        i += 1
    if len(hits) != 1:
        raise SystemExit("C 点命中 %d 个" % len(hits))
    res["C"] = hits[0]

    eo, nm = find_func(info, "ValidateAndOnboardAccount")
    start = foff(eo)
    end = start + func_space(info, eo)
    d = b.data
    # 语义锚点随版本变：2.39 判 checkFreeTierEligibility 返回值，旧版直接判 GetValidationUrl
    call_off = None
    for anchor in ("checkFreeTierEligibility", "(*IneligibleTier).GetValidationUrl"):
        try:
            a_eo, _ = find_func(info, anchor)
        except SystemExit:
            continue
        a_rva = rva(foff(a_eo))
        calls = []
        for i in range(start, end - 5):
            if d[i] == 0xE8:
                rel = struct.unpack_from("<i", d, i + 1)[0]
                if rva(i) + 5 + rel == a_rva:
                    calls.append(i)
        if len(calls) == 1:
            call_off = calls[0]
            break
        print("  [D] 锚 %s 命中 %d 个，换下一个" % (anchor, len(calls)))
    if call_off is None:
        raise SystemExit("D 点锚（checkFreeTierEligibility / GetValidationUrl 调用）无法唯一定位")
    # 锚点调用之后第一处 `test rax,rax; jne rel32` 就是"不合格即提前返回"的自锁
    sig = bytes.fromhex("4885c00f85")
    hits = []
    for k in range(call_off, min(call_off + 0x500, end - 5)):
        if d[k:k + 5] == sig:
            hits.append(k)
    if len(hits) != 1:
        raise SystemExit("D 点命中 %d 个" % len(hits))
    res["D"] = hits[0] + 3          # 跳过 48 85 c0，只改 6 字节 jne
    res["D_old"] = bytes(d[res["D"]:res["D"] + 6])
    return res


PATCHES = [
    ("A", bytes.fromhex("493b6610"), bytes.fromhex("31c0c390"), "isAICodeLocationBlocked 恒 false"),
    ("B", bytes.fromhex("493b6610"), bytes.fromhex("c3909090"), "markAICodeLocationBlocked 空转"),
    ("C", bytes.fromhex("e8"), None, "去掉 call mark（5 字节 NOP）"),
    ("D", bytes.fromhex("0f85f0000000"), bytes.fromhex("660f1f440000"), "onboarding 忽略 ineligible"),
]


def pe_checksum(data):
    """标准 PE32+ 校验和；写回 CheckSum 字段。"""
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    opt = e_lfanew + 24
    csum_off = opt + 0x40
    struct.pack_into("<I", data, csum_off, 0)
    total = 0
    n = len(data)
    for i in range(0, n - 1, 2):
        total += struct.unpack_from("<H", data, i)[0]
        total = (total & 0xFFFF) + (total >> 16)
    if n % 2:
        total += data[-1]
        total = (total & 0xFFFF) + (total >> 16)
    total = (total & 0xFFFF) + (total >> 16)
    struct.pack_into("<I", data, csum_off, (total + n) & 0xFFFFFFFF)
    return csum_off


def main():
    path = sys.argv[1]

    # 还原不走 locate：打完补丁后 A/B 已改，locate 会判"非原版"，还原必须最先处理
    if "--restore" in sys.argv:
        src = path + ".orig"
        if not os.path.exists(src):
            raise SystemExit("找不到备份 %s\n没有备份时只能用安装包覆盖重装该文件。" % src)
        shutil.copy2(src, path)
        print("已还原自 " + src)
        return

    b = Binary(path)
    setup(b)
    info = load_funcs(b)
    r = locate(b, info)
    print("定位结果（文件偏移）:")
    for k in "ABCD":
        print("  %s  0x%x" % (k, r[k]))

    data = bytearray(b.data)
    plan = []
    for key, old, new, label in PATCHES:
        off = r[key]
        cur = bytes(data[off:off + len(old)])
        if key == "C":
            assert cur == b"\xe8", "C 点不是 call"
            plan.append((off, bytes(data[off:off + 5]), bytes.fromhex("0f1f440000"), label))
        elif key == "D":
            old = r["D_old"]
            assert cur == old, "%s 原字节不符: %s" % (key, cur.hex())
            assert old[:2] == bytes.fromhex("0f85"), "D 点不是 jne"
            plan.append((off, old, bytes.fromhex("660f1f440000"), label))
        else:
            assert cur == old, "%s 原字节不符: %s" % (key, cur.hex())
            plan.append((off, old, new, label))

    if "--write" not in sys.argv:
        for off, old, new, label in plan:
            print("  %-6s 0x%-9x %s -> %s   %s" % ("", off, old.hex(), new.hex(), label))
        return

    bak = path + ".orig"
    if not os.path.exists(bak):
        shutil.copy2(path, bak)
        print("备份 ->", bak)
    for off, old, new, label in plan:
        data[off:off + len(new)] = new
    pe_checksum(data)
    open(path, "wb").write(data)
    print("已写入 %d 字节改动，PE 校验和已刷新" % sum(len(n) for _, _, n, _ in plan))


if __name__ == "__main__":
    main()
