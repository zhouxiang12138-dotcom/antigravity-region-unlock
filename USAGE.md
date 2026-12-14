# 使用说明 · 从零到生效

这份文档面向"只想把它跑起来"的人。不需要懂 Go、不需要看反汇编，按顺序敲命令即可。

---

## 0. 先搞清楚它改了什么

Antigravity 的客户端是一个 Electron 外壳，真正干活的是一个 Go 写的命令行程序：

```
Antigravity.exe                        ← 外壳，负责开窗口
resources\bin\language_server.exe      ← 真身，负责登录、模型列表、实验、配额
```

当服务端对某个请求返回 `403 LOCATION_NOT_ELIGIBLE`（你这个地区不可用），`language_server.exe` 内部会做三件事：

1. 把一个标志位（2.40.0 为 `[对象+0x1B9]`，2.39.0 为 `[对象+0x199]`，2.38.0 为 `[对象+0x189]`，偏移随版本漂移）置 1，表示"本机所在地区被封"；
2. 这个标志一置，`isAICodeLocationBlocked()` 永远返回 true；
3. 所有读这个标志的地方——模型列表、实验开关、配额面板、账号 onboarding——一起关停。

**本工具只改第 1 步的分支逻辑**：让它永远不置位、置位后也读不到、onboarding 不再因 free-tier 不合格而短路。一共 4 个位置、19 个指令字节（2.38.0 为 15 字节）。标志位偏移不用你填，脚本从 `markAICodeLocationBlocked` 体内自动反推。

| 做什么 | 不做什么 |
|---|---|
| 改 `language_server.exe` 里的 4 处跳转 | 不改请求体、不改 User-Agent |
| 自动备份成 `.orig`，可一键回滚 | 不装代理、不劫持 DNS |
| 自动重算 PE 校验和 | 不改 `Antigravity.exe`、不动 `resources\app` 里的 JS |

一句话边界：**拆的是客户端自锁。** 服务端如果仍然逐条请求返回 403，那条请求本身还是失败；区别是不再"一条 403 连坐整个账号"，模型列表和 onboarding 不会一起死。

---

## 1. 前置条件

| 项 | 要求 | 怎么确认 |
|---|---|---|
| 系统 | Windows 10 / 11 x64 | — |
| Python | 3.8 以上，只用标准库，不用 pip 装任何东西 | `python --version` |
| Antigravity | 已安装并能启动过一次 | 开始菜单能搜到 |

`python --version` 报"不是内部或外部命令"就试 `py --version`；两个都没有，去 python.org 装一个（安装时勾 **Add python.exe to PATH**）。下文命令里的 `python` 换成 `py` 同样能用。

---

## 2. 准备文件

把仓库里这两个文件放在**同一个目录**（`patch_win.py` 会 `import go_loc`，分开放会直接报 `ModuleNotFoundError`）：

```
patch_win.py
go_loc.py
```

例如都放到 `D:\agpatch\`。

---

## 3. 找到要改的文件

默认安装路径（90% 的情况就是这里）：

```
C:\Users\<你的用户名>\AppData\Local\Programs\antigravity\resources\bin\language_server.exe
```

`AppData` 是隐藏目录，直接粘贴路径到资源管理器地址栏能进。找不到就用下面任一方法：

```bat
:: 方法 A：全盘搜（慢但确定）
where /r C:\ language_server.exe

:: 方法 B：从正在运行的进程反查（快）
:: 先启动 Antigravity，然后：
wmic process where "name='language_server.exe'" get ExecutablePath
```

> 注意区分：`G:\下载\Antigravity-x64\` 那种是 **Linux 版**（文件名就叫 `antigravity`，ELF 格式），本文命令只适用于 **Windows 版的 `language_server.exe`**（PE32+ 格式）。两者偏移不同，别混用。

---

## 4. 三步操作

### 第 1 步：退出应用

文件被进程占用时写入会失败（`PermissionError: [Errno 13]`）。必须先关干净：

```bat
taskkill /F /IM Antigravity.exe /T
```

`/T` 会连子进程（包括 `language_server.exe`）一起结束。任务管理器里确认没有 `Antigravity` 和 `language_server` 残留。

### 第 2 步：干跑，只看不改

```bat
cd /d D:\agpatch
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe"
```

正常输出长这样：

```
  标志位偏移 = [obj+0x1b9]
定位结果（文件偏移）:
  A  0x22ddfc0
  B  0x22dda40
  C  0x22dd834
  D  0x23bf2e3
         0x22ddfc0   493b6610 -> 31c0c390   isAICodeLocationBlocked 恒 false
         0x22dda40   493b6610 -> c3909090   markAICodeLocationBlocked 空转
         0x22dd834   e807020000 -> 0f1f440000   去掉 call mark（5 字节 NOP）
         0x23bf2e3   0f85b8010000 -> 660f1f440000   onboarding 忽略 ineligible
```

**这一步不写盘，随时可以跑。** 看到四行 `->` 就说明四个点都唯一定位到了，可以进第 3 步。

偏移 `0x22ddfc0` 这类数字在每次应用更新后都会变，**属正常现象**——脚本是靠函数名和指令特征现算的，不是写死的。所以别拿别人的偏移来对，只要四行都在、没有报错就够了。

### 第 3 步：写入

同一条命令加 `--write`：

```bat
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe" --write
```

输出：

```
备份 -> C:\...\resources\bin\language_server.exe.orig
已写入 19 字节改动，PE 校验和已刷新
```

首次运行会自动生成 `language_server.exe.orig`（约 220 MB），已存在则不覆盖——**这个 `.orig` 是你的后悔药，别删**。

### 第 4 步：启动应用

正常双击 Antigravity。首次启动可能比平时慢几秒（Electron 在重建缓存），不是出错。

---

## 5. 怎么确认真的生效了

三个层次，从弱到强：

**① 看字节（最直接）**

```bat
:: 读 A 点 4 个字节，应该是 31 c0 c3 90
powershell -c "$p='C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe'; $f=[IO.File]::OpenRead($p); $f.Position=0x22ddfc0; $b=@(0); $f.Read($b,0,4)|Out-Null; $b|%{'{0:x2}' -f $_} -join ' '; $f.Close()"
```

打印 `31 c0 c3 90` = A 点已改。打印 `49 3b 66 10` = 还是原版（没写上，或被更新覆盖了）。

**② 看脚本自检**

打完补丁后再跑一次干跑命令（不加 `--write`），会输出：

```
该文件已处于补丁状态（A 或 B 已是跳转/ret 字节），无需重复写入。
```

出现这句就证明改动在盘上。

**③ 看应用行为**

- 模型列表不再整片空白 / 不再显示"你所在地区不可用"
- 配额面板能打开，不是一直转圈
- onboarding 不再弹 `validation_url` 引导页

---

## 6. 回滚

```bat
taskkill /F /IM Antigravity.exe /T
python patch_win.py "C:\Users\31429\AppData\Local\Programs\antigravity\resources\bin\language_server.exe" --restore
```

输出 `已还原自 ...language_server.exe.orig`。还原是整文件覆盖，还原后 sha256 与官方原版完全一致（2.40.0）：

```
9120f81fc34ad378eabe75d378384c25397c9d8c1a58cc0de1538afad9e49489
```

回滚不受"已补丁"状态影响，不需要先恢复再跑定位。

没有 `.orig` 备份（比如被更新清掉了），只能重装覆盖：卸载重装 Antigravity，或从安装包重新解出该文件。

---

## 7. 应用更新之后

Antigravity 自动更新会**整个替换** `resources\bin\` 目录：补丁失效，`.orig` 大概率一起没了。

更新后的固定动作：

```bat
taskkill /F /IM Antigravity.exe /T
python patch_win.py "C:\...\resources\bin\language_server.exe"
python patch_win.py "C:\...\resources\bin\language_server.exe" --write
```

不用改脚本、不用等新版本——定位靠函数名 + 指令特征，大部分更新能直接命中。跨版本实测：

| 升级 | 标志位偏移 | 结果 |
|---|---|---|
| 2.37 → 2.38 | `0x189` 不变 | 四点全中，无需改脚本 |
| 2.38 → 2.39 | `0x189` → `0x199` | 字段偏移与 onboarding 判定函数都换了，改脚本后命中 |
| 2.39 → 2.40 | `0x199` → `0x1B9` | 字段偏移又换，脚本已改为自动反推，直接命中 |

只有两种情况需要改脚本：

1. 官方改了函数名（`isAICodeLocationBlocked` / `markAICodeLocationBlocked` / `observeAICodeHTTPRejection` / `ValidateAndOnboardAccount` 之一）；
2. 官方改了这一段的分支结构，使"指令特征"不再唯一。

这时脚本会明确报出是哪一点没命中（见下表），不会闷头乱改。

---

## 8. 另一条链路：`agy.exe`（CLI 与 Hub 用量页）

Antigravity 的 shell 之外还有一个独立 CLI，装在用户目录，**不受**应用目录更新逻辑管理，自己从 `antigravity-cli-auto-updater` 拉新版本：

```
C:\Users\<用户名>\.gemini\bin\agy.exe
```

它自己调 `cloudcode-pa` 的 `loadCodeAssist`。服务端回 `ineligibleTiers` 时，客户端直接：

```
error: Eligibility check failed: Your current account is not eligible for Antigravity,
because it is not currently available in your location.
```

并把这条会话判死。**Hub 里"用量"页就是调 `agy` 取配额的**，所以 `language_server.exe` 打完补丁、窗口里模型能出来，用量页仍会显示：

```
Antigravity usage is not available. agy reported (exit 1): Eligibility check failed: ...
```

这一层要用 `patch_agy.py`（**不需要** `go_loc.py`，单文件就跑）。

### 第 1 步：干跑

```bat
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe"
```

输出：

```
文件大小   300578048
sha256     85a60c2cec55903b16f21f604edf4e4959d0dfc27f1070f1bc5634651706ccb2
ImageBase  0x140000000
锚字符串   file 0x57c3860  va 0x1457c4a60
xref       file 0x3c4ade7
跳转点     file 0x3c4ad2e  原版 0f84 rel32=0x1d0
改动       0f84d0010000 -> e9d101000090
```

已打过会打印 `跳转点 file 0x3c4ad2e 已补丁` + `该文件已处于补丁状态，无需重复写入。`。

### 第 2 步：写入

```bat
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --write
```

首次自动备份为 `agy.exe.orig`（约 300 MB，别删）；若发现同名旧备份大小与当前文件不一致（`agy` 自己升过级），会另存 `agy.exe.<字节数>.orig`，避免回滚到错的版本。

### 第 3 步：验证

```bat
"%USERPROFILE%\.gemini\bin\agy.exe" -p "reply with exactly: ok"
"%USERPROFILE%\.gemini\bin\agy.exe" usage
```

- 补丁前：`error: Eligibility check failed: ... not currently available in your location.`
- 补丁后：`ok`

`agy usage` 就是 Hub"用量"页取的那份数据，补丁后应直接吐出表格（本机实测）：

```
Gemini Models            Weekly Limit Remaining      81%   2026-12-20T10:23:59Z
Gemini Models            Five Hour Limit Remaining   95%   2026-12-14T09:25:49Z
Claude and GPT models    Weekly Limit Remaining     100%
Claude and GPT models    Five Hour Limit Remaining  100%
```

出现这张表 = Hub 用量页的 `agy reported (exit 1)` 已经消失，刷新即可看到配额。

日志在 `%USERPROFILE%\.gemini\antigravity-cli\cli.log`，补丁后 `grep -c ineligible` 应为 0。

### 回滚

```bat
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --restore
:: 指定备份：--restore agy.exe.300578048.orig
```

### 这一处改的是什么

| 项 | 值 |
|---|---|
| 锚字符串 | `Account ineligible: %s`（全文件唯一） |
| 跳转点 | 文件 `0x3C4AD2E` / RVA `0x3C4B72E` |
| 原字节 | `0F 84 D0 01 00 00`（`je` 成功路径，条件为 ineligible） |
| 新字节 | `E9 D1 01 00 00 90`（`jmp` 成功路径 + `nop`） |
| 效果 | `loadCodeAssist` 返的 `ineligibleTiers` 被忽略，不再判死会话 |

`agy` 是 300 MB / 248 MB 级的 Go 程序，定位只做三次字符串与指令扫描，秒级完成。**`agy` 自动更新会覆盖补丁**（`agy.exe` 旁边留下 `agy.exe.<数字>.old`），更新后重跑一次 `--write` 即可。

---

## 9. 报错对照表

| 报错文案 | 含义 | 处理 |
|---|---|---|
| `ModuleNotFoundError: go_loc` | 两个 py 没放同目录 | 把 `go_loc.py` 复制到 `patch_win.py` 旁边 |
| `PermissionError: [Errno 13]` / `另一个程序正在使用此文件` | 进程没退干净 | `taskkill /F /IM Antigravity.exe /T`，任务管理器确认无残留 |
| `该文件已处于补丁状态…` | 已打过补丁 | 直接启动应用；要重打先 `--restore` |
| `A 入口序言不符` / `B 入口序言不符` | 函数入口不是预期的 Go 序言 | 版本结构变了，或文件不是 PE32+ 的 `language_server.exe` |
| `A 体内找不到 [rcx+0x…] 的读取` | B 里写标志位的那条指令形态变了，反推出偏移但 A 里读不到 | 版本大改，用 `pe_dump.py <exe> isAICodeLocationBlocked 80` 看结构 |
| `B 体内 \`mov byte [reg+disp32],1\` 命中 N 个` | 置位指令不再唯一 | 版本大改，同上先反汇编 |
| `C 点命中 0 个` / `C 点命中 N 个` | 找不到/找到多个 `call mark` | 版本改动，需重新分析 |
| `D 点锚（checkFreeTierEligibility / GetValidationUrl 调用）无法唯一定位` | onboarding 判定函数又换了 | 版本改动，需重新分析 |
| `xxx 原字节不符: ...` | 定位到了，但当前字节不是原始值 | 文件已被其他工具改过（汉化版、别的补丁） |
| `找不到备份 ...orig` | 尝试回滚但没备份 | 重装覆盖 |
| `AssertionError: b'.text'` | 文件不是 PE 格式 | 你指到了 Linux 版 `antigravity` 或别的文件 |
| `找不到锚字符串 'Account ineligible: %s'`（agy） | 新版改了日志文案 | 用 `strings`/`grep` 找新的 ineligible 日志行，改 `patch_agy.py` 顶部 `ANCHOR` |
| `锚字符串不唯一`（agy） | 该文案出现多次 | 换更长的上下文子串，或按 xref 只取 `.text` 内命中 |
| `锚字符串 xref 命中 N 个`（agy） | 引用该字符串的不止一处 `lea` | 版本结构变更，配合 `pe_dump.py` 看引用点 |
| `锚点前未找到 \`0F 84 rel32\`` | 条件跳转形态变了，且不是已补丁态 | `pe_dump.py <agy.exe> <锚点函数> 120` 看分支 |
| `找不到备份 ...orig`（agy） | 从未 `--write` 或备份被清 | 重装 Antigravity CLI，或从 `.gemini\bin\agy.exe.*.old` 取回 |

脚本设计原则：**任何一点定位命中数 ≠ 1，直接 `SystemExit` 退出，一个字节都不写。** 所以干跑报错是安全的，不会把文件改坏。

---

## 10. 常见问题

**Q：杀毒软件报毒 / 文件被拦？**
改过的 PE 校验和是脚本自己算的，与官方签名不匹配，部分杀软会拦。加信任即可。`.orig` 是官方原件，签名完好。

**Q：需要管理员权限吗？**
装在 `%LOCALAPPDATA%` 下不需要。装在 `C:\Program Files\` 下需要"以管理员身份运行"CMD。

**Q：改完还是要登录、还是要验证手机号？**
这套补丁不碰账号验证。`403 Verify your account` 是另一条链路（账号需要完成手机验证），和 location 无关，补丁不会帮你绕过它。

**Q：能不能不改文件，用代理？**
两回事。代理改变出口 IP，补丁拆客户端标志位。服务端仍按 IP 判地区时，代理是必要条件；客户端自锁是另一层，拆了它才不会因为一次 403 就把整个会话打死。两者可叠加。

**Q：补丁后模型列表出来了，但请求还是 403？**
说明服务端按 IP 拒。此时需要代理走合规出口 IP；补丁的作用是让"一次失败不等于永久关停"，不会凭空给出访问权。

**Q：`language_server.exe` 有 220 MB，脚本为什么几秒就跑完？**
只读该文件、解析节表和 pclntab，不会整文件反汇编。定位靠函数名索引，不是全量扫描。

**Q：能不能用在同一台机器的多个用户？**
每个用户目录下各有一份 `language_server.exe`，各自打各自的补丁。

**Q：卸载重装会不会留垃圾？**
补丁只在安装目录内新增一个 `.orig` 文件，卸载会一起清掉。没有注册表改动、没有服务、没有开机项。

---

## 11. 一页速查

```bat
:: 关应用
taskkill /F /IM Antigravity.exe /T

:: language_server.exe —— 看（不改）
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe"

:: language_server.exe —— 改
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe" --write

:: language_server.exe —— 撤回
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe" --restore

:: agy.exe（CLI / Hub 用量页）—— 看 / 改 / 撤回
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe"
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --write
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --restore

:: 生效验证
"%USERPROFILE%\.gemini\bin\agy.exe" -p "reply with exactly: ok"
"%USERPROFILE%\.gemini\bin\agy.exe" usage
```

命令执行顺序：**先 `language_server.exe`（4 点），再 `agy.exe`（1 点）**。两个文件分属不同更新通道，应用升级只影响前者，CLI 自更新只影响后者。

`%LOCALAPPDATA%` 在 CMD 里能直接展开；PowerShell 里用 `$env:LOCALAPPDATA`。
