# Antigravity v2.40.0 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.40.0 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.40.0（`Antigravity.exe` ProductVersion `2.40.0.0`；`version` 文件仍写 44.9.1） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 230,495,896 字节（219.8 MiB） |
| 格式 | PE32+ x86-64，ImageBase `0x140 0000 0000`，`.text` RVA `0x1000` / 文件偏移 `0x600` |
| 函数表 | pclntab @ `0x5701AE0`，`nfunc` = 253,227 |
| 标志位 | `[obj+0x1B9]`（2.39 为 `0x199`，2.38 为 `0x189`） |
| 互斥锁字段 | `[obj+0x178]`（`cmpxchg` 抢锁 + `lockSlow` / `unlockSlow`） |
| 改动 | 4 处，19 个指令字节（文件级差异 17 字节：15 指令 + PE 校验和 2 字节） |
| 原文件 sha256 | `9120f81fc34ad378eabe75d378384c25397c9d8c1a58cc0de1538afad9e49489` |
| 补丁后 sha256 | `95cbf01d215c1de370787b42bd8f7c2ea9da23a653f04eda9aee6d389d1cf28a` |
| PE 校验和 | `0x0DBDCAA7` → `0x0DBD7AC8`（写入后重算） |
| 备份 | 同目录 `language_server.exe.orig` |

---

## 2. 与 v2.39.0 的结构差异

| 变化 | v2.39.0 | v2.40.0 | 影响 |
|---|---|---|---|
| 标志位偏移 | `[obj+0x199]` | `[obj+0x1B9]` | 旧脚本的 `0x189/0x199` 双判据同时失配，干跑直接报 `A 缺少 [rcx+0x189/0x199] 读取` |
| 函数表规模 | 246,864 函数 | 253,227 函数 | 文件大小 223,221,400 → 230,495,896 |
| `markAICodeLocationBlocked` 入口 | 直接走 `mov rdx,[rax]` 取 receiver | 先 `test rcx,rcx` 判 error 非空则返回；再 `cmp rbx,17` + `memequal` 比对 17 字节串 `personal_consumer`，不等也返回 | 置位门槛变高，但不影响 B 点（整函数 `ret`）的效果 |
| `isAICodeLocationBlocked` 体 | 直接读字段返回 | 读 `movzx eax,[rcx+0x1B9]` 存入 `[rsp+14]`，defer 解锁后再从栈回读 | A 点仍是入口 4 字节覆盖，后续不可达 |
| onboarding 判定 | `call checkFreeTierEligibility` 后 `test rax,rax; jne` | 同结构，jne 位移 `0xFC` → `0x1B8` | D 点靠语义锚点定位，位移变化不影响 |
| 新增附带程序 | — | `resources/bin/agy-desktop-helper.exe`（657,560 B） | 全文搜 `LOCATION_NOT_ELIGIBLE` / `eligib` / `region` 均 0 命中，与地区判定无关 |

标志位 `0x1B9` 全文件核查（`mov byte [reg+disp32],1` 形态）：

```
写 1   c6 82 b9 01 00 00 01   file 0x22DDB63   仅 markAICodeLocationBlocked
写 0   （clear 路径）                            clearAICodeLocationBlocked
读     movzx eax,[rcx+0x1B9]   file 0x22DE039   isAICodeLocationBlocked
读     movzx r8d,[rdx+0x1B9]   file 0x22DE553   markAICodeLocationBlocked（置位前备份旧值）
```

写入点唯一 → B 点空转即彻底断掉置位路径；A 点恒 false 是第二道保险。

---

## 3. 补丁表（v2.40.0）

文件偏移 = RVA − `0xA00`。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x22DDFC0` | `0x22DE9C0` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x22DDA40` | `0x22DE440` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，置位被丢弃 |
| C | `0x22DD834` | `0x22DE234` | `E8 07 02 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 里的 `call mark` 变 5 字节 NOP |
| D | `0x23BF2E3` | `0x23BFCE3` | `0F 85 B8 01 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 返回 true 提前判不合格 |

### 各点定位判据

- **A / B**：pclntab 拿到函数入口 → 入口首 4 字节 `49 3B 66 10`（Go 栈检查序言）。
- **标志位偏移**：不再硬编码。在 `markAICodeLocationBlocked` 函数体内扫指令形态 `C6 /0 (mod=10) disp32 imm8` 且 `imm8 == 1`（即 `mov byte [reg+disp32], 1`），取唯一命中的 `disp32`；再用它去 `isAICodeLocationBlocked` 体内校验存在 `0F B6 /0 (mod=10) disp32`（`movzx eax,[rcx+disp32]`）。字段怎么漂都能自洽。
- **C**：`observeAICodeHTTPRejection` 函数体内扫 `E8 rel32`，解析目标等于 B 入口，且后续紧跟 `31 C0 C9 C3`（`xor eax,eax; leave; ret`）→ 唯一命中（file `0x22DD834`，即函数入口 + 0x114）。
- **D**：`ValidateAndOnboardAccount` 函数体内找唯一一处 `call checkFreeTierEligibility`（旧版回退 `call (*IneligibleTier).GetValidationUrl`），其后第一处 `48 85 C0 0F 85 rel32` → 只 NOP 掉 6 字节 `jne`，保留 `test`。若两个锚点都不唯一，兜底为整函数内唯一一处 `48 85 C0 0F 85 rel32`。

A 点补丁后的执行流：

```
31 C0      xor eax, eax      ; 返回 false
C3         ret
90         nop               ; 吃掉原 jbe 首字节 0F
```

B 点补丁后的执行流：入口直接 `C3` 返回。序言只有 `cmp rsp,[r14+16]` 与 `jbe morestack`，尚未 `push rbp` / `sub rsp`，裸 `ret` 安全。

D 点补丁后：`checkFreeTierEligibility` 的返回值被丢弃，流程沿"合格账号"路径继续（`[rsp+64]` 为 `LoadCodeAssistResponse` 指针，nil 时走 `getUserStatus`，非 nil 时进 `OnboardUser`）。

---

## 4. 验证记录

```
干跑（未写盘）:
  标志位偏移 = [obj+0x1b9]
  A  0x22ddfc0   B  0x22dda40   C  0x22dd834   D  0x23bf2e3

写入后字节复核:
  A 0x22ddfc0  31c0c390 0f86a200
  B 0x22dda40  c3909090 0f86e901
  C 0x22dd834  0f1f440000 31c0c9
  D 0x23bf2e3  660f1f440000 4c8b

重复运行:
  该文件已处于补丁状态（A 或 B 已是跳转/ret 字节），无需重复写入。

可执行性:
  language_server.exe --version → 正常进入 server.go 启动流程后因无 stdin 元数据退出
  （与未补丁时的行为一致，说明 PE 结构与校验和未被破坏）

Electron 侧:
  app.asar（7,635,095 B）全文搜 LOCATION_NOT_ELIGIBLE / ineligibleTier / locationBlocked → 0 命中
  agy-desktop-helper.exe 搜 LOCATION_NOT_ELIGIBLE / eligib / region → 0 命中
  地区判定全部在 Go 侧，无需改 JS
```

---

## 5. 脚本改动（patch_win.py）

| 改动 | 原因 |
|---|---|
| 新增 `blocked_field()`：从 B 体内 `mov byte [reg+disp32],1` 反推标志位偏移 | 字段 2.37 `0x189` → 2.39 `0x199` → 2.40 `0x1B9`，每版都漂，硬编码名单必然追不上 |
| A 点校验改为"用反推出的 disp32 在 A 体内找 `0F B6 /0 disp32`" | 不再依赖固定字节串，也不再误报 |
| D 点增加整函数兜底（唯一一处 `48 85 C0 0F 85`） | 防止锚点函数被内联/改名后完全无解 |
| 干跑时打印反推出的标志位偏移 | 一眼看出结构是否变了 |

---

## 6. 边界（未变）

- 拆的是客户端自锁。服务端仍对单条请求返回 `403 LOCATION_NOT_ELIGIBLE` 时，该请求本身失败。
- `403 Verify your account` 属账号验证链路，不在范围内。
- 自动更新会整体替换 `resources\bin\`，`.orig` 一并清掉，升级后重跑 `--write`。
