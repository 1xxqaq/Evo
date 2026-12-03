<!--
PR 标题推荐格式：type(scope): <简要中文或英文说明>（也兼容项目既有格式：<模块>：<说明>）
允许的 type：feat | fix | perf | refactor | test | docs | build | ci | chore
推荐的 scope：model | ocr | panel | core | recording | server | cloud | release | docs | github | tests
示例：fix(panel): 修复设置页按钮错位 / feat(ocr): 新增 21:9 结算页识别适配 / 战绩页：修复按赛季筛选时的空值处理
-->

## 改动说明 / Summary

<!-- 简述本次 PR 改了什么、为什么这样改，以及对应的问题背景。 -->

## 关联 Issue 或反馈 / Related Issue

<!-- 对应 GitHub Issue 或反馈板编号（如 Fixes #17 / 反馈板 #77）；无则留空或删去。 -->

- 关联：

## 改动类型与范围 / Change Type & Scope

<!-- 填写对应的类型与模块（如 type: fix，area: panel；安全漏洞请先按 SECURITY.md 私密上报）。 -->

- **类型 / 模块**：
- **主要改动文件**：

## 本地验证 / How to Test

<!-- 写出实际运行的命令、平台与结果；缺少本机 `captures/` 导致跳过的测试请如实注明。 -->

1. 
2. 

## 提交前检查 / Checklist

- [ ] **只看不动红线**：未引入键鼠模拟（`SendInput` / `keybd_event` / `mouse_event` / `pynput` / `keyboard` / `pyautogui`）、全局钩子（`SetWindowsHookEx`）、读写游戏内存（`ReadProcessMemory` / `WriteProcessMemory`）或游戏内浮层
- [ ] **轻量与性能**：未在 `0.3s` 间隔的对局中循环里增加 OCR 或重任务；新增依赖已说明体积与内存影响
- [ ] **数据可信与配置驱动**：识别不清留空并标记「待确认」，不以 `0` 填充；识别区域、阈值与关键字放在 `config/` 中
- [ ] **开源与隐私合规**：无不兼容 AGPL-3.0 的代码；新增素材附带来源许可（`LICENSE.txt`）；未提交 `captures/`、`data/`、`*.db`、`miniprogram/`、`site/`、密钥或真实玩家信息
- [ ] **目标分支与数据库**：外部 PR 指向 `main`（协作者 `wzxlll33` 先合入 `beta`）；若改 `SCHEMA_VERSION` 仅在 `beta` 进行且向下兼容
- [ ] **模块与代码地图**：`code/` 未 `import tests`；新增、删除或重命名文件已同步更新 `tools/code_map.py` 的 `SECTIONS` 分组
- [ ] **标题与范围聚焦**：PR 标题符合 `type(scope): <说明>` 或 `<模块>：<说明>` 格式，且本次提交仅包含与主题相关的改动
- [ ] **如实测试验证**：已亲自运行上述测试/检查命令，未把因缺少 `captures/` 跳过的测试（`SKIP_CODE=3`）报作全部通过
- [ ] **AI 辅助人工复核**：如使用 AI 辅助编写，已逐行审阅全部 diff 并独立核实所有符号、边界条件与测试输出

## 截图或日志（可选）/ Screenshots & Logs

<!-- 界面改动建议附带深色/浅色主题截图（注意遮盖个人隐私）。 -->
