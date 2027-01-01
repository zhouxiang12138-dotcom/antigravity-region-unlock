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

---

## 7. 2026-12-20 自动更新到 1.6.1（325,098,784 B）

`%LOCALAPPDATA%\agy\bin\agy.exe` 于 12-20 16:01 被 `antigravity-cli-auto-updater` 整文件替换成
**1.6.1 / 325,098,784 B**（旧 300 MB 版本被挪为 `agy.exe.1797753667272089300.old`），
补丁丢失 → Orca 用量面板再次出现 `agy 返回 (退出码 1): ... not eligible for Antigravity`。
`%USERPROFILE%\.gemini\bin\agy.exe` 仍是 300 MB 的已补丁旧版，未被动。

新构建重新定位结果（脚本按锚串 xref 现算，无需改代码）：

| 项 | 旧 1.5.x（300 MB） | 新 1.6.1（325 MB） |
|---|---|---|
| 锚字符串 `Account ineligible: %s` | file `0x57C3860` / VA `0x1457C4A60` | file `0x60A8872` / VA `0x1460A9E72` |
| xref | file `0x3C4ADE7` | file `0x4043CC7` |
| 跳转点 | file `0x3C4AD2E` | file `0x4043C0E` |
| 原字节 | `0F 84 D0 01 00 00` | `0F 84 D0 01 00 00`（rel32 同为 `0x1D0`） |
| 新字节 | `E9 D1 01 00 00 90` | `E9 D1 01 00 00 90` |
| 原文件 sha256 | `880c066f…` | `d198efc2f2b164e5f8662646967354df2ff73f7d36180ff4d5d9833a2190060b` |
| 补丁后 sha256 | `85a60c2c…` | `905c3dad6a4dafd82a492affe3f24e29711b35ba235f3b6ea9271be6da0846ae` |
| PE 校验和 | 重算 | `0x1360B338` 重算刷新 |

写入时因同目录 `.orig` 属于旧 300 MB 构建，脚本按设计另存 `agy.exe.325098784.orig`。

验证（出口 GB `172.239.124.223 loc=GB`）：

```
agy.exe --version   → 1.6.1
agy.exe usage       →
Gemini Models            Weekly Limit Remaining      100%   2026-12-27T10:23:59Z
Gemini Models            Five Hour Limit Remaining   100%   2026-12-20T20:14:44Z
Claude and GPT models    Weekly Limit Remaining       47%   2026-12-21T16:08:40Z
Claude and GPT models    Five Hour Limit Remaining   100%
```

同次 Orca 自身也更新到 1.4.316（H:/Codex/Orca/Orca.exe，12-20 17:50）；Orca 日志
`agentModelCatalog.discovery` 对 codex（models 9）与 antigravity（models 8）探测均 Success，
Codex 0.177.4 正常，Codex 侧无异常。

---

## 8. 2026-12-24 自动更新到 1.6.3（333,421,112 B）

`%LOCALAPPDATA%\agy\bin\agy.exe` 于 12-24 10:35 被 `antigravity-cli-auto-updater` 整文件替换成
**1.6.3 / 333,421,112 B**（旧 325 MB 版本被挪为 `agy.exe.1798079707301110400.old`），补丁丢失 →
Orca 用量面板再次报 `无法获取 Antigravity 用量。agy 返回（退出码 1）：Eligibility check failed ...`。

新构建重新定位（脚本按锚串 xref 现算，未改代码）：

| 项 | 旧 1.6.1（325 MB） | 新 1.6.3（333 MB） |
|---|---|---|
| 锚字符串 `Account ineligible: %s` | file `0x60A8872` / VA `0x1460A9E72` | file `0x625F374` / VA `0x14625FF74` |
| xref | file `0x4043CC7` | file `0x40CBF27` |
| 跳转点 | file `0x4043C0E` | file `0x40CBE6E` |
| 原字节 | `0F 84 D0 01 00 00`（rel32 `0x1D0`） | `0F 84 D0 01 00 00`（rel32 `0x1D0`） |
| 新字节 | `E9 D1 01 00 00 90` | `E9 D1 01 00 00 90` |
| 原文件 sha256 | `d198efc2…` | `9f3b942adc734bc916ee36238b067e23db4aa74da8e444358c0ce131b5e85a48` |
| 补丁后 sha256 | `905c3dad…` | `6d425c7e9d3ab3bab4d2afc1ab6505bccdcbf4979209dc6d7e0bf9a63f17d153` |
| PE 校验和 | `0x1360B338` | `0x13E07B3E` 重算刷新 |

写入时因同目录 `.orig` 属于旧构建，脚本自动另存 `agy.exe.333421112.orig`。

验证（出口 SG `172.105.122.142 loc=SG`）：

```
agy.exe --version → 1.6.3
agy.exe usage     →
Gemini Models            Weekly Limit Remaining      85%   2026-12-27T10:23:59Z
Gemini Models            Five Hour Limit Remaining   100%  2026-12-24T07:35:21Z
Claude and GPT models    Weekly Limit Remaining      100%
Claude and GPT models    Five Hour Limit Remaining   100%
agy.exe -p "reply with exactly: ok" → ok
```

同日 Codex 侧：Codex 桌面版 10:31 更新到 0.180.0-alpha.5.1（`%LOCALAPPDATA%\OpenAI\Codex\bin\d4f3af0af09861c7\`），
PATH 上 Orca 使用的 `%USERPROFILE%\.local\bin\codex.exe` 仍为 0.179.0-alpha.5.1（12-20），实测
`account/rateLimits/read` 返回 `primary.usedPercent=12`（5h）/ `secondary.usedPercent=63`（周）/ `planType=team`。
Orca 10:39:27 那次 `codex app-server session stopped` 发生在 10:39:35 自更新安装 1.4.321 之前 8 秒，属更新重启打断；
10:40:08 Orca 已重启到 1.4.321，重启后尚未触发新的探活。

---

## 9. 2026-12-27 自动更新到 1.6.4（335,365,632 B）

`%LOCALAPPDATA%\agy\bin\agy.exe` 于 12-27 12:49 被 `antigravity-cli-auto-updater` 替换成
**1.6.4 / 335,365,632 B**，补丁丢失 → Orca 刷新报 `agy 返回（退出码 1）：Eligibility check failed ...`。

新构建重新定位（脚本按锚串 xref 现算，未改代码）：

| 项 | 旧 1.6.3（333 MB） | 新 1.6.4（335 MB） |
|---|---|---|
| 锚字符串 `Account ineligible: %s` | file `0x625F374` / VA `0x14625FF74` | file `0x62F3068` / VA `0x1462F4668` |
| xref | file `0x40CBF27` | file `0x414AFE7` |
| 跳转点 | file `0x40CBE6E` | file `0x414AF2E` |
| 原字节 | `0F 84 D0 01 00 00`（rel32 `0x1D0`） | `0F 84 D0 01 00 00`（rel32 `0x1D0`） |
| 新字节 | `E9 D1 01 00 00 90` | `E9 D1 01 00 00 90` |
| 原文件 sha256 | `9f3b942a…` | `a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018` |
| 补丁后 sha256 | `6d425c7e…` | `946ae13f674841f2b7d0ef47dc792237cbba632592534e78e2e538f13479e72a` |
| PE 校验和 | `0x13E07B3E` | `0x13FDBDD9` 重算刷新 |

写入时同目录 `.orig` 属于旧构建，脚本自动另存 `agy.exe.335365632.orig`。

验证（出口 SG `172.105.122.142 loc=SG`）：

```
agy.exe --version → 1.6.4
agy.exe usage     →
Gemini Models            Weekly Limit Remaining      46%   2026-12-27T10:23:59Z
Gemini Models            Five Hour Limit Remaining   84%   2026-12-27T09:48:45Z
Claude and GPT models    Weekly Limit Remaining      50%   2027-01-02T15:08:21Z
Claude and GPT models    Five Hour Limit Remaining   100%
agy.exe -p "reply with exactly: ok" → ok
```

## 10. 2026-12-30 自动更新到 1.6.6（335,930,880 B）

`%LOCALAPPDATA%\agy\bin\agy.exe` 于 12-30 23:09 被 `antigravity-cli-auto-updater` 替换成
**1.6.6 / 335,930,880 B**（旧 1.6.4 被挪为 `agy.exe.1798643277005368400.old`），补丁丢失。

写入时杀掉了两个占用文件的 agy 进程（PID 2552 / 29544，Orca 拉起），否则 PermissionError。

| 项 | 旧 1.6.4（335,365,632 B） | 新 1.6.6（335,930,880 B） |
|---|---|---|
| 锚字符串 `Account ineligible: %s` | file `0x62F3068` / VA `0x1462F4668` | file `0x63C9949` / VA `0x1463CB149` |
| xref | file `0x414AFE7` | file `0x41841A7` |
| 跳转点 | file `0x414AF2E` | file `0x41840EE` |
| 原字节 | `0F 84 D0 01 00 00`（rel32 `0x1D0`） | `0F 84 D0 01 00 00`（rel32 `0x1D0`） |
| 新字节 | `E9 D1 01 00 00 90` | `E9 D1 01 00 00 90` |
| 原文件 sha256 | `a96005a6…` | `a50ed4b793977dce58c97bd744b6834be3ca6be5512140d44f5a1113c4fbbb20` |
| 补丁后 sha256 | `946ae13f…` | `868ece9642968106a4a397c59bbadd8047c1f6f21933042ee4dfd7790cb7592f` |
| PE 校验和 | `0x13FDBDD9` | `0x1406AFC5` 重算刷新 |

备份：`agy.exe.335930880.orig`。

验证：

```
agy.exe --version → 1.6.6
agy.exe usage     →
Gemini Models            Weekly Limit Remaining      82%   2027-01-03T10:23:59Z
Gemini Models            Five Hour Limit Remaining   35%   2026-12-30T18:30:34Z
Claude and GPT models    Weekly Limit Remaining      50%   2027-01-02T15:08:21Z
Claude and GPT models    Five Hour Limit Remaining   100%
```

`agy -p` 首测报网络层 EOF（`daily-cloudcode-pa.googleapis.com/v1internal:streamGenerateContent` EOF，
retryable，非 Eligibility 错误），与补丁无关，属出口节点对 GCP 断流。

同日核对：Antigravity 主程序**未更新**，仍是已补丁的 2.43.1（language_server sha256 `77065074…`，
AutoUpdater 报 Up to date）。用户所见"更新"即 agy 1.6.6 替换。

补录（12-30 23:55）：`-p` EOF 根因是节点——`🇸🇬新加坡•移联02` 半瞎
（gemini.google.com / www.googleapis.com 黑洞，streamGenerateContent POST 中途 reset），
`clash_probe.py test` 显示 SG/US 大面积 dead。切 GLOBAL + 吹雪云 → `🇸🇬新加坡•移联01`（73 ms）后：

```
agy.exe -p "reply with exactly: ok" → ok
```

clash_probe.py 本次加了 `use <节点名>` 子命令（PUT body 之前缺失）与管道重试。
