# Antigravity v2.43.1 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.43.1 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.43.1（`main.log`：`Starting app (v2.43.1)`；`language_server.log`：`Language server version: 2.43.1`） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 256,059,616 字节（244.2 MiB），比 2.43.0 多 480 字节 |
| 格式 | PE32+ x86-64，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600` |
| pclntab | 文件偏移 `0x5F9FA40`，表头 `nfunc` = 271,673，实际解析函数项 268,619（与 2.43.0 相同） |
| 标志位 | `[obj+0x1B9]`（与 2.43.0 / 2.42.0 / 2.40.0 / 2.11.0 相同，未漂移） |
| 改动 | 4 处，19 个指令字节（文件级差异 17 字节：15 指令 + PE 校验和 2 字节） |
| 原文件 sha256 | `4983d9bda866057ad119e6635f268eeb1f0a6fa26d7155a703d3ca7b58152674` |
| 补丁后 sha256 | `7706507475f2d3dc991a9d4442e8f70611b2815b94f0d88008ed7b8d133e96be` |
| PE 校验和 | `0x0F43E4B0` → `0x0F437ECF`（写入后重算） |
| 备份 | 同目录 `language_server.exe.orig`（256,059,616 B，即上表原 sha256） |

---

## 2. 与 v2.43.0（上一份记录）的结构差异

| 变化 | v2.43.0 | v2.43.1 | 影响 |
|---|---|---|---|
| 文件大小 | 256,059,136 B | 256,059,616 B | +480 B |
| 标志位偏移 | `[obj+0x1B9]` | `[obj+0x1B9]` | 未漂移 |
| pclntab | `0x5F9FA40`，解析 268,619 | 同左 | 函数偏移完全未动 |
| A/B/C/D 文件偏移 | `0x2477C60 / 0x24776E0 / 0x24774D4 / 0x2588F83` | 同左 | 四点偏移与 2.43.0 完全一致，脚本现场定位命中 |
| 补丁字节 | 见下表 | 同左 | 无变化 |

该版本是热修构建：核心代码段未重排，`language_server.exe` 只多了 480 字节，四个定位点与 2.43.0 完全相同（脚本按函数名/指令特征现算，不依赖此巧合）。

---

## 3. 补丁表（v2.43.1）

文件偏移 = RVA − `0xA00`。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x2477C60` | `0x2478660` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x24776E0` | `0x24780E0` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，置位被丢弃 |
| C | `0x24774D4` | `0x2477ED4` | `E8 07 02 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 里的 `call mark` 变 5 字节 NOP |
| D | `0x2588F83` | `0x2589983` | `0F 85 CE 03 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 返回 true 提前判不合格 |

---

## 4. 操作步骤（本次实际执行）

```bat
:: 1) 应用已退出，无 Antigravity / language_server 进程
tasklist | findstr /i "Antigravity language_server"

:: 2) 干跑确认 4 个点都命中
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe"

:: 3) 写入
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe" --write

:: 4) 复核：应输出「已处于补丁状态」
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe"
```

本次干跑输出：

```
  标志位偏移 = [obj+0x1b9]
定位结果（文件偏移）:
  A  0x2477c60
  B  0x24776e0
  C  0x24774d4
  D  0x2588f83
```

---

## 5. 其他状态

- `agy.exe` 未随 2.43.1 更新：`%LOCALAPPDATA%\agy\bin\agy.exe`（333,421,112 B，1.6.3，补丁点 `0x40CBE6E`）与 `%USERPROFILE%\.gemini\bin\agy.exe`（300,578,048 B）干跑均为「已补丁」。
- 更新来源：`%LOCALAPPDATA%\antigravity-updater\pending\Antigravity-x64.exe`（196,003,072 B，2.43.1）于 2026-12-26 00:58 安装生效。
- 启动注意：`ELECTRON_RUN_AS_NODE` 清空 + 用 `explorer.exe "<路径>"` 分离拉起；`start-antigravity-proxy.bat` 已内置。
- 出口：2026-12-26 检查时 Clash 订阅已换，GLOBAL 为 `🇯🇵日本•移联01`，出口 `54.54.28.233 loc=TW`；此节点下 `agy usage` 正常，但 TW 对 Google 地区判定不友好，建议切 `SG` / `US` 节点。
