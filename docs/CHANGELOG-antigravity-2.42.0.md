# Antigravity v2.42.0 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.42.0 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.42.0（`main.log`：`Starting app (v2.42.0)`；`version` 文件仍写 44.9.1） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 251,691,160 字节（240.0 MiB） |
| 格式 | PE32+ x86-64，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600` |
| pclntab | 文件偏移 `0x5DC5E20`，表头 `nfunc` = 267,522，实际解析函数项 264,521 |
| 标志位 | `[obj+0x1B9]`（与 2.40.0 / 2.11.0 相同，未漂移） |
| 改动 | 4 处，19 个指令字节（文件级差异 17 字节：15 指令 + PE 校验和 2 字节） |
| 原文件 sha256 | `2d697d329d0653b2cc0252898e2bf59e877d977aa9e53e554c89f8a6dc91073c` |
| 补丁后 sha256 | `1c3790915ab04345413280e80169e357b54734c94bc77e3faccf4158f78a22ff` |
| PE 校验和 | `0x0F0093A8` → `0x0F012DC6`（写入后重算） |
| 备份 | 同目录 `language_server.exe.orig`（251,691,160 B，即上表原 sha256） |

---

## 2. 与 v2.11.0（上一份记录）的结构差异

| 变化 | v2.11.0 | v2.42.0 | 影响 |
|---|---|---|---|
| 文件大小 | 239,346,328 B | 251,691,160 B | +12,344,832 B |
| 标志位偏移 | `[obj+0x1B9]` | `[obj+0x1B9]` | 未漂移，`blocked_field()` 仍从 B 体内「写 1」反推得到同一偏移 |
| 函数项数量 | — | 264,521 | 脚本按名字唯一命中，不依赖硬编码偏移 |
| D 点跳转位移 | 2.40.0 为 `0x1B8` | `0x3CE` | 仅 rel32 数值变化；D 点靠「`call checkFreeTierEligibility` 后第一处 `48 85 C0 0F 85`」语义锚定位，位移变化不影响 |
| onboarding 结构 | 同形 | `0F 85 CE 03 00 00` 改 `66 0F 1F 44 00 00` | 6 字节等长 NOP，无位移修补 |

`markAICodeLocationBlocked` 体仍只有唯一一条 `mov byte [reg+disp32], 1`（imm8=1），`blocked_field()` 反推字段偏移 = `0x1B9`，并与 A 体内 `movzx eax/byte [reg+0x1B9]` 读点交叉校验通过。

---

## 3. 补丁表（v2.42.0）

文件偏移 = RVA − `0xA00`。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x242FB80` | `0x2430580` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x242F600` | `0x2430000` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，置位被丢弃 |
| C | `0x242F3F4` | `0x242FDF4` | `E8 07 02 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 里的 `call mark` 变 5 字节 NOP |
| D | `0x2535EE3` | `0x25368E3` | `0F 85 CE 03 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 返回 true 提前判不合格 |

写入后字节核对：

```
0x242FB80  31 c0 c3 90
0x242F600  c3 90 90 90
0x242F3F4  0f 1f 44 00 00
0x2535EE3  66 0f 1f 44 00 00
```

补丁后 sha256 = `1c3790915ab04345413280e80169e357b54734c94bc77e3faccf4158f78a22ff`，PE 校验和字段 = `0x0F012DC6`。

---

## 4. 操作步骤（本次实际执行）

```bat
:: 1) 关掉占用文件的两个进程
taskkill /F /IM Antigravity.exe /T
taskkill /F /IM language_server.exe /T

:: 2) 干跑确认 4 个点都命中
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe"

:: 3) 写入（首次会备份 language_server.exe.orig）
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe" --write

:: 4) 复核：应输出「已处于补丁状态」
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe"
```

本次干跑输出：

```
  标志位偏移 = [obj+0x1b9]
定位结果（文件偏移）:
  A  0x242fb80
  B  0x242f600
  C  0x242f3f4
  D  0x2535ee3
```

---

## 5. 启动与出口注意事项（本次踩到的坑）

1. **`ELECTRON_RUN_AS_NODE` 不能带**：若从 WorkBuddy / Electron 终端里 `Start-Process Antigravity.exe`，会继承 `ELECTRON_RUN_AS_NODE=1`，Electron 被当成 node 运行，进程毫秒级 exit 0。启动前必须 `set "ELECTRON_RUN_AS_NODE="`（`start-antigravity-proxy.bat` 已内置）。
2. **解开工具进程树**：在代理沙箱的 PowerShell 里直接 `Start-Process`，子进程会随命令结束被回收；要让 App 持久存活，用 `explorer.exe "<路径>\Antigravity.exe"` 以壳分离方式拉起。
3. **出口地区**：补丁只拆客户端自锁，服务端仍按出口 IP 判定。HK / CN 会直接触发 `Eligibility check failed ... not available in your location`；本次验证时出口 `SG`、`GB` 下 `language_server` 的 `auth-status rpc=get_auth_status valid=true`，`loadCodeAssist` 正常返回且无 `ineligible` 日志。

---

## 6. 备份与回滚

```bat
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe" --restore
```

还原后 sha256 应回到 `2d697d329d0653b2cc0252898e2bf59e877d977aa9e53e554c89f8a6dc91073c`。

---

## 7. 遗留项

- `agy.exe` 本次未随更新：`%LOCALAPPDATA%\agy\bin\agy.exe` 与 `%USERPROFILE%\.gemini\bin\agy.exe` 均为 300,578,048 B（CLI 1.5.30），`patch_agy.py` 干跑均报「已补丁」。
- 待安装目录 `%LOCALAPPDATA%\antigravity-updater\pending\` 里存在 `Antigravity-x64.exe` 194,475,608 B（12-19 23:45）；下次自动更新会再次覆盖 `language_server.exe`，重跑 `--write` 即可。
