# Antigravity Region Unlock

Antigravity（Electron 壳 + Go 编写的 `language_server.exe`）在收到服务端 `HTTP 403 LOCATION_NOT_ELIGIBLE` 后，会把当前 location 永久标记为 blocked，并在进程内关掉模型列表、实验开关、配额面板与账号 onboarding。本仓库提供可复用的定位脚本，把这个**客户端自锁**拆掉。

只改客户端分支，不改请求体、不改网络层、不注入进程。

---

## 支持版本

| 应用版本 | 二进制大小 | 状态 | 变更说明 |
|---|---|---|---|
| 2.38.0 | 219,926,168 B | 已验证 | [docs/CHANGELOG-antigravity-2.38.0.md](docs/CHANGELOG-antigravity-2.38.0.md) |
| 2.37.0 | 215,160,320 B | 已验证 | 旧偏移见 changelog 第 3.2 节 |

新版可直接跑脚本重新定位，不依赖上表偏移。

---

## 文件

```
patch_win.py                        # 主脚本：定位 + 写入 + 回滚 + 刷新 PE 校验和
go_loc.py                           # PE 解析与 pclntab 还原（patch_win 的依赖）
USAGE.md                            # 完整使用说明（找路径、干跑、写入、回滚、报错对照）
docs/CHANGELOG-antigravity-2.38.0.md  # 完整变更说明（链路分析、补丁表、验证记录）
```

依赖：Python 3.8+，仅标准库。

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

## 补丁做了什么（v2.38.0）

| 点 | 文件偏移 | RVA | 原字节 | 新字节 | 效果 |
|---|---|---|---|---|---|
| A | `0x2E75FE0` | `0x2E769E0` | `49 3B 66 10` | `31 C0 C3 90` | `isAICodeLocationBlocked()` 恒返回 false |
| B | `0x2E75B20` | `0x2E76520` | `49 3B 66 10` | `C3 90 90 90` | `markAICodeLocationBlocked()` 整函数 `ret` |
| C | `0x2E75991` | `0x2E76391` | `E8 8A 01 00 00` | `0F 1F 44 00 00` | `observeAICodeHTTPRejection` 不再调 mark |
| D | `0x338720A` | `0x3387C0A` | `0F 85 23 01 00 00` | `66 0F 1F 44 00 00` | onboarding 不再因 `ineligibleTier.validation_url` 提前判不合格 |

共 15 个指令字节（文件级差异 17 字节，含 PE 校验和字段 2 字节）。

```
原文件 sha256  4faa9277c25164c81036012c6aa1c8ebfa49e1aa482f51a0ba64cd5ef0bf9fd4
补丁后 sha256  af88a12bcc2260163aa62558b4cf2b9929dcca88d52dcdfaec3955db9c6abf8f
PE 校验和      0x0D1C3EB9（写入后重算，自洽）
```

---

## 定位原理

偏移每次更新都会变，所以不写死偏移，分两层定位：

1. **函数入口**：解析 PE 节表 → 扫 `0xFFFFFFF1` 魔数找到 pclntab → 读 `nfunc / textStart / funcnametab / pclntab` 字段 → 遍历 functab 还原全部函数名与入口偏移（v2.38.0 共 240,335 个函数）。
2. **函数体内**：A/B 用 Go 序言 `49 3B 66 10` + 函数体读 `[rcx+0x189]` 双重判据；C 扫 `E8 rel32` 且解析目标等于 B 入口；D 用**语义锚点**——先找函数内唯一一处对 `(*IneligibleTier).GetValidationUrl` 的调用，再在其后 0x500 字节内取第一处 `48 85 C0 0F 85 rel32`，因此 jne 位移从 `0xF0` 变成 `0x123` 也不失效。

---

## 日志里会看到什么

```
Starting app (v2.38.0) with dynamic port…
Spawning: …\resources\bin\language_server.exe --standalone --subclient_type hub …
[AuthBootstrap] Loading Hub window URL: https://127.0.0.1:53566/
[AutoUpdater] Up to date (2.38.0)
[auth-status] rpc=get_auth_status valid=true
```

---

## 边界

- 拆的是**客户端自锁**。服务端若仍对某条请求逐次返回 `403 LOCATION_NOT_ELIGIBLE`，该请求本身依然失败；区别是不再连坐整个账号，onboarding 也不再被 `validation_url` 短路。
- `403 Verify your account` 属于账号验证状态，与 location 是两条独立链路，不在本补丁范围内。
- 应用自动更新会覆盖 `language_server.exe` 并清掉 `.orig`，升级后重跑 `--write`。

---

## 环境

Windows 10/11 x64 · Antigravity 2.38.0 / 2.37.0 · Go 1.28 构建的 `language_server.exe`（PE32+，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600`）。
