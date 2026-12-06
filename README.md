# Antigravity Region Unlock

Antigravity（Electron 壳 + Go 编写的 `language_server.exe`）在收到服务端 `HTTP 403 LOCATION_NOT_ELIGIBLE` 后，会把当前 location 永久标记为 blocked，并在进程内关掉模型列表、实验开关、配额面板与账号 onboarding。本仓库提供可复用的定位脚本，把这个**客户端自锁**拆掉。

只改客户端分支，不改请求体、不改网络层、不注入进程。

---

## 支持版本

| 应用版本 | 二进制大小 | 状态 | 变更说明 |
|---|---|---|---|
| 2.38.0 | 219,926,168 B | 已验证 | [docs/CHANGELOG-antigravity-2.38.0.md](docs/CHANGELOG-antigravity-2.38.0.md) |
| 2.37.0 | 215,160,320 B | 已实测 | 旧偏移见 changelog 第 3.2 节 |

两点都实测过：同一份脚本在 2.37.0 原件上跑定位，四点全部命中，且 D 点自动识别出旧位移 `0f85f0000000`，不需要改代码。

脚本不写死偏移，其他版本只要没大改函数结构就能直接用；定位不唯一时脚本会报错退出，不会乱改。

---

## 文件

```
patch_win.py                          # 主脚本：定位 + 写入 + 回滚 + 刷新 PE 校验和
go_loc.py                             # PE 解析与 pclntab 还原（patch_win 的依赖）
docs/CHANGELOG-antigravity-2.38.0.md  # 完整变更说明（链路分析、补丁表、验证记录）
```

依赖：Python 3.8+，仅标准库，无需 pip install。

---

## 用法

```bash
# 0) 先退出应用，否则文件被占用（Windows）
taskkill /F /IM Antigravity.exe /T

# 目标文件（Windows 默认安装位置）
#   %LOCALAPPDATA%\Programs\antigravity\resources\bin\language_server.exe
# 装到别的盘就填实际路径，脚本吃绝对路径也吃相对路径

# 1) 只定位，不写入（先看命中的四个偏移是否唯一）
python patch_win.py "<...>/resources/bin/language_server.exe"

# 2) 写入（首次自动生成 language_server.exe.orig 备份，并重算 PE 校验和）
python patch_win.py "<...>/resources/bin/language_server.exe" --write

# 3) 回滚
python patch_win.py "<...>/resources/bin/language_server.exe" --restore
```

不确定路径就搜一下：

```powershell
Get-ChildItem "$env:LOCALAPPDATA\Programs" -Recurse -Filter language_server.exe | Select-Object FullName, Length
```

任何一点定位命中数 ≠ 1，脚本直接 `SystemExit`，不会误改。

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

## 常见报错

| 现象 | 原因 | 处理 |
|---|---|---|
| `pclntab 未找到` | 目标不是 Go 编译的 PE——拿错文件，或拿的是 Linux/Mac 版 | 确认路径指向 `resources\bin\language_server.exe`，且文件 100 MB 以上 |
| `AssertionError: B 入口序言不符` | 该文件已经打过补丁 | 无需处理；要重打先 `--restore` 再 `--write` |
| `xxx 命中 0 个，无法唯一定位` | 版本差异大，函数被改名或内联 | 提 issue 附 `version` 文件内容与二进制字节数 |
| `PermissionError: [WinError 32]` | 应用还在跑，文件被占用 | `taskkill /F /IM Antigravity.exe /T` 后再跑 |
| 打完起不来 | 四步中某步跨了指令边界（只可能发生在手改时） | `--restore` 回滚，然后把定位输出贴出来 |
| 过几天又失效 | 自动更新覆盖了 `language_server.exe`，`.orig` 也被清 | 重跑 `--write` |
| 打完后仍报 `403 Verify your account` | 账号验证未完成，与 location 无关 | 走账号短信验证，不在本补丁范围 |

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
- 只针对 Windows x64 PE。Linux 版是 ELF，函数结构一致但 `.text` 映射不同，未实测。

---

## 环境

Windows 10/11 x64 · Antigravity 2.38.0 / 2.37.0 · Go 1.28 构建的 `language_server.exe`（PE32+，ImageBase `0x140000000`，`.text` RVA `0x1000` / 文件偏移 `0x600`）。
