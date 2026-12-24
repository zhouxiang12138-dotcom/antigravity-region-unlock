# Antigravity v2.43.0 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.43.0 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.43.0（`main.log`：`Starting app (v2.43.0)`；`version` 文件仍写 44.9.1） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 256,059,136 字节（244.2 MiB） |
| 格式 | PE32+ x86-64，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600` |
| pclntab | 文件偏移 `0x5F9FA40`，表头 `nfunc` = 271,673，实际解析函数项 268,619 |
| 标志位 | `[obj+0x1B9]`（与 2.42.0 / 2.40.0 / 2.11.0 相同，未漂移） |
| 改动 | 4 处，19 个指令字节（文件级差异 17 字节：15 指令 + PE 校验和 2 字节） |
| 原文件 sha256 | `549edf224263ae64d0fda3c66f7d27357f207b6260d9d6e023fc3400e584f3d8` |
| 补丁后 sha256 | `2e79c0f5105c407ae49dfc5dbe82c8e77038333ffbcbac71ddfd46f1c5bea9db` |
| PE 校验和 | `0x0F43C685` → `0x0F4360A4`（写入后重算） |
| 备份 | 同目录 `language_server.exe.orig`（256,059,136 B，即上表原 sha256） |

---

## 2. 与 v2.42.0（上一份记录）的结构差异

| 变化 | v2.42.0 | v2.43.0 | 影响 |
|---|---|---|---|
| 文件大小 | 251,691,160 B | 256,059,136 B | +4,367,976 B |
| 标志位偏移 | `[obj+0x1B9]` | `[obj+0x1B9]` | 未漂移，`blocked_field()` 仍从 B 体内「写 1」反推得到同一偏移 |
| 函数项数量 | 264,521 | 268,619 | 脚本按名字唯一命中，不依赖硬编码偏移 |
| A/B/C/D 偏移 | `0x242FB80 / 0x242F600 / 0x242F3F4 / 0x2535EE3` | `0x2477C60 / 0x24776E0 / 0x24774D4 / 0x2588F83` | 整体位移约 +0x4B000，脚本现场定位 |
| C 调用位移 | `E8 07 02 00 00` | `E8 07 02 00 00` | 不变 |
| D 点跳转位移 | `0x3CE` | `0x3CE` | 不变；D 点仍由语义锚定位 |

`markAICodeLocationBlocked` 体仍只有唯一一条 `mov byte [reg+disp32], 1`（imm8=1），`blocked_field()` 反推字段偏移 = `0x1B9`，并与 A 体内 `movzx eax/byte [reg+0x1B9]` 读点交叉校验通过。

---

## 3. 补丁表（v2.43.0）

文件偏移 = RVA − `0xA00`。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x2477C60` | `0x2478660` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x24776E0` | `0x24780E0` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，置位被丢弃 |
| C | `0x24774D4` | `0x2477ED4` | `E8 07 02 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 里的 `call mark` 变 5 字节 NOP |
| D | `0x2588F83` | `0x2589983` | `0F 85 CE 03 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 返回 true 提前判不合格 |

写入后字节核对：

```
0x2477C60  31 c0 c3 90
0x24776E0  c3 90 90 90
0x24774D4  0f 1f 44 00 00
0x2588F83  66 0f 1f 44 00 00
```

补丁后 sha256 = `2e79c0f5105c407ae49dfc5dbe82c8e77038333ffbcbac71ddfd46f1c5bea9db`，PE 校验和字段 = `0x0F4360A4`。

---

## 4. 操作步骤（本次实际执行）

```bat
:: 1) 关掉占用文件的进程（本次更新后未在运行）
taskkill /F /IM Antigravity.exe /T
taskkill /F /IM language_server.exe /T

:: 2) 干跑确认 4 个点都命中
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe"

:: 3) 写入（会备份 language_server.exe.orig）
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

## 5. 启动与出口注意事项

1. **`ELECTRON_RUN_AS_NODE` 不能带**：从 WorkBuddy / Electron 终端里 `Start-Process Antigravity.exe` 会继承该变量，进程毫秒级 exit 0。`start-antigravity-proxy.bat` 已内置清空。
2. **解开工具进程树**：持久存活用 `explorer.exe "<路径>\Antigravity.exe"` 壳分离拉起。
3. **出口地区**：补丁只拆客户端自锁，服务端仍按出口 IP 判定。本次更新后 `TaiShan Net` 曾落在 `🇯🇵[JP]Tokyo09-a`（出口 `139.162.102.43 loc=JP`，Google 判 CHN），已切回 `🇸🇬[SG]Singapore02-a`，出口 `172.105.122.142 loc=SG`，Gemini 地区码 `SGP`。
4. 切换节点后实测：`agy usage` 返回配额（Gemini 周限 85% / 5 小时 100%；Claude/GPT 周限 100% / 5 小时 100%），`agy -p "reply with exactly: ok"` → `ok`（rc=0）。

---

## 6. 备份与回滚

```bat
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe" --restore
```

还原后 sha256 应回到 `549edf224263ae64d0fda3c66f7d27357f207b6260d9d6e023fc3400e584f3d8`。

---

## 7. 遗留项

- `agy.exe` 本次未随更新：`%LOCALAPPDATA%\agy\bin\agy.exe`（325,098,784 B，1.6.1）与 `%USERPROFILE%\.gemini\bin\agy.exe`（300,578,048 B）干跑均报「已补丁」。
- `%LOCALAPPDATA%\antigravity-updater\pending\Antigravity-x64.exe` 195,979,688 B（12-24 10:32）为下一次更新安装包；下次安装会再次覆盖 `language_server.exe`，重跑 `--write` 即可。
- Orca 更新到 12-22 19:25 构建（`H:/Codex/Orca/Orca.exe` 250,839,816 B）。
