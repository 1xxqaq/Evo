# Evo（给 AI 编程助手的项目说明）

给在这个仓库里干活的 AI 编程助手（Claude Code、Codex、Antigravity 等）读：项目规矩、代码在哪、改完怎么验证。给人看的贡献指南是 [CONTRIBUTING.md](CONTRIBUTING.md)，两份的说法要一致。

**维护者本机**：仓库的上一层文件夹（`../AGENTS.md`）还有一份维护者本人的工作方式（怎么和他说话、推送和发版、几个窗口一起干活、本机路径），只在他的电脑上、不进仓库。有这个文件就先读它，和本文件说法不同时以它为准；没有就是网友的电脑，照本文件和 CONTRIBUTING.md 做。

Evo：一个轻量、开源的 Apex Legends 战绩记录器，面向 PC 玩家（Steam / EA App）。通过屏幕截图 + OCR 自动记录每局的名次、击杀、伤害和排位分（RP）变化。绑定微信小程序「派圈助手」以后，战绩同步到云端（微信云开发），手机上也能看。

- 命名：项目名 Evo（取自游戏里随伤害升级的进化护甲）。在应用中，应该避免名称出现 "Apex"、"Legends" 等 EA 商标，只在简介中写 "for Apex Legends"。
- 语言：界面、文档、提交说明都用简体中文；代码里的名字用英文。
- Evo 需要认识简体中文、繁体中文和英文的游戏界面

## 改什么先读什么

| 要做的事 | 先读 |
|---|---|
| 找某个功能的代码在哪个文件 | [docs/代码地图.md](docs/代码地图.md)：每个文件一行，按分工分组。不用通读，搜关键词或只读相关的那一节。它是 `python tools/code_map.py` 从各文件开头的说明生成的，不要手改：加、删、改名文件（`code/`、`tools/` 的新文件要先在脚本的 `SECTIONS` 里分好组），或者改了文件开头说明的第一句以后，重新运行一次（`python tests/test_code_map.py` 检查） |
| 改模型（识别逻辑、`config/`） | [docs/模型流程.drawio](docs/模型流程.drawio)（实际怎么跑）、[docs/对局全流程图.md](docs/对局全流程图.md)（规则为什么这样定）、[docs/识别经验.md](docs/识别经验.md)（实测结论、游戏画面特征） |
| 改页面 | [docs/面板.md](docs/面板.md) |
| 打包、安装、一键更新、托盘、窗口、服务器（`server/`） | [docs/底座.md](docs/底座.md) |
| Evo 账户、云备份（邮箱登录、`account.py`、`cloud_backup.py`、`server/account/`、账户页） | [docs/底座.md](docs/底座.md)「Evo 账户和云备份」（后台、上线顺序）、[docs/面板.md](docs/面板.md)「账户页和侧边栏的账户块」（界面） |
| 录像（整局录像、进度条上的事件） | [docs/录像.md](docs/录像.md)（定下来的做法、分步）；实测数据在 [docs/录屏实测.md](docs/录屏实测.md) |
| 云同步（Evo 把战绩传给小程序） | 代码在 `code/cloud_sync.py`、`code/panel_cloud.py`、`code/cloud_relay.py`；小程序本身在仓库 `Evo-Apex/paiquan-miniprogram`，规矩看那里的 `AGENTS.md` |
| 决定跑哪些测试 | [docs/测试SOP.md](docs/测试SOP.md)（下面「测试」是摘要） |
| 审 PR | [docs/PR_review.md](docs/PR_review.md) |
| 查以前怎么做的 | `git log`：提交说明里写着改了什么、为什么、怎么验证的 |

- 定下来、以后都适用的做法，写进对应的 `docs/` 文档（按主题放、不按时间放）；分析过程、实测数据也写进对应的 `docs/`
- 改了模型：代码、`docs/模型流程.drawio`、`docs/对局全流程图.md` 三者要跟着改，以最新讨论为准

## 用词和分工

| 名称 | 指什么 |
|---|---|
| 模型 | 整套识别逻辑：画面判断、读数、校验、各来源合并、规则配置（`config/`）、测试集。最重要的部分 |
| 引擎 | OCR 本身（RapidOCR + PP-OCRv6 模型文件），模型用到的一个工具 |
| 页面 | Evo 窗口里的面板（`panel/`、`code/panel_app.py`） |
| 底座 | 托盘、进程、数据库、文件位置、检查更新、打包安装。改动影响每个玩家的安装和数据，动手前先说明改什么、为什么、对玩家有什么影响 |
| 网站 | 官网 evotracker.cn 和下载：在单独的私有仓库 `Evo-Apex/site`，本仓库里没有，文档里写的 `site/…` 都指它。玩家看的使用文档站在公开仓库 `Evo-Apex/evo-doc` |
| 小程序 | 微信小程序「派圈助手」（仓库 `Evo-Apex/paiquan-miniprogram`）和它的云端（微信云开发的云函数、云数据库；和 Evo 有关的云函数是 `evo_pc`、`evo_mp`、`evo_qrpool`），Evo 里上传战绩的那部分也算 |

## 项目原则（不可违背）

1. **只看不动**：只做被动截屏：DXGI 桌面复制（`dxcam`），或 Windows Graphics Capture 只抓游戏窗口（`code/wgc_capture.py`）；识别默认截整个主显示器，设置页可以改成只抓窗口。绝不注入游戏、不读写游戏内存、不 hook 渲染、不在游戏画面上绘制浮层、不模拟任何键盘鼠标输入、不注册全局键盘钩子。Apex PC 版用 EA Javelin 反作弊，比之前的 EAC 更敏感
   - 例外一：读 Apex 自己的视频设置文件 `videoconfig.txt` 里的分辨率和是不是全屏，判断游戏画面是 16:9、16:10 还是 4:3 等（`code/game_aspect.py`；识别只读不改，设置页可以改成手动选）
   - 例外二（2026-12-05 维护者定的，随 PR #28）：工具页「游戏设置方案」可以改 Apex 自己的设置文件（`videoconfig.txt`、`settings.cfg`、`profile.cfg`）。只在玩家看过改动预览、点了确认以后写；Apex 开着时不写；写之前先备份到数据文件夹（只留最近 20 份），写完读回来核对，不对就还原（`code/apex_config_edit.py`、`code/apex_config_files.py`）。这些是游戏放在磁盘上的配置文件，不碰游戏进程。Steam 的启动选项只读取、给玩家复制，Evo 不改 Steam 的文件。别的功能要写游戏或 Steam 的文件，先问维护者
   - 录像也只用 Windows 的被动接口：桌面复制或 Windows Graphics Capture 抓画面；声音用 Windows 的录音接口（按进程只录 Apex、录电脑上所有的声音或录麦克风）；不碰游戏进程（见 `docs/录像.md`）
   - 录制策略"OBS"由玩家自己的 OBS 录：Evo 只通过 OBS 自带的控制接口（本机）让它开始、停止，帮玩家打开 OBS。OBS 怎么抓画面（包括会注入游戏的"游戏捕获"）是玩家自己在 OBS 里设的，Evo 不替他设置
   - 录制策略"Evo"用 Evo 带的精简版 OBS 录（`docs/录像.md`「内置 OBS」）：Evo 替它设置时只用窗口采集（Windows Graphics Capture）和显示器采集（桌面复制），不用"游戏捕获"；内置 OBS 不联网、不监听网络
2. **轻量**：所有的改动都需要建立在保持软件轻量的目标上进行：
   - 在游戏进行时（识别开启时），尽可能保持内存、CPU占用低
   - 在托盘时（后台），只保留必要的功能（如直播开播提示、检查更新）
   - 界面保持使用 Windows 自带的 WebView2
   - 不影响游戏帧数
   - 读结算画面、大厅时不让 Windows 降频：不然笔记本玩家的识别慢 10–15 倍，等不到提示音。只在这几秒、游戏在菜单里，优先级不变；对局中照旧由 Windows 决定（见 `docs/底座.md`）
3. **开源**：AGPL-3.0 许可证
4. **数据可信优先**：识别置信度低时，不悄悄写入错误数据，而是保留截图并标记"待确认"，由用户在面板中修正；读不出来的项留空，而不是 0。
5. **配置驱动**：识别规则（区域、模板、阈值）写在配置文件里（`config/`），而不是写死在代码中，以便适应赛季更新和社区贡献
6. **界面风格统一**：改前端界面（官网、客户端、小程序）沿用现有的样式、颜色变量和深色、浅色两套主题，改 Evo 窗口先读 `docs/面板.md`。优先使用 ui-ux-pro-max 这个 skill；如果没有，先暂停手上的工作，提醒开发者
7. **识别是重中之重，不勉强适配**：识别是 Evo 最重要的部分，是要持续迭代、完善的长期功能。新的分辨率、画面比例、语言、界面，要先有真实截图素材，量清楚界面怎么摆、每一项都读对了才算适配；没有素材时不凭猜测改规则，也不为了"能认出一部分"勉强凑合（比如把没见过的比例硬换成最接近的那种）。例外：确实只靠缩放换算就能把所有信息都读对（用截图验证过）。素材不够就先不改，写清楚还缺哪些截图（GitHub 上的 Issue 加 `waiting-screenshots` 标签），请玩家补

## 技术栈

- Python 3.13（Windows）：新版 numpy 要求 3.12+，onnxruntime 暂不支持 3.15。依赖装在项目根目录的虚拟环境 `.venv` 里，清单在 `requirements.txt`（运行要的，只列代码直接 import 的包，版本和发版打包用的一致）和 `requirements-dev.txt`（再加 PyInstaller）；装、升、删包以后同步改这两个文件。下面写的 `python` 都指 `.venv\Scripts\python.exe`（AI 助手运行命令时写这个路径）。报 `No module named 'cv2'` 一般是用错了 Python，不是包丢了
- 文件布局：程序代码在 `code/`（互相 import 时直接写模块名，如 `import storage`）；只在开发时用的脚本（打包、安装、发布、伪数据、探测工具、`evo.spec`）在 `tools/`（先 `import code_path` 才能 import 程序代码）；测试在 `tests/`；服务器在 `server/`；根目录只放文档和文件夹；素材放 `assets/`。运行命令都带上文件夹，如 `python code/evo_app.py`、`python tools/build.py`
- 截屏：默认截整个主显示器（`dxcam`，备选 `mss`）；设置页"截屏方式"可以改成只抓 Apex 的窗口（Windows Graphics Capture，comtypes 直接调，不加包，`code/wgc_capture.py`；一些全屏、高刷新率的电脑上它让游戏卡，所以只是可选）。图像 `opencv-python-headless` + `numpy`（不要装 `opencv-python`，会冲突）；引擎 RapidOCR + onnxruntime（模型内置、单线程）；存储 SQLite；面板 Flask + 纯 HTML/CSS；窗口 `pywebview` + WebView2；托盘 `pystray`；打包 PyInstaller（一个文件夹）。细节见 `docs/底座.md`
- 服务器（`server/`）：Cloudflare Workers + D1 / R2；测试用 Node.js 24 直接跑（`node server/<名字>/test.mjs`，没有 npm 依赖）
- 小程序：微信原生写法（JavaScript + WXML / WXSS）+ 微信云开发（云函数用 Node.js），用微信开发者工具调试
- 用源码运行（`python code/evo_app.py`）：电脑上装过 Evo 时（`tools/install.py` 写的 `installed_data_location.txt`，见 `code/source_run.py`），战绩也记进安装版的数据文件夹，所以源码版和安装版不能同时开；Evo 开着时不能重新安装
- 下载和一键更新：一键更新只下载变了的文件（和玩家现在的版本比；补丁包只做上一个版本的一个，落后两个版本以上、第一次安装的下完整压缩包）。国际渠道走 `dl.evotracker.cn`；国内渠道走 Mirror酱（付费：玩家自己买 CDK，开发者有分成）；设置页让玩家自己选，一键更新只走选的那个。细节见 `docs/底座.md`「一键更新」
- **香港备用线路**：有的国内网络按域名拦 evotracker.cn，所以 Evo 连 evotracker.cn 的功能都要有一条备用线路：经阿里云香港的服务器、用域名 `cnevo.cn` 转发到 Cloudflare。先连 Cloudflare，连不上才走香港；有一个远程开关，能整体改成先走香港。**只有下载安装包不走**（一键更新的压缩包、补丁包）
  - Evo 里连 evotracker.cn 一律用 `net_route.urlopen`，不直接用 `urllib.request.urlopen`
  - 转发配置在 `server/relay/`：新加的功能要在那里的 `Caddyfile` 和 `net_route.HK_HOSTS` / `HK_PATHS` 加上它的地址
  - 新的 Worker 要按 IP 限速时，用 `server/relay/client_ip.js` 取玩家的 IP、存 secret `RELAY_SECRET`，不然经香港来的玩家都算成同一个 IP
  - 细节见 `docs/底座.md`「香港备用线路」

## 模型（怎么识别、记录）

1. 托盘程序每 5 秒看一次进程列表，有 Apex（`r5apex.exe` / `r5apex_dx12.exe`）就启动记录子进程（`live_collect.collect()`）
2. 每次只截一张（默认整个主显示器，设置页选了只抓窗口时只抓 Apex 的窗口），先判断是哪个画面（`screens.py`，先比外观、像了才用引擎读关键字）：总结页、经验值页、开局画面、大厅、淘汰画面、冠军横幅、返回大厅按钮。都不是时，看左下角认不认得出自己的传奇（`in_match.py`）
3. 对局中（每 0.3 秒一张）只比外观：认自己和队友的传奇、倒地、成盒观战、右下角手上的武器（`weapons.py`）；右上角那一小块存在内存里，一局结束以后才读
4. 结算画面上读名次、击杀、伤害、RP 等（停在总结页、还没存下时只读总结页）；对局中最后的右上角等回到大厅或下一局开局时才读；回到大厅读段位和分数
5. 各来源的读数都记进 `readings` 表，按优先级合并（`post_match.settle`），对不上标待确认；每次回大厅用总分校准各局 RP（`calibration.py`）

## 数据（`code/storage.py`，各列的说明在里面）

- `matches`：每局一行（名次、击杀/助攻/击倒、老板分、伤害、RP、段位、待确认……）
- `teammates`：每局最多两名队友（名字和传奇以对局中为准，ID 和数据来自总结页）
- `readings`：每局 × 每项 × 每个来源一行，不只记最后采用的那个
- `lobby_readings`：每次回大厅读到的段位和总分
- `weapon_holds`：每局 × 每一段拿在手上的武器（从这局第一次拿到武器算起的秒数）
- `player_names`：玩家名 → 账号（按名字区分账号，改名后合并）
- `season_stats`：游戏里数据页上每个赛季的合计（每个账号 × 赛季 × 全部 / 排位一行，加生涯合计；录入历史赛季数据时读的，核对后保存；和每局的数据分开）
- 数据库升级：`SCHEMA_VERSION` + `MIGRATIONS`，只加列、加表

RP：游戏里没有单一的"总 RP"，只有"段位 + 段内进度"。**总分以大厅为准**（打完一局通常不回大厅，所以每次回大厅都要抓住，用来校准）。每局 RP 的来源：经验值页明细 → 对局中右上角最后的 RP（只限自己最后被淘汰；先成盒、拿冠军时不是最终值）→ 前后两次大厅总分之差（只缺一局时补上）。

## 测试

改完东西、决定跑哪些测试时，照 [docs/测试SOP.md](docs/测试SOP.md) 做。简单说：

- 只改文档、注释：不跑（加、删、改名文件时只跑代码地图那一组）
- 改了代码（页面、底座、模型、`config/`、数据库 `storage.py`、测试工具、开发脚本）：提交之前跑 `python tests/run_all.py --quick`。它看 git 里还没提交的改动，自动挑和改动有关的组，几秒到约 1 分钟；整局重放只加跑最短的一组。只想跑某一组：`python tests/test_xxx.py`
- 全部 `python tests/run_all.py`（约 4 分钟，八成时间花在整局重放上）留给发版：`release.py` 自己会跑全部，没通过不打包。审网友的 PR 时，改了模型、`storage.py` 的也跑全部（作者那里没有截图）
- 想现在就看识别有没有坏（大改识别、适配新界面）：`python tests/run_all.py --model`（所有整局重放，约 3.5 分钟）
- 改服务器：跑那个服务器的 `node server/<名字>/test*.mjs`（CI 在每个 PR 上会跑全部服务器测试）
- `run_all.py` 几组同时跑（默认 8 组，`-j N` 改），很吃 CPU：打游戏时别跑
- 截图（`captures/`）只在维护者本机：没有截图时，用到截图的测试显示"⏭ 跳过"、退出码 3。**跳过不等于通过**，汇报时写清哪些真的过了、哪些跳过了
- 测试只 import 项目代码，项目代码不能 import 测试（否则 PyInstaller 会把测试打进安装包；CI 会查）

## 协作约定

- 改动前先说明计划，改动后说明怎么验证的
- 每完成一个能运行的小功能就提交一次。提交信息用中文：第一行「模块：说明」（如 `战绩页：修复按赛季筛选时的空值处理`），下面写改了什么、为什么、怎么验证的。一个提交、一个 PR 只做一件事
- 分支和 PR：所有人都向 `main` 提 PR（网友从自己的 fork 提）；`main` 有保护，只能经 PR 合并、要维护者批准（`.github/CODEOWNERS`）。PR 标题、标签、CI 检查什么见 CONTRIBUTING.md
- 新增依赖前先说明理由和对内存、安装包体积的影响，装好以后写进 requirements（见「技术栈」）
- 不提交到仓库：`captures/`（测试截图）、`data/`、数据库文件；各种密钥（小程序的 AppSecret、云开发、Cloudflare 等）；别的玩家的名字和 ID（队友的测试答案只在维护者本机：`tests/replay_20261016_teammates.csv`、`tests/in_match_teammates.json`）
