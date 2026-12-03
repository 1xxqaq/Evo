# 安全政策 / Security Policy

感谢帮助提升 **Evo** 的安全性。如果你发现了安全漏洞或敏感边界风险，请通过私密渠道向维护者报告，协助我们在公开细节前完成修复。

## English Summary

- **Private reporting**: Please report vulnerabilities privately via [GitHub Security Advisories](https://github.com/Evo-Apex/Evo/security/advisories/new). Do **not** disclose unpatched vulnerabilities in public GitHub Issues, PRs, or the QQ group.
- **Anti-cheat boundary**: Evo is strictly read-only screen capture (`dxcam` / `mss` / WGC) plus read-only `videoconfig.txt`. Any code bypassing this boundary (memory reading/writing, DLL injection, overlays, global hooks, input simulation) is treated as a critical policy violation.

---

## 一、如何报告安全漏洞

请通过以下私密渠道提交报告：

- **GitHub Private Vulnerability Reporting**：前往 [Security Advisories](https://github.com/Evo-Apex/Evo/security/advisories/new) 新建私密漏洞报告。

**请勿**在公开的 GitHub Issue、Pull Request 或玩家 QQ 群中披露未修复的漏洞细节或可利用 PoC。

一份高质量的报告建议包含：
- 受影响的 Evo 版本号（或提交 SHA）与部署组件（客户端 / `server/*` 服务端）。
- 涉及的文件路径与代码位置（如 `code/updater.py` 或 `server/account/worker.js`）。
- 清晰可复现的步骤、触发条件及潜在安全影响说明。
- 如果涉及日志或截图，请先按 [PRIVACY.md](PRIVACY.md) 遮盖个人账号名、邮箱、Token 或其他玩家的 ID。

---

## 二、Evo 的信任模型与安全边界

Evo 包含运行在玩家本地 Windows 桌面环境中的客户端，以及部署在 Cloudflare Workers 的公开源码服务端。我们重点保护以下安全边界：

1. **防反作弊安全边界（「只看不动」红线）**：
   - 客户端仅通过 Windows 被动接口截取屏幕（`dxcam` / `mss` / WGC）并只读 Apex 的 `videoconfig.txt`。
   - 任何向游戏进程注入代码、读写内存、绘制游戏内浮层、模拟键鼠输入或注册全局钩子的改动或绕过路径均被视为严重违规。
2. **本地凭证与敏感文件隔离**：
   - 第三方或 Evo 账号本地登录凭证通过 `code/secret_store.py` 加密存储在用户数据目录（如 `bilibili_login.bin`、`douyu_login.bin`、`account_login.bin`），Mirror酱 CDK 仅保存于 `settings.json` 且不写入运行日志。
   - 破坏本地凭据保护、把本地 Token/CDK/邮箱/Cookie 泄漏到运行日志（`logs/evo.log`）或外传接口的问题属于高优先安全范围。
3. **自动更新与外部二进制调用**：
   - 客户端一键更新依赖 `latest.json` 中的 SHA-256 校验与受控路径替换（`code/update_check.py`、`code/updater.py`、`code/mirrorchyan.py`），并附带精简版 OBS / FFmpeg。
   - 绕过更新包哈希校验、任意路径写入/覆盖、外部输入导致的命令注入或未授权二进制执行属于高危漏洞范围。
4. **本地桌面面板（Flask + `pywebview`）**：
   - 本地服务应仅绑定本机回环地址，并通过 `pywebview` JS-to-Python 暴露面控制可执行操作（注意以下划线开头的方法暴露约束，见 `docs/PR_review.md`）。
   - 允许网页内容触发未授权本地命令执行、任意文件读写或跨站/本地提权，以及面板自身跨站脚本（XSS）、点击劫持（`frame-ancestors` / `X-Frame-Options` 防护缺失）或跨站 GET/CSRF 防护缺失等问题均在接收范围内。
5. **服务端接口（`server/account/`、`server/pool/`、`server/community/`、`server/stats/`、`server/team/`）**：
   - 包括邮箱验证码登录与换绑、云备份读写权限隔离（D1 / R2）、管理后台鉴权（`server/team/`）、输入校验绕过，以及限流/配额绕过与并发鉴权竞态等信任边界问题。

---

## 三、范围外（Out of Scope）说明

以下情况通常不属于本安全响应渠道的漏洞范围（如有改进建议欢迎提交常规 Issue）：

- **Windows SmartScreen / 杀毒软件误报**：未签名预览版可执行文件触发的通用系统安全提示（代码签名相关计划见 `README.md` 与 `docs/底座.md`）。
- **EA Javelin 反作弊策略变更**：游戏厂商反作弊规则本身的变化（在 Evo 仍严格遵守「只看不动」的前提下）。
- **玩家自行配置外部 OBS 捕获方式**：当玩家主动选择由自己的 OBS 录屏并自行开启「游戏捕获」时，相关注入行为由玩家自身 OBS 配置决定，不在 Evo 控制范围内。
- **理论性或无实际利用路径的静态扫描告警**（例如在纯只读本地配置上的无影响提示）。

---

## 四、提交日志与素材时的脱敏注意

由于 `logs/evo.log` 可能包含 Windows 本地路径（含用户名）以及你自己的游戏名，截图可能包含同局其他玩家的游戏名，在提交公开 Issue 或私密安全报告前请参考 [PRIVACY.md](PRIVACY.md) 做好脱敏处理。
