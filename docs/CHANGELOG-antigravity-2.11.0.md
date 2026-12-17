# Antigravity 2.11.0 变更说明（2026-12-15 更新）

- 目标：`%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe`
- 文件大小：239,346,328 B（上一版 2.40.0 为 230,495,896 B，+8,850,432 B）
- 安装包 `app.asar` 内版本号：`2.11.0`（版本号体系改为 2.11.0，接在 2.40.0 之后）

## 1. 定位结果（`patch_win.py` 干跑，四点全部唯一定位）

```
  标志位偏移 = [obj+0x1b9]
定位结果（文件偏移）:
  A  0x236e660
  B  0x236e0e0
  C  0x236ded4
  D  0x2460c43
         0x236e660   493b6610 -> 31c0c390   isAICodeLocationBlocked 恒 false
         0x236e0e0   493b6610 -> c3909090   markAICodeLocationBlocked 空转
         0x236ded4   e807020000 -> 0f1f440000   去掉 call mark（5 字节 NOP）
         0x2460c43   0f85b8010000 -> 660f1f440000   onboarding 忽略 ineligible
```

| 点 | 文件偏移 | 原字节 | 新字节 |
|---|---|---|---|
| A | `0x236E660` | `49 3B 66 10` | `31 C0 C3 90` |
| B | `0x236E0E0` | `49 3B 66 10` | `C3 90 90 90` |
| C | `0x236DED4` | `E8 07 02 00 00` | `0F 1F 44 00 00` |
| D | `0x2460C43` | `0F 85 B8 01 00 00` | `66 0F 1F 44 00 00` |

- 标志位偏移仍是 `[obj+0x1B9]`（B 体内 `mov byte [reg+disp32],1` 反推 → A 体内 `0F B6` 校验通过）。
- C 点 `call mark` 位移仍是 `+0x207`；D 点 `jne` 位移仍是 `+0x1B8`。
- 结论：2.11.0 这四点分支结构没动，`patch_win.py` 无需改动，直接命中。

## 2. 写入与校验

```
原文件 sha256  2785daf651946782e1831d1ca6e4ad27ade7ce709c6a31a6cdfd430d3259f9e8
补丁后 sha256  330bea584adb6a709911736db8fbd8a0fb1b36f87108d4f6c3bbc35effb2665d
PE 校验和      0x0E44878D -> 0x0E4437AE
备份           language_server.exe.orig（239,346,328 B）
```

- `--write` 输出：`备份 -> ...language_server.exe.orig`、`已写入 19 字节改动，PE 校验和已刷新`。
- 复核干跑：`该文件已处于补丁状态（A 或 B 已是跳转/ret 字节），无需重复写入。`
- `agy.exe` 两个副本（`%USERPROFILE%\.gemini\bin\agy.exe`、`%LOCALAPPDATA%\agy\bin\agy.exe`）本次未更新，复核仍为已补丁态（`file 0x3c4ad2e 已补丁`），无需重打。

## 3. 备注

- 本次更新同时替换了 `Antigravity.exe`（246,746,776 B）、`agy-desktop-helper.exe`（2,128,024 B）、`agy-desktop-rtc.exe`（16,049,816 B）。
- 回滚：`python patch_win.py "<...>/language_server.exe" --restore`，还原后 sha256 应回到 `2785daf6...`。
