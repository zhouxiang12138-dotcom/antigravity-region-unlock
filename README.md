# Antigravity Region Unlock

Antigravity（Electron 壳 + Go 编写的 `language_server`）在收到服务端 `HTTP 403 LOCATION_NOT_ELIGIBLE` 后，会把当前 location 永久标记为 blocked，并在进程内关掉模型列表、实验开关、配额面板与账号 onboarding。本仓库提供可复用的定位脚本，把这个**客户端自锁**拆掉。

只改客户端分支，不改请求体、不改网络层、不注入进程。

---

## 支持版本

| 应用版本 | 二进制大小 | 状态 | 变更说明 |
|---|---|---|---|
| 2.43.1 | 256,059,616 B | 已验证 | [docs/CHANGELOG-antigravity-2.43.1.md](docs/CHANGELOG-antigravity-2.43.1.md) |
| 2.43.0 | 256,059,136 B | 已验证 | [docs/CHANGELOG-antigravity-2.43.0.md](docs/CHANGELOG-antigravity-2.43.0.md) |
| 2.42.0 | 251,691,160 B | 已验证 | [docs/CHANGELOG-antigravity-2.42.0.md](docs/CHANGELOG-antigravity-2.42.0.md) |
| 2.11.0 | 239,346,328 B | 已验证 | [docs/CHANGELOG-antigravity-2.11.0.md](docs/CHANGELOG-antigravity-2.11.0.md) |
| 2.40.0 | 230,495,896 B | 已验证 | [docs/CHANGELOG-antigravity-2.40.0.md](docs/CHANGELOG-antigravity-2.40.0.md) |
| 2.39.0 | 223,221,400 B | 已验证 | [docs/CHANGELOG-antigravity-2.39.0.md](docs/CHANGELOG-antigravity-2.39.0.md) |
| 2.38.0 | 219,926,168 B | 已验证 | [docs/CHANGELOG-antigravity-2.38.0.md](docs/CHANGELOG-antigravity-2.38.0.md) |
| 2.37.0 | 215,160,320 B | 已验证 | 旧偏移见 2.38.0 changelog 第 3.2 节 |

新版可直接跑脚本重新定位，不依赖上表偏移。

---

## 文件

```
patch_win.py                          # 主脚本：language_server.exe 4 点（定位 + 写入 + 回滚 + PE 校验和）
patch_agy.py                          # agy CLI（.gemini/bin/agy.exe）1 点：跳过 loadCodeAssist 资格判定
patch_linux.py                        # Linux / 麒麟版：ELF 二进制（language_server 4 点 + agy 1 点），纯标准库
go_loc.py                             # PE 解析与 pclntab 还原（patch_win 的依赖）
pe_dump.py                            # 可选：反汇编指定函数，升级后排查结构用
USAGE.md                              # 完整使用说明（找路径、干跑、写入、回滚、报错对照）
docs/CHANGELOG-antigravity-2.43.1.md  # 最新变更说明（结构差异、补丁表、验证记录）
docs/CHANGELOG-antigravity-2.43.0.md  # 更早版本
docs/CHANGELOG-antigravity-2.42.0.md  # 更早版本
docs/CHANGELOG-antigravity-2.11.0.md  # 更早版本
docs/CHANGELOG-antigravity-2.40.0.md  # 更早版本
docs/CHANGELOG-agy-cli-region.md      # agy CLI 补丁说明（Windows）
docs/linux-agy-cli.md                 # Linux：agy CLI 1.6.7 安装 / 补丁落点 / AGY_UNIFIED_LOGIN 登录坑 / 验证
docs/CHANGELOG-antigravity-2.39.0.md  # 更早版本
docs/CHANGELOG-antigravity-2.38.0.md  # 更早版本
```

依赖：Python 3.8+，仅标准库。

---

## 两个二进制，两条链路

```
%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe   → patch_win.py
%USERPROFILE%\.gemini\bin\agy.exe                                       → patch_agy.py
```

- `language_server.exe`：Hub / IDE 后端。4 点补丁拆掉"一次 403 就把模型列表、实验、配额、onboarding 全关"的自锁。
- `agy.exe`：CLI。自己调 `loadCodeAssist`，服务端返 `ineligibleTiers` 就 `Eligibility check failed` 并判死会话；Hub 的"用量"页就是调它取配额，所以用量刷新失败要打这个补丁。

```bash
# agy CLI
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe"
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --write
python patch_agy.py "%USERPROFILE%\.gemini\bin\agy.exe" --restore

# language_server
python patch_win.py "%LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe" --write
```

agy 补丁：`file 0x3C4AD2E` 的 `0F 84 D0 01 00 00` → `E9 D1 01 00 00 90`（6 字节），
锚点是 `Account ineligible: %s` 字符串的唯一 xref。详见 [docs/CHANGELOG-agy-cli-region.md](docs/CHANGELOG-agy-cli-region.md)。

验证（补丁前为 `error: Eligibility check failed: ...`，补丁后为 `ok`）：

```bash
"%USERPROFILE%\.gemini\bin\agy.exe" -p "reply with exactly: ok"
"%USERPROFILE%\.gemini\bin\agy.exe" usage     # Hub 用量页取的就是这份数据
```

`agy` 有独立更新通道（`antigravity-cli-auto-updater`），自动更新会把 `agy.exe` 整个换掉、旁边留一份 `agy.exe.<数字>.old`：**每次版本变化后重跑一次 `--write`**，脚本按锚字符串重新定位，偏移不用手改。备份若与当前文件大小不一致（即备份属于旧构建），脚本会自动改存 `agy.exe.<字节数>.orig`，避免回滚到错版本。

---

## 用法

不熟悉流程先看 [USAGE.md](USAGE.md)，含路径查找、报错对照与更新后重打。

```bash
# 0) 先退出应用，否则文件被占用
taskkill /F /IM Antigravity.exe /T

# 目标文件
#   %LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe

# 1) 只定位，不写入（先看命中的四个偏移是否唯一）
python patch_win.py "<...>/resources/bin/language_server.exe"

# 2) 写入（首次自动生成 language_server.exe.orig 备份，并重算 PE 校验和）
python patch_win.py "<...>/resources/bin/language_server.exe" --write

# 3) 回滚（整文件覆盖回 .orig，不受已补丁状态影响）
python patch_win.py "<...>/resources/bin/language_server.exe" --restore
```

任何一点定位命中数 ≠ 1，脚本直接 `SystemExit`，不会误改。对已打过补丁的文件再跑，会给出明确提示而不是"序言不符"。

---

## Linux（CachyOS / 银河麒麟 Kylin / Arch / Ubuntu 等发行版）

`patch_linux.py` 处理 Linux 发行包（tar.gz / deb 解包）里的 **ELF x86-64** 二进制，逻辑与
Windows 版完全一致（同一套 Go pclntab 定位），ELF 无需重算校验和，纯 Python 标准库：

```bash
# 0) 退出 Antigravity（写正在运行的二进制会报 Text file busy）
pkill -f "antigravity|language_server" || true

# 1) 探测本机安装路径
python3 patch_linux.py --find

# 2) 干跑定位（不改文件）
python3 patch_linux.py <安装目录>/resources/bin/language_server

# 3) 写入（自动备份 language_server.orig；/opt 等系统目录需 sudo）
sudo python3 patch_linux.py <安装目录>/resources/bin/language_server --write

# 4) agy CLI（官方安装器默认装到 ~/.local/bin/agy；以 `which agy` 为准）
python3 patch_linux.py ~/.local/bin/agy --write

# 回滚
python3 patch_linux.py <路径> --restore
```

常见安装位置：`/opt/antigravity/`、`/usr/share/antigravity/`、`~/antigravity/`（tar.gz 解压目录）、
`~/Downloads/Antigravity-*/`；数据目录 `~/.config/Antigravity/`。
ELF 上的偏移同样现算，不依赖 Windows 表里的数值；脚本同时支持 PE 输入（可在 Windows 上交叉验证）。

### Linux 上的 agy CLI 与登录（1.6.7 实测）

官方 CLI 安装：`curl -fsSL https://antigravity.google/cli/install.sh | bash`（装到 `~/.local/bin/agy`）。
打补丁后**首次登录要关掉 unified login**，否则 `agy login` 走另一条新流程、仍会被资格检查拦下：

```bash
# 1 点补丁（锚字符串 Account ineligible: %s 的唯一 xref → 0F 84 → E9 rel+1 90）
python3 patch_linux.py ~/.local/bin/agy --write

# 登录：切回旧 OAuth 流程（AGY_UNIFIED_LOGIN 默认开；无浏览器可加 --no-browser 贴授权码）
AGY_UNIFIED_LOGIN=0 agy login

# 验证（之后不用再带 AGY_UNIFIED_LOGIN）
agy usage                              # 配额表
agy -p "reply with exactly: ok"        # -> ok
```

登录态存在桌面 keyring（KWallet / Secret Service）；之后直接启动 Antigravity 桌面 App，`language_server`
会复用这份凭据、跳过 `plan_discovery_consumer` 全新登录。防自更新：`export AGY_CLI_DISABLE_AUTO_UPDATE=1`。
完整落点偏移 / sha256 / 流程对比（unified vs legacy）见 [docs/linux-agy-cli.md](docs/linux-agy-cli.md)。

---

## 补丁做了什么（v2.43.1）

| 点 | 文件偏移 | 原字节 | 新字节 | 效果 |
|---|---|---|---|---|
| A | `0x2477C60` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` 恒返回 false |
| B | `0x24776E0` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret` |
| C | `0x24774D4` | `E8 07 02 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 不再调 mark |
| D | `0x2588F83` | `0F 85 CE 03 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `checkFreeTierEligibility` 提前判不合格 |

共 19 个指令字节（文件级差异 17 字节，含 PE 校验和字段 2 字节）。标志位 `[obj+0x1B9]`（2.43.1 / 2.43.0 未漂移，四点偏移与 2.43.0 相同）。

```
原文件 sha256  4983d9bda866057ad119e6635f268eeb1f0a6fa26d7155a703d3ca7b58152674
补丁后 sha256  7706507475f2d3dc991a9d4442e8f70611b2815b94f0d88008ed7b8d133e96be
PE 校验和      0x0F43E4B0 -> 0x0F437ECF
```

旧版偏移与 sha256 见对应 changelog。

---

## 定位原理

偏移每次更新都会变，所以不写死偏移，分两层定位：

1. **函数入口**：解析 PE 节表 → 扫 `0xFFFFFFF1` 魔数找到 pclntab → 读 `nfunc / textStart / funcnametab / pclntab` 字段 → 遍历 functab 还原全部函数名与入口偏移（v2.43.1 共 268,619 个函数项）。
2. **函数体内**：
   - A/B 用 Go 序言 `49 3B 66 10`。
   - **标志位偏移不硬编码**：在 `markAICodeLocationBlocked` 体内扫 `C6 /0 (mod=10) disp32 imm8` 且 `imm8==1`（`mov byte [reg+disp32],1`），取唯一命中的 disp32；再拿它到 A 体内校验存在 `0F B6 /0 (mod=10) disp32`。字段 2.37 `0x189` → 2.39 `0x199` → 2.40 `0x1B9`，怎么漂都自洽。
   - C 扫 `E8 rel32` 且解析目标等于 B 入口、后续字节为 `31 C0 C9 C3`。
   - D 用**语义锚点**：先找 `ValidateAndOnboardAccount` 体内唯一一处 `call checkFreeTierEligibility`（旧版回退到 `call (*IneligibleTier).GetValidationUrl`），再取其后第一处 `48 85 C0 0F 85 rel32`。判定函数换名、jne 位移变化都不失效；锚点全废时兜底为整函数唯一一处 `48 85 C0 0F 85`。

搜索上界取"到下一个函数入口"，不跨函数误命中。

---

## 日志里会看到什么

```
Starting app (v2.43.1) with dynamic port…
Spawning: …\resources\bin\language_server.exe --standalone --subclient_type hub …
[AuthBootstrap] Loading Hub window URL: https://127.0.0.1:53566/
[AutoUpdater] Update for version 2.43.1 is not available (latest version: 2.43.1)
[auth-status] rpc=get_auth_status valid=true
```

---

## 边界

- 拆的是**客户端自锁**。服务端若仍对某条请求逐次返回 `403 LOCATION_NOT_ELIGIBLE`，该请求本身依然失败；区别是不再连坐整个账号，onboarding 也不再被短路。
- `403 Verify your account` 属于账号验证状态，与 location 是两条独立链路，不在本补丁范围内。
- `agy` 补丁只让客户端忽略 `ineligibleTiers` 这一段判定，不做账号伪装、不改 `authMethod`、不伪造 `quotaProject`；服务端若对该账号全面拒服务，CLI 里的实际推理请求仍会失败。
- 应用自动更新会覆盖 `language_server.exe` 并清掉 `.orig`，升级后重跑 `--write`；`agy.exe` 走独立自更新，同理重跑 `patch_agy.py --write`。

---

## 环境

Windows 10/11 x64 与 Linux x64（CachyOS / 银河麒麟 Kylin / Arch / Ubuntu，ELF 或 PE32+）· Antigravity 2.43.1 / 2.43.0 / 2.42.0 / 2.40.0 / 2.39.0 / 2.38.0 / 2.37.0 · Go 构建的 `language_server.exe`（PE32+，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600`）。
