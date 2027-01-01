# Linux 上的 Antigravity CLI（`agy`）与登录

> 适用：Linux x64（glibc）· 官方 `agy` CLI **1.6.7**（2027-01-01 实测）
> 对应脚本：[`patch_linux.py`](../patch_linux.py)（1 点补丁，锚字符串 `Account ineligible: %s`）
> 同源记录：Windows 版见 [CHANGELOG-agy-cli-region.md](CHANGELOG-agy-cli-region.md)

---

## TL;DR

```bash
# 1. 安装官方 CLI（默认装到 ~/.local/bin/agy）
curl -fsSL https://antigravity.google/cli/install.sh | bash

# 2. 打 1 点补丁（先干跑看命中，再写入）
python3 patch_linux.py ~/.local/bin/agy
python3 patch_linux.py ~/.local/bin/agy --write

# 3. 登录（关键：先关掉 unified login，否则会被资格检查拦下）
AGY_UNIFIED_LOGIN=0 agy login            # 或加 --no-browser 手动贴授权码
#   Signed in as you@example.com.

# 4. 验证（之后默认环境即可，不用再带 AGY_UNIFIED_LOGIN）
agy usage                               # 返回配额表
agy -p "reply with exactly: ok"         # -> ok
```

登完这一次之后，同一桌面会话里直接启动 Antigravity 桌面 App 即可 —— `language_server` 会复用
`agy` 的登录态，跳过之前失败的 plan discovery。

---

## 1. 安装

```bash
curl -fsSL https://antigravity.google/cli/install.sh | bash
```

安装脚本会查 `https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_amd64.json`，
把 `cli_linux_x64.tar.gz` 解包后安装为 `~/.local/bin/agy`（`--dir` 可改目录）。
也可以手动核对：

| 项 | 1.6.7 实测值 |
|---|---|
| 包 URL | `https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.7-6098544143237120/linux-x64/cli_linux_x64.tar.gz` |
| 包 sha512 | `2de21550d8eebf98b21e7c5bbb430dadece3dc66a1ae021cab3feeab2fe42b76fc5729f446f4d7158f645225034b78465dcbdbcda4b7cab20500744de58fba6b` |
| 解压产物 | 单个 ELF x86-64 PIE：`antigravity`，378,856,448 B（安装器改名为 `agy`） |

常用子命令：`agy login` / `agy logout` / `agy usage` / `agy models` / `agy -p "..."` / `agy --hub`（本地 Web UI）/ `agy acp`（ACP stdio）。

---

## 2. 补丁落点（1.6.7）

`patch_linux.py` 按锚字符串的唯一 RIP 相对引用回溯 `0F 84 rel32`，不写死偏移：

| 项 | 值 |
|---|---|
| 原文件 sha256 | `aecc6f5f38c7b8176a3b8ce4e5bf43f400a07a23d81cd892cb24cfcf73ab2eb6` |
| 补丁后 sha256 | `b0feaeaae9fe812b28dc8bca39516888df4f1ba488de960aec2a6acbe1d6c8f2` |
| 锚字符串 `Account ineligible: %s` | file `0x9356c40`（全文件唯一） |
| xref（`lea`） | file `0xe1ee0c7` |
| 跳转点（file） | `0xe1ee00e`：`0F 84 D0 01 00 00`（`je +0x1D0`） |
| 改动 | `0F 84 D0 01 00 00` → `E9 D1 01 00 00 90`（无条件 `jmp`，因 `E9` 短 1 字节所以 rel+1，目标不变） |
| 所在函数 | `backend.(*ServerBackend).handleAuthResult.func1`（Go text 基址 `0xA206080`） |
| 脚本行为 | 首次写入自动备份同目录 `agy.orig`；`--restore` 可还原 |

与 Windows 版 agy 补丁字节模式完全一致（`0F 84 D0 01 00 00 → E9 D1 01 00 00 90`），只是偏移不同。

---

## 3. 关键坑：`agy login` 默认走 unified login，补丁点覆盖不到

1.6.7 的登录有两条流程，由环境变量 **`AGY_UNIFIED_LOGIN`** 切换（二进制里
`newUnifiedCLITokenStorage` 入口先调 `env.IsOnOrDefault("AGY_UNIFIED_LOGIN", 1)`，**默认开**）：

| | unified login（默认） | legacy OAuth（`AGY_UNIFIED_LOGIN=0`） |
|---|---|---|
| OAuth client_id | `884354919052-…` | `1071006060591-…` |
| scope | `.../auth/flexible-api` | `cloud-platform`、`userinfo.email/profile`、`cclog`、`experimentsandconfigs`、`aicode`、`openid` |
| 是否经过 1 点补丁 | **否** | **是**（`handleAuthResult.func1`） |
| 结果 | 全新登录报 `Error: Your current account is not eligible for Antigravity, because it is not currently available in your location.`，token 不落盘，随后 `login --status` 仍 `not signed in` | 登录成功，`Signed in as you@example.com.`，token 写入桌面 keyring（KWallet / Secret Service） |

unified login 的调用链（pclntab 还原 + objdump 标注）：

```
CompleteUnifiedLogin (0xE1D60A0)
  → applyUnifiedOAuthResult (0xE1D25E0)
  → DiscoverUnifiedPlans (0xE1D2CE0)
      → backend.discoverUnifiedPlans (0xE1D6C20)
          → authclient.DiscoverUnifiedPlans (0xD6EEB00)
              → discoverUnifiedPlanDecision (0xD6D31A0)
                  → resolvePlansForKind (0xD6D68C0) / automaticPlanForKind (0xD6D4AA0)
  → CommitUnifiedPlan (0xE1D3440)
```

`resolvePlansForKind` / `automaticPlanForKind` 与 `language_server` 里 plan discovery 是同一套逻辑；
服务端返回 ineligible / 空 license 列表时决策失败，login 直接中止，因此单点补丁（只管 `handleAuthResult`）救不了它。
**绕法不是继续改它，而是把登录切回 legacy 流程：**

```bash
AGY_UNIFIED_LOGIN=0 agy login
# 或无浏览器环境：
AGY_UNIFIED_LOGIN=0 agy login --no-browser   # 打印 URL，浏览器授权后把回调 URL / 授权码贴回
```

登录成功后 token 已持久化（Linux 桌面在 keyring），后续 `agy usage` / `agy -p` / 桌面 App 都**不需要**再带该环境变量。

---

## 4. 验证（1.6.7 实测）

```
$ agy login --status
Signed in as you@example.com (Google OAuth).

$ agy usage
Gemini Models      Weekly Limit Remaining      74%   2027-01-03T10:23:59Z
Gemini Models      Five Hour Limit Remaining   97%   2027-01-01T09:46:02Z
Claude and GPT models  Weekly Limit Remaining  50%   2027-01-02T15:08:21Z
Claude and GPT models  Five Hour Limit Remaining 100%

$ agy -p "reply with exactly: ok"
ok
```

（配额百分比是当时账号的实时值，仅作格式示例。）

---

## 5. 桌面 App 复用登录态

`agy` 登录之后，直接启动 Antigravity 桌面 App（Windows 是 `language_server.exe`，Linux 是解包后的
`resources/bin/language_server`）即可打开并正常使用：`language_server` 与 `agy` 共用 `~/.gemini/` 下的登录态，
`has_auth_token=true` → `Auth succeeded`，**跳过之前必败的 `plan_discovery_consumer` 全新登录路径**。

- 若桌面 App 还需要代理才能连 Google，继续用带 `HTTP(S)_PROXY` 的启动器启动（不要给 App 传 `--no-sandbox` 于解包版）。
- `language_server` 那 4 点客户端自锁补丁仍建议保留（拆掉 `isAICodeLocationBlocked` 等客户端自锁）。

---

## 6. 自动更新

`agy` 有独立自更新通道（`antigravity-cli-auto-updater`），每次版本变化会把 `~/.local/bin/agy` 整个换掉、
补丁丢失。两种防法任选：

```bash
# 推荐：关闭自更新（fish 写 universal 变量）
export AGY_CLI_DISABLE_AUTO_UPDATE=1
# fish: set -Ux AGY_CLI_DISABLE_AUTO_UPDATE 1

# 更新后重打（脚本按锚串现算偏移，版本漂移不用手改；旧备份按大小另存 agy.<字节数>.orig）
python3 patch_linux.py ~/.local/bin/agy --write
```

若新版本改了 `Account ineligible: %s` 文案或结构，脚本会报 `锚字符串命中 0 个` / `锚点前未找到 0F 84 rel32`，
需要重新按新构建分析。

---

## 7. 边界

- 补丁只让客户端忽略 `ineligibleTiers` / 不发 `Eligibility check failed`，不做账号伪装、不改 `authMethod`、不伪造 `quotaProject`、不改请求体与网络层。
- 服务端若对某条推理请求单独返 `403 LOCATION_NOT_ELIGIBLE`，该请求本身仍会失败。
- `403 Verify your account` 是账号验证状态，与 location 独立，不在本补丁范围。
- 账号资格与地区归属由 Google 判定，本项目只拆客户端自锁；使用前请自行评估相关条款与风险。
