# Antigravity v2.39.0 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.39.0 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.39.0（`Antigravity.exe` ProductVersion `2.39.0.0`；`version` 文件仍写 44.9.1） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 223,221,400 字节（212.9 MiB） |
| 格式 | PE32+ x86-64，ImageBase `0x140 0000 0000`，`.text` RVA `0x1000` / 文件偏移 `0x600` |
| 函数表 | pclntab @ `0x5491C80`，共 246,864 个函数 |
| 改动 | 4 处，19 个指令字节（文件级差异 17 字节，含 PE 校验和字段 2 字节） |
| 原文件 sha256 | `967e455eb334c50c37c213663dd805c78ddbf530f46c47c3ab16931541927f7c` |
| 补丁后 sha256 | `1b6aa25f6722e92e01786d1cee22ee9e1bc966426bb968ee64b1d32a46becff6` |
| 备份 | 同目录 `language_server.exe.orig` |

---

## 2. 与 v2.38.0 的结构差异

这版不是简单换偏移，三处内部结构真的变了，旧脚本硬编码的判据会失效：

| 变化 | v2.38.0 | v2.39.0 | 影响 |
|---|---|---|---|
| 标志位偏移 | `[obj+0x189]` | `[obj+0x199]` | 旧脚本的 `0fb68189010000` 判据失配，干跑直接报 "A 缺少 [rcx+0x189] 读取" |
| 标志位读写加了互斥 | 无锁直读 | 先 `cmpxchg [obj+0x340]` 抢锁，配 `lockSlow` / `unlockSlow` + defer | 不影响补丁，入口 4 字节 `49 3B 66 10` 仍在 |
| onboarding 判定 | 直接调 `(*IneligibleTier).GetValidationUrl`，有 `validation_url` 即判不合格 | 新增 `checkFreeTierEligibility` 函数，遍历 ineligible tier 比对 `"free-tier"` 字符串后返回 bool | D 点锚点从 `GetValidationUrl` 调用改为 `checkFreeTierEligibility` 调用 |

标志位全文件读写点核查（`0x199`）:

```
写 1   c6 82 99 01 00 00 01  只在 markAICodeLocationBlocked（file 0x2E3D103）
写 0   c6 82 99 01 00 00 00  只在 clearAICodeLocationBlocked（file 0x2E3D31D）
读     movzx …, [reg+0x199]  mark / clear / isAICodeLocationBlocked 各一处
```

写入点唯一 → B 点空转即可彻底断掉置位路径；A 点恒 false 是第二道保险。

---

## 3. 补丁表（v2.39.0）

文件偏移 = RVA − `0xA00`。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x2E3D4A0` | `0x2E3DEA0` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x2E3CFE0` | `0x2E3D9E0` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，置位被丢弃 |
| C | `0x2E3CE22` | `0x2E3D822` | `E8 B9 01 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 里的 `call mark` 变 5 字节 NOP |
| D | `0x3470DD1` | `0x34717D1` | `0F 85 FC 00 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 返回 true 提前判不合格 |

### 各点定位判据

- **A / B**：pclntab 拿到函数入口 → 入口首 4 字节 `49 3B 66 10`（Go 栈检查序言）→ A 再要求函数体内出现 `0F B6 81 99 01 00 00`（`movzx eax,[rcx+0x199]`）。
- **C**：`observeAICodeHTTPRejection` 函数体内扫 `E8 rel32`，解析目标等于 B 入口，且后续紧跟 `31 C0 C9 C3`（`xor eax,eax; leave; ret`）→ 唯一命中（file `0x2E3CE22`，即函数入口 + 0x102）。
- **D**：`ValidateAndOnboardAccount` 函数体内找唯一一处 `call checkFreeTierEligibility`（file `0x3470CD2` 附近），其后第一处 `48 85 C0 0F 85 rel32`（`test rax,rax; jne`）→ 只 NOP 掉 6 字节 `jne`，保留 `test`。

A 点补丁后的执行流：

```
31 C0      xor eax, eax      ; 返回 false
C3         ret
90         nop               ; 吃掉原 jbe 首字节 0F
```

B 点补丁后的执行流：入口直接 `C3` 返回，序言只有 `cmp` 与 `jbe`，未动栈指针，裸 `ret` 安全。

D 点补丁后：`checkFreeTierEligibility` 结果被丢弃，流程沿"合格账号"路径继续（`[rsp+64]` 为 `LoadCodeAssistResponse` 指针，为 nil 时走 `getUserStatus`，非 nil 时进 `OnboardUser`）。

---

## 4. 验证记录

```
干跑（未写盘）:
  A  0x2e3d4a0   B  0x2e3cfe0   C  0x2e3ce22   D  0x3470dd1

写入后字节复核:
  A 0x2e3d4a0  31c0c390 0f869900
  B 0x2e3cfe0  c3909090 0f86e901
  C 0x2e3ce22  0f1f440000 31c0c9
  D 0x3470dd1  660f1f440000 4c8b

可执行性:
  language_server.exe --version → 正常进入 server.go 启动流程后因无 stdin 元数据退出
  （与未补丁时的行为一致，说明 PE 结构与校验和未被破坏）

Electron 侧:
  app.asar 全文搜 LOCATION_NOT_ELIGIBLE / ineligibleTier / locationBlocked → 0 命中
  地区判定全部在 Go 侧，无需改 JS
```

---

## 5. 脚本改动（patch_win.py）

| 改动 | 原因 |
|---|---|
| A 判定接受 `0x189` 与 `0x199` 两种字段偏移 | 字段随版本漂移，避免每版改脚本 |
| D 锚点改为 `checkFreeTierEligibility` 优先、`GetValidationUrl` 回退 | 新版换了判定函数，旧版仍需兼容 |
| 新增 `func_space()`，搜索上界取"到下一个函数入口" | 旧代码固定 0x1800/0x2400 窗口，跨函数会误命中 |
| `--restore` 提前到解析 PE 之前 | 修 bug：打完补丁后回滚会先卡在 locate 断言 |
| locate 开头加"已补丁"检测 | 重复运行给明确提示，不再报误导性 "序言不符" |

---

## 6. 边界（未变）

- 拆的是客户端自锁。服务端仍对单条请求返回 `403 LOCATION_NOT_ELIGIBLE` 时，该请求本身失败。
- `403 Verify your account` 属账号验证链路，不在范围内。
- 自动更新会整体替换 `resources\bin\`，`.orig` 一并清掉，升级后重跑 `--write`。
