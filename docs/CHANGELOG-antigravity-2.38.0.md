# Antigravity v2.38.0 地区资格自锁补丁（Windows x64）

> 目标：`Antigravity.exe` v2.38.0 随包的 `resources/bin/language_server.exe`
> 目的：拆掉客户端在收到服务端 `LOCATION_NOT_ELIGIBLE` 后触发的永久自锁，使模型列表、实验开关、配额面板与账号 onboarding 不再被整体关停。

---

## 1. 摘要

| 项 | 值 |
|---|---|
| 应用版本 | 2.38.0（`version` 文件此前仍写 44.9.1，以运行日志为准） |
| 目标文件 | `%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe` |
| 文件大小 | 219,926,168 字节（209.7 MiB） |
| 工具链 | Go 1.28-20261102-RC01 cl/101256430（buildinfo 位于 `0xB0C5C02`） |
| 格式 | PE32+ x86-64，14 个节，ImageBase `0x140 0000 0000`，入口 RVA `0x4148F20` |
| 函数表 | pclntab 共 240,335 个函数 |
| 改动 | 4 处，15 个指令字节（文件级差异 17 字节，含 PE 校验和字段 2 字节） |
| 原文件 sha256 | `4faa9277c25164c81036012c6aa1c8ebfa49e1aa482f51a0ba64cd5ef0bf9fd4` |
| 补丁后 sha256 | `af88a12bcc2260163aa62558b4cf2b9929dcca88d52dcdfaec3955db9c6abf8f` |
| PE 校验和 | `0x0D1C3EB9`（写入后重算，自洽） |
| 备份 | 同目录 `language_server.exe.orig` |

---

## 2. 背景：自锁是怎么形成的

服务端在 AI Code 请求上返回 `HTTP 403` 且响应体含 `LOCATION_NOT_ELIGIBLE` 时，客户端不是“这一次请求失败”，而是把当前 location 记为永久 blocked：

```
服务端 403 + reason=LOCATION_NOT_ELIGIBLE
        ↓  hasAICodeErrorInfoReason(body, "LOCATION_NOT_ELIGIBLE")
(*CodeAssistClient).observeAICodeHTTPRejection
        ↓  加锁后 mov byte [obj+0x189], 1，并记时间戳 [obj+0x198]/[obj+0x1A0]
(*CodeAssistClient).markAICodeLocationBlocked
        ↓  后续所有 AI 调用前先查这个字节
(*CodeAssistClient).isAICodeLocationBlocked  → true
        ↓  消费点（ListExperiments.func2 等）
模型列表 / 实验开关 / 配额面板整体关闭，进程内不再恢复
```

另一条独立的锁在 onboarding：`ValidateAndOnboardAccount` 拿到 `LoadCodeAssistResponse` 后，只要 `ineligibleTier` 带 `validation_url`，就直接返回“不合格”，不进 `OnboardUser`。

补丁针对的就是这两条客户端分支，不触碰任何请求内容与网络层。

---

## 3. 补丁表

`.text` 节：RVA `0x1000`，文件偏移 `0x600`，即 **文件偏移 = RVA − 0xA00**。

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 作用 |
|---|---|---|---|---|---|
| A | `0x2E75FE0` | `0x2E769E0` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` → `xor eax,eax; ret`，恒 false |
| B | `0x2E75B20` | `0x2E76520` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret`，写入被丢弃 |
| C | `0x2E75991` | `0x2E76391` | `E8 8A 01 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 内不再调 mark（5 字节 NOP） |
| D | `0x338720A` | `0x3387C0A` | `0F 85 23 01 00 00` | `66 0F 1F 44 00 00` | `ValidateAndOnboardAccount` 不再因 ineligible+validation_url 直接判不合格 |

四处均落在指令边界，改后已重新反汇编核对（见第 6 节）。

### 3.1 点位说明

- **A**：函数入口序言 `49 3B 66 10`（Go 栈溢出检查）被替换为 `xor eax,eax; ret`，在读标志之前返回，栈平衡；调用方拿到 `false`。
- **B**：同序言替换为裸 `ret`。该函数无返回值（所有出口均为 `leave; ret`），不污染 `RAX`。
- **C**：唯一一条 `E8 rel32` 指向 B 且后续为 `31 C0 C9 C3` 的调用点，替换为 5 字节 NOP。
- **D**：`test rax,rax; jne +0x123` 中的 6 字节 `jne` 被吃掉，顺序执行到 `0x3387210` 的 `mov r10,[rsp+0xA8]`，继续走正常 onboarding 路径。

### 3.2 与 v2.37.0 的差异

| 点 | v2.37.0 文件偏移 | v2.38.0 文件偏移 | 原字节变化 |
|---|---|---|---|
| A | `0x2D6D2A0` | `0x2E75FE0` | 相同 |
| B | `0x2D6CDE0` | `0x2E75B20` | 相同 |
| C | `0x2D6CC51` | `0x2E75991` | 相同（`E8 8A 01 00 00`，rel32 一字节未变） |
| D | `0x324FF65` | `0x338720A` | **`0F 85 F0 00 00 00` → `0F 85 23 01 00 00`**（位移 +0xF0 → +0x123） |

D 点的位移变化让上一版硬编码特征 `4885c00f85f0000000` 直接失效，这是本次唯一需要改定位逻辑的地方。

---

## 4. 定位方法（不依赖固定偏移）

更新一次偏移就全废，所以定位分两层：

1. **函数入口**：解析 PE 节表 → 扫 `0xFFFFFFF1` 魔数定位 pclntab → 读 `nfunc/nfiles/textStart/funcnametab/pclntab` 字段 → 按 `functab` 条目取 `entryoff` 与 `nameoff`，还原全部 240,335 个函数名与入口偏移。
2. **函数体内定位**：
   - A：入口序言 `49 3B 66 10`，且函数体 0x1400 字节内含 `0F B6 81 89 01 00 00`（读 `[rcx+0x189]`，即 blocked 标志）。
   - B：入口序言同上，函数名唯一。
   - C：在 `observeAICodeHTTPRejection` 体内扫 `E8 rel32`，解析目标 RVA 等于 B 的入口，且后接 `31 C0 C9 C3`。
   - D：**语义锚定**——在 `ValidateAndOnboardAccount` 体内找唯一一处对 `(*IneligibleTier).GetValidationUrl` 的 `E8` 调用（`0x33871AD`），其后 0x500 字节内取第一处 `48 85 C0 0F 85 rel32`，NOP 掉 6 字节 jne。

每个点位都要求“命中数 == 1”，否则脚本直接退出，不会误改。

---

## 5. 应用与回滚

```bash
# 0) 先退出应用
taskkill /F /IM Antigravity.exe /T

# 1) 只定位，不写入
python patch_win.py "C:/Users/31429/AppData/Local/Programs/antigravity/resources/bin/language_server.exe"

# 2) 写入（首次自动生成 .orig 备份并刷新 PE 校验和）
python patch_win.py "C:/Users/31429/AppState/Local/Programs/antigravity/resources/bin/language_server.exe" --write

# 3) 回滚
python patch_win.py "C:/Users/31429/AppData/Local/Programs/antigravity/resources/bin/language_server.exe" --restore
```

定位输出示例（本次实际结果）：

```
定位结果（文件偏移）:
  A  0x2e75fe0
  B  0x2e75b20
  C  0x2e75991
  D  0x338720a
         0x2e75fe0   493b6610 -> 31c0c390   isAICodeLocationBlocked 恒 false
         0x2e75b20   493b6610 -> c3909090   markAICodeLocationBlocked 空转
         0x2e75991   e88a010000 -> 0f1f440000   去掉 call mark（5 字节 NOP）
         0x338720a   0f8523010000 -> 660f1f440000   onboarding 忽略 ineligible
已写入 15 字节改动，PE 校验和已刷新
```

---

## 6. 验证

### 6.1 字节级

```python
d = open(PATH, "rb").read()
for off, exp in [(0x2e75fe0, "31c0c390"), (0x2e75b20, "c3909090"),
                 (0x2e75991, "0f1f440000"), (0x338720a, "660f1f440000")]:
    got = d[off:off + len(exp) // 2].hex()
    print(hex(off), got, "OK" if got == exp else "FAIL")
```

### 6.2 指令边界

```
0x2e75991  0f1f440000   nop
0x2e75996  31c0         xor eax, eax
0x2e75998  c9           leave
0x2e75999  c3           ret

0x3387207  4885c0       test rax, rax
0x338720a  660f1f440000 nop          ← 原 jne 消失
0x3387210  4c8b9424a8…  mov r10, [rsp+0xA8]
```

### 6.3 PE 完整性

```
magic 0x20B (PE32+)   entry 0x4148F20   imagebase 0x140000000   nsec 14
checksum 0x0D1C3EB9 == 重算值
```

### 6.4 运行时

```
17:18:17  Starting app (v2.38.0) with dynamic port…
17:18:17  Spawning: …\resources\bin\language_server.exe --standalone --subclient_type hub …
17:18:17  [AuthBootstrap] Loading Hub window URL: https://127.0.0.1:53566/
17:18:27  [AutoUpdater] Up to date (2.38.0)
17:19:10  [auth-status] rpc=get_auth_status valid=true
```

10 个 `Antigravity.exe` 进程 + 1 个 `language_server.exe`（约 205 MB RSS）全部 `Responding`，主窗口标题正常，日志无 panic。日志中唯一红字为 `wsl.exe --list` 被本机程序黑名单拦截（`spawn EPERM`），与补丁无关。

---

## 7. 已知边界

- 本补丁拆的是**客户端自锁**。服务端若仍对某条请求逐次返回 `403 LOCATION_NOT_ELIGIBLE`，该请求本身依然失败；区别在于不再连坐整个账号（模型列表 / 实验开关 / 配额面板可正常拉取），并且 onboarding 不再被 `validation_url` 直接短路。
- `403 Verify your account` 属于账号验证状态，与 location 是两条独立链路，不在本补丁范围内。
- 无新增地区判定入口：v2.38.0 函数表中相关符号仍为 `mark/is/clearAICodeLocationBlocked` + `bindAICodeLocationToken` / `nextAICodeLocationTokenAtEpoch`，blocked 标志仍在 `+0x189`。
- 应用自动更新会覆盖 `language_server.exe` 并清掉 `.orig`，升级后需重跑 `--write`。

---

## 8. 建议的提交信息

```
patch(language_server, v2.38.0): drop client-side AI Code location self-lock

- re-locate 4 patch points via pclntab + instruction signatures (offsets invalid after update)
- D point: anchor on (*IneligibleTier).GetValidationUrl call site (jne displacement
  0xF0 -> 0x123, old hardcoded signature no longer matched)
- A isAICodeLocationBlocked -> return false; B markAICodeLocationBlocked -> bare ret
- C observeAICodeHTTPRejection -> skip mark call (5-byte NOP)
- D ValidateAndOnboardAccount -> fall through to OnboardUser instead of early ineligible
- PE checksum recomputed, 17 bytes differ, binary verified running as v2.38.0
```
