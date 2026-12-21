"""逐个切换 TaiShan Net 节点，实测 Gemini 页面的地区判定（Clash Verge 解锁测试同款算法）。

Clash Verge 的 clash-verge-media-unlock/src/gemini.rs：
  GET https://gemini.google.com/  →  body.split_once(',2,1,200,"') 取后 3 个字母
  BLOCKED = CHN RUS BLR CUB IRN PRK SYR HKG MAC
Google 会按出口 IP 在页面里自报国家代码，所以"节点标 JP 但 Google 判 CHN"也照样被锁。

Usage:
    python gemini_probe.py            # 测全部 JP/SG/US 节点，打印地区码，结束后恢复原节点
    python gemini_probe.py --keep     # 停在第一个可用节点，不恢复
"""
import json
import subprocess
import sys
import urllib.parse

import clash_probe as cp

GROUP = "TaiShan Net"
MARKER = ',2,1,200,"'
BLOCKED = {"CHN", "RUS", "BLR", "CUB", "IRN", "PRK", "SYR", "HKG", "MAC"}
TARGETS = ("JP", "SG", "US")


def set_node(group, name):
    body = json.dumps({"name": name}).encode()
    pipe, secret = cp._cfg()
    # 直接拼 PUT 带 body
    req = ("PUT /proxies/%s HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer %s\r\n"
           "Content-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
           % (urllib.parse.quote(group, safe=""), secret, len(body))).encode() + body
    f = open(pipe, "r+b", buffering=0)
    f.write(req)
    buf = f.read(4096)
    f.close()
    return buf.split(b"\r\n", 1)[0].decode("latin1")


def gemini_code():
    try:
        p = subprocess.run(
            ["curl", "-s", "--max-time", "10", "-x", "http://127.0.0.1:7897",
             "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
             "https://gemini.google.com/"],
            capture_output=True, timeout=15)
    except Exception as e:
        return "ERR", str(e)[:40]
    d = p.stdout.decode("utf-8", "replace")
    i = d.find(MARKER)
    if i < 0:
        return "ERR", "marker not found (len=%d)" % len(d)
    code = d[i + len(MARKER):i + len(MARKER) + 3]
    return code, ""


def main():
    keep = "--keep" in sys.argv
    proxies = cp.get_proxies()
    grp = proxies.get(GROUP)
    if not grp:
        raise SystemExit("找不到分组 %s" % GROUP)
    orig = grp.get("now")
    all_nodes = grp.get("all", [])
    cands = [n for n in all_nodes if cp.region(n) in TARGETS]
    print("原节点: %s   候选: %d" % (orig, len(cands)))
    results = []
    best = None
    try:
        for n in cands:
            st = set_node(GROUP, n)
            code, err = gemini_code()
            ok = code != "ERR" and code not in BLOCKED and len(code) == 3 and code.isalpha()
            results.append((n, code, ok))
            print("  %-38s -> %-4s %s %s" % (n, code, "OK" if ok else "BLOCK/ERR", err))
            if ok and best is None:
                best = n
                if keep:
                    break
    finally:
        if best and keep:
            set_node(GROUP, best)
            print("已停在: %s" % best)
        elif orig:
            set_node(GROUP, orig)
            print("已恢复原节点: %s" % orig)
    oks = [n for n, c, ok in results if ok]
    print("\n可用(非封锁地区) %d / %d" % (len(oks), len(results)))
    for n in oks:
        print("  " + n)


if __name__ == "__main__":
    main()
