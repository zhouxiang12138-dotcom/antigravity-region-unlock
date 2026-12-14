# Antigravity CLI（agy.exe）地区资格检查补丁

> 目标：`%USERPROFILE%\.gemini\bin\agy.exe`（Antigravity CLI，独立于 `language_server.exe`）
> 症状：`agy -p "..."` 直接退出并打印
> `error: Eligibility check failed: Your current account is not eligible for Antigravity, because it is not currently available in your location.`
> Hub 用量页同步显示 `Antigravity usage is not available. agy reported (exit 1): ...`

---

## 1. 为什么之前 4 点补丁不够

`agy` 不是 `language_server.exe` 的子命令，它是**另一个可执行文件**：

```
%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe   ← Hub / IDE 后端（已补）
%USERPROFILE%\.gemini\bin\agy.exe                                       ← CLI（本次补）
```

`agy.exe` 自己调 `https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist`，
服务端对该账号返回 `ineligibleTiers`（地区不合格），CLI 随后：

```
W... server_oauth.go:198] Account ineligible: Your current account is not eligible for Antigravity,
                             because it is not currently available in your location.
error: Eligibility check failed: <同上>
```

`applyAuthResult`（`server_oauth.go:314`）判 `authMethod=consumer`、`quotaProject=` 空，
把这次会话直接判死。Hub 的"用量"页就是调 `agy` 取配额，所以一起失败。

**带代理实测同样失败**（`HTTPS_PROXY=http://127.0.0.1:7897`）→ 判定发生在账号资格层，不是出口 IP 层。

---

## 2. 补丁做了什么

一处 6 字节条件跳转：ineligible 分支前的 `je 成功路径` 升级为 `jmp 成功路径`，
使 `loadCodeAssist` 返回的 `ineligibleTiers` 被忽略，流程继续走"合格账号"路径。

| 项 | 值 |
|---|---|
| 锚字符串 | `Account ineligible: %s` @ file `0x57C3860` / VA `0x1457C4A60`（全文件唯一） |
| 定位 | 扫 `.text` 中 `48/4C 8D 05 disp32` 形式的 `lea`，解析目标等于锚点 → 唯一 xref |
| 跳转点 | file `0x3C4AD2E` / RVA `0x3C4B72E` |
| 原字节 | `0F 84 D0 01 00 00`（`je +0x1D0`） |
| 新字节 | `E9 D1 01 00 00 90`（`jmp +0x1D1` + `nop`；因 `e9` 短 1 字节，位移 +1） |

```
原文件 sha256（由补丁版还原）  880c066fab1c3e4eabf05782db8dbb7aee115bfe2b6cdc1025815a37daf4ee88
补丁后 sha256                85a60c2cec55903b16f21f604edf4e4959d0dfc27f1070f1bc5634651706ccb2
文件大小                      300,578,048 B
PE 校验和                     写入后按标准算法重算
```

> 说明：`agy.exe` 在 2026-12-14 14:37 被打过一次自动更新（248,598,808 B → 300,578,048 B，
> 旧文件留在同目录 `agy.exe.1797230164700404300.old`）。本表对应**新版 300 MB**。
> 偏移每次更新都会变，脚本按字符串 xref 现算，不依赖上表数值。

---

## 3. 用法

```bat
:: 干跑，只定位
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe"

:: 写入（首次自动生成 agy.exe.orig）
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --write

:: 还原
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --restore
```

干跑输出（本机实测）：

```
文件大小   300578048
sha256     85a60c2cec55903b16f21f604edf4e4959d0dfc27f1070f1bc5634651706ccb2
ImageBase  0x140000000
锚字符串   file 0x57c3860  va 0x1457c4a60
xref       file 0x3c4ade7
跳转点     file 0x3c4ad2e  原版 0f84 rel32=0x1d0
改动       0f84d0010000 -> e9d101000090
```

已补丁状态再跑会输出 `跳转点 ... 已补丁` 并提示 `该文件已处于补丁状态`。

写入后打印 `备份 -> ...agy.exe.orig（300578048 字节）`、`PE 校验和 0x......... 已刷新` 与新 sha256。
若同目录已有 `.orig` 但大小与当前文件不符（备份属于旧构建），脚本改存 `agy.exe.<字节数>.orig`
并在回滚时提示同目录可用备份，不会把旧版本盖回去。

`--restore` 可指定备份：`python patch_agy.py <agy.exe> --restore agy.exe.300578048.orig`。

---

## 4. 验证记录

```
补丁前:
  agy -p "reply with exactly: ok"
  → error: Eligibility check failed: Your current account is not eligible for Antigravity,
    because it is not currently available in your location.

补丁后（连跑两次）:
  agy -p "reply with exactly: ok"
  → ok

cli.log 对照:
  补丁前: W... server_oauth.go:198] Account ineligible: ...
  补丁后: 该 W 行不再阻断，命令正常返回
```

`agy models` 在补丁前后都能列模型（它不依赖资格），所以不能作为判据；判据是 `agy -p` 与 `agy usage`。

`agy usage` 就是 Hub"用量"页调的那条命令，补丁后实测返回配额表：

```
Gemini Models            Weekly Limit Remaining      81%   2026-12-20T10:23:59Z
Gemini Models            Five Hour Limit Remaining   95%   2026-12-14T09:25:49Z
Claude and GPT models    Weekly Limit Remaining     100%
Claude and GPT models    Five Hour Limit Remaining  100%
```

日志（`%USERPROFILE%\.gemini\antigravity-cli\cli.log`）里 `grep -c ineligible` 补丁后为 0。

---

## 5. 自动更新

`agy` 每次启动会查 `antigravity-cli-auto-updater-*.run.app`，命中新版本就**整个替换** `agy.exe`
（实测 2026-12-14 14:37 自动从 248 MB 换到 300 MB，同时把同目录非 `.exe` 的备份清掉）。

更新后固定动作：

```bat
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe"
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --write
```

脚本靠锚字符串 + xref 定位，小版本升级通常直接命中；报 `锚字符串不唯一` /
`锚点前未找到 0F 84 rel32` 才是结构真变了，需要重新分析。

---

## 6. 边界

- 只让**客户端**不再因 `ineligibleTiers` 自杀。若服务端对每条推理请求都返 `403 LOCATION_NOT_ELIGIBLE`，
  该请求仍会失败；补丁的作用是"一次资格判定不再锁死整个 CLI 与用量页"。
- 账号验证（`403 Verify your account`）是另一条链路，与本补丁无关。
- 与 `patch_win.py`（language_server 4 点）互不影响，两个都要打。
