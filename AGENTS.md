# Evo（项目说明）

给 AI 编程助手（Claude Code、Antigravity 等）读的项目说明，规矩都写在这里。CLAUDE.md 只引用这个文件，再加几条只有 Claude 用得上的。

Evo：一个轻量、开源的 Apex Legends 战绩记录器，面向 PC 玩家（Steam / EA App）。通过屏幕截图 + OCR 自动记录每局的名次、击杀、伤害和排位分（RP）变化。绑定微信小程序以后，战绩同步到云端（微信云开发），手机上也能看。

命名：项目名 Evo（取自游戏里随伤害升级的进化护甲）。名称中不用 "Apex"、"Legends" 等 EA 商标，只在简介中写 "for Apex Legends"。仓库名和 Python 包名用 `evo-tracker`。

## 先读哪些文件

| 什么时候 | 读 |
|---|---|
| 每次开工 | [claude/progress.md](claude/progress.md) 的"版本一览"（很短：现在发到哪一版、每版有什么）。[claude/todo.md](claude/todo.md)（所有待办只放在那里）不用通读：开始一件事前搜这件事的关键词，读相关的那条（用户定过的做法、不要的做法、做到哪了）；用户说"继续""做下一个"时才通读。要查以前怎么做的：`git log`（提交说明里写着改了什么、怎么验证的），10-28 以前的里程碑在 [claude/progress_archive.md](claude/progress_archive.md)，平时不读 |
| 找某个功能的代码在哪个文件 | [docs/代码地图.md](docs/代码地图.md)：每个文件一行，按分工分组。不用通读，搜关键词或只读相关的那一节。它是 `python tools/code_map.py` 从各文件开头的说明生成的，不要手改：加、删、改名文件（`code/`、`tools/` 的新文件要先在脚本的 `SECTIONS` 里分好组），或者改了文件开头说明的第一句以后，重新运行一次（`python tests/test_code_map.py` 检查） |
| 改模型（识别逻辑、`config/`） | [docs/模型流程.drawio](docs/模型流程.drawio)（实际怎么跑）、[docs/对局全流程图.md](docs/对局全流程图.md)（规则为什么这样定）、[docs/识别经验.md](docs/识别经验.md)（实测结论、游戏画面特征） |
| 改页面 | [docs/面板.md](docs/面板.md) |
| 打包、安装、发布、改托盘或窗口 | [docs/底座.md](docs/底座.md) |
| 做小程序、云同步（`miniprogram/`、Evo 上传战绩） | [docs/小程序.md](docs/小程序.md) |
| 做 Evo 账户、云备份（邮箱登录、`account.py`、`cloud_backup.py`、`server/account/`、账户页；2026-12-01 起） | [docs/底座.md](docs/底座.md)「Evo 账户和云备份」（后台、上线顺序）、[docs/面板.md](docs/面板.md)「账户页和侧边栏的账户块」（界面） |
| 做「派圈助手」（和合作者一起做的小程序，集成 Evo；2026-10-26 起） | 仓库在 **`E:\Evo-Apex\paiquan-miniprogram`**（公开仓库 `Evo-Apex/paiquan-miniprogram`，用户是管理员；原来是私有的 `AugustHuangMX/paiquan-miniprogram`）：先读那个仓库里的 `AGENTS.md`（合作者写的，不是本仓库这份）、`AI-CONTEXT.md`、`PRODUCT.md`（合作者的规矩：中英双语、深浅主题、不编数据、600 条测试）。合作者给了用户很大的自由度：**首页（地图页）和「我的」页由用户全权负责，结构也可以改；所有页面都可以滑动**（2026-10-27，原来的"一屏出结论"取消了），怎么改问用户、不用等合作者；他 `AGENTS.md` 的 8 条红线照守。在 Evo 这个窗口里直接改那个文件夹，不另开窗口。在开发者工具里看效果、截图：照 `miniprogram/paiquan-preview/README.md` 做（只在本机；用我们的 AppID 和测试云环境复制一份，不碰他的项目和云环境） |
| 做录像（整局录像、进度条上的事件；2026-11-20 起） | [docs/录像.md](docs/录像.md)（定下来的做法、分步）；实测数据在 [docs/录屏实测.md](docs/录屏实测.md) |
| 审 PR（学弟 wzxlll33、其他网友提的） | [docs/PR_review.md](docs/PR_review.md)：每次都照它做 |
| 给新版本做宣传图（新功能配图） | [release/做图流程.md](release/做图流程.md)：每次都照它做（`python tools/feature_cards.py`），风格不要自己改 |
| 发版的更新公告图（每次发版都出，把更新内容做成一张图；2026-12-01 起） | `publish.py` 显示更新日志原文时自动出 `release/<版本号>截图/更新公告.png`，发给用户看一眼；单独出 `python tools/release_card.py`。风格（官网同款黑白蓝、只出横版）见 [release/做图流程.md](release/做图流程.md)「更新公告图」，不要自己改 |
| 写这一版的更新内容（`release/更新内容.txt`） | [release/更新内容写法.md](release/更新内容写法.md)：照用户的口吻写草稿（2026-11-30 从用户改过的 13 次草稿里学的），用户每次改定以后把这一次的例子补进去 |

- 一个窗口做一件事（2026-10-28 用户说的工作方式），东西按主题放、不按时间放：
  - 用户定下来、以后都适用的规矩：写进对应的 `docs/` 文档（或本文件）；只和某条待办有关的决定：写在 todo.md 那一条里；分析过程、实测数据：写进对应的 `docs/`
  - 做完一项：从 todo.md 删掉，提交说明里写清改了什么、为什么、怎么验证的（不另记里程碑）；发版、重新安装时在 progress.md 记一笔
  - 官网在自己的仓库 `E:\Evo-Apex\site` 里提交（2026-12-03 起，提交说明写清改了什么、为什么；推到 GitHub 私有仓库 `Evo-Apex/site`，推之前照样先列给用户），和 Evo 有关的（隐私页、下载区等）照旧在 `docs/底座.md` 写一笔；小程序的文件 git 不记录：改了要在 `docs/小程序.md` 里写一笔
  - 不要把待办写进本文件
- 改了模型：流程图、对局全流程图.md 要跟着改，三者（代码、流程图、记录）以最新讨论为准

## 用词和分工

| 名称 | 指什么 |
|---|---|
| 模型 | 整套识别逻辑：画面判断、读数、校验、各来源合并、规则配置（`config/`）、测试集。最重要的部分 |
| 引擎 | OCR 本身（RapidOCR + PP-OCRv6 模型文件），模型用到的一个工具 |
| 页面 | Evo 窗口里的面板（`panel/`、`panel_app.py`） |
| 底座 | 托盘、进程、数据库、文件位置、检查更新、打包安装。用户不太关心细节，但**改动也要先问**：问的时候写短一些（改什么、为什么、对用户有什么影响、我的建议），原理不展开 |
| 网站 | 官网和下载。官网是单独的仓库 `E:\Evo-Apex\site`（2026-12-03 从 Evo 里拆出来；备份在 GitHub 私有仓库 `Evo-Apex/site`，Cloudflare 上照旧是直接上传）；文档里写的 `site/…` 都指它 |
| 小程序 | 微信小程序「派圈助手」（仓库 `E:\Evo-Apex\paiquan-miniprogram`）和它的云端（微信云开发的云函数、云数据库；和 Evo 有关的云函数是 `evo_pc`、`evo_mp`、`evo_qrpool`），Evo 里上传战绩的那部分也算 |

## 关于我（开发者）

- 我是编程新手：懂一点 Python。
- 遇到需要我做决定的地方，先问我，不要自己假设
- 回答我一律用简体中文（2026-10-21 用户要求），中途的进度说明、后台任务跑完以后的简短消息也一样；代码里的名字、命令、文件名照原样
- 脚本、命令可以直接跑，不用先问；但每次都把我自己复现要用的命令给我（PowerShell 写法、从 `E:\Evo-Apex\Evo` 出发的相对路径，开着 `.venv`），再写一句输出里看哪儿（我想边做边学）
  - 每次给命令时，开头都先提醒怎么进 `.venv`（2026-11-30 用户要的）：`cd E:\Evo-Apex\Evo`，再 `.\.venv\Scripts\Activate.ps1`（命令行前面出现 `(.venv)` 就对了）；报"禁止运行脚本"时先运行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`（只对这个窗口有效）

## 项目原则（不可违背）

1. **只看不动**：只做被动截屏（DXGI 桌面复制，如 dxcam，或 Windows Graphics Capture 只抓游戏窗口；识别默认截整个主显示器，设置页可以改成只抓窗口，2026-12-02 用户定的，见 `code/wgc_capture.py`）。绝不注入游戏、不读写游戏内存、不 hook 渲染、不在游戏画面上绘制浮层、不模拟任何键盘鼠标输入、不注册全局键盘钩子。Apex PC 版用 EA Javelin 反作弊，比之前的 EAC 更敏感。唯一的例外（2026-10-20 用户决定）：读 Apex 自己的视频设置文件 `videoconfig.txt` 里的分辨率和是不是全屏，判断游戏画面是 16:9、16:10 还是 4:3（`game_aspect.py`；只读不改，设置页可以改成手动选）。录像也只用 Windows 的被动接口（桌面复制或 Windows Graphics Capture 抓画面；声音用 Windows 的录音接口：按进程只录 Apex、录电脑上所有的声音或录麦克风，2026-11-21 加的），不碰游戏进程（2026-11-20 用户决定，见 docs/录像.md）。录制策略选"OBS"时由玩家自己的 OBS 录：Evo 只通过 OBS 自带的控制接口（本机）让它开始、停止，帮玩家打开 OBS，OBS 怎么抓画面（包括会注入游戏的"游戏捕获"）是玩家自己在 OBS 里设的，Evo 不替他设置（2026-11-29 用户决定）。录制策略"Evo"改用 Evo 带的精简版 OBS 录（2026-11-30 起试验，见 docs/录像.md"内置 OBS"）：Evo 替它设置时只用窗口采集（Windows Graphics Capture）和显示器采集（桌面复制），不用"游戏捕获"；内置 OBS 不联网、不监听网络
2. **轻量**：
   - 目标是后台运行内存 < 100 MB，识别时峰值 < 300 MB，空闲时 CPU 接近 0%（现在暂时做不到，但是每一次改进都朝这个目标努力）
   - 不影响游戏帧数
   - 录像是可选功能，默认关，由玩家在设置里自己打开（2026-11-20 用户决定）
   - 不使用 Electron。界面 = 托盘图标 + 按需打开的 Evo 窗口（Windows 自带的 WebView2 显示本地网页面板），窗口在单独的进程里，关掉就把内存还给系统
   - 读结算画面、大厅时不让 Windows 降频（2026-10-27 用户决定：笔记本玩家的识别慢 10–15 倍，等不到提示音；只在这几秒，游戏在菜单里，优先级不变，对局中照旧由 Windows 决定。见 docs/底座.md）
3. **开源**：AGPL-3.0 许可证（2026-10-24 用户决定，之前是 MIT：防止加速器等公司把代码放进不公开源码的产品，不管放在客户端还是服务器上；代码和提示音都用它，传奇头像等素材另算）。
4. **数据可信优先**：识别置信度低时，不悄悄写入错误数据，而是保留截图并标记"待确认"，由用户在面板中修正；读不出来的项留空，不当作 0。
5. **配置驱动**：识别规则（区域、模板、阈值）写在配置文件里（`config/`），而不是写死在代码中，以便适应赛季更新和社区贡献。
6. 在调整前端界面的时候（官网、客户端、小程序），永远使用 ui-ux-pro-max 这个 skill（Claude 里装好了；别的工具里没有它时，动手前先告诉用户）。
7. **识别是重中之重，不勉强适配**（2026-12-01 用户定的硬指令）：识别是 Evo 最重要的部分，是要持续迭代、完善的长期功能。新的分辨率、画面比例、语言、界面，要先有真实截图素材，量清楚界面怎么摆、每一项都读对了才算适配；没有素材时不凭猜测改规则，也不为了"能认出一部分"勉强凑合（比如把没见过的比例硬换成最接近的那种）。例外：确实只靠缩放换算就能把所有信息都读对（用截图验证过）。素材不够就记进 todo.md 等素材，回复玩家时请他补截图。

- 2026-12-03 用户为工具页增加本机文件例外。「游戏设置方案」在玩家主动操作时读取 Apex 的 `videoconfig.txt`、`settings.cfg` 和 `profile.cfg` 中受支持的字段。「启动项」在玩家确认读取 Steam 账号列表后，可选择本机账号读取 Apex 启动项。只有玩家预览差异并确认，且 Apex 已退出（改 Steam 启动项时 Steam 也已退出），才备份和修改对应文件。只使用 Steam 昵称和用于定位选中账号的本机编号，禁止上传、写日志或关联 Evo 账号。配置操作与游戏进程、识别和录像分开。

## 技术栈

- Python 3.13（Windows）：新版 numpy 要求 3.12+，onnxruntime 暂不支持 3.15。依赖都装在项目的虚拟环境 `E:\Evo-Apex\Evo\.venv` 里，系统自带的 `python` 只有 pip：下面写的 `python` 都指 `E:\Evo-Apex\Evo\.venv\Scripts\python.exe`（AI 助手运行命令时写完整路径）。报 `No module named 'cv2'` 一般是用错了 Python，不是包丢了
- 文件布局：程序代码在 `code/`（互相 import 时直接写模块名，如 `import storage`）；只在开发时用的脚本（打包、安装、发布、伪数据、探测工具、`evo.spec`）在 `tools/`（先 `import code_path` 才能 import 程序代码）；测试在 `tests/`；根目录只放文档和文件夹；素材放 `assets/`。运行命令都带上文件夹，如 `python code/evo_app.py`、`python tools/build.py`
- 截屏：默认截整个主显示器 `dxcam`（备选 `mss`）；设置页"截屏方式"可以改成只抓 Apex 的窗口（Windows Graphics Capture，comtypes 直接调，不加包，`code/wgc_capture.py`；2026-11-30 起是默认，2026-12-02 用户改成可选：一些全屏、高刷新率的电脑上它让游戏卡）；图像 `opencv-python-headless` + `numpy`（不要装 `opencv-python`，会冲突）；引擎 RapidOCR + onnxruntime（模型内置、单线程）；存储 SQLite；面板 Flask + 纯 HTML/CSS；窗口 `pywebview` + WebView2；托盘 `pystray`；打包 PyInstaller（一个文件夹）。细节见 docs/底座.md
- 小程序：微信原生写法（JavaScript + WXML / WXSS）+ 微信云开发（云函数用 Node.js），用微信开发者工具调试。细节见 docs/小程序.md
- 本机文件夹（2026-12-03 用户定的）：`E:\Evo-Apex`（和 GitHub 组织同名）下面每个仓库一个文件夹，用 GitHub 上的仓库名：本体 `E:\Evo-Apex\Evo`、派圈助手 `E:\Evo-Apex\paiquan-miniprogram`；上一层不是仓库，总说明在 `E:\Evo-Apex\AGENTS.md`。官网 `site\`（GitHub 私有仓库 `Evo-Apex/site`）；不是仓库的：`运营\`（电竞名单 `esports\`、收支表 `finance\`，`tools/esports.py`、`tools/finance.py` 读这里）、`ref\`（参考的别人的项目，只读）。新项目（Evo doc、安卓、iOS 等）也放在这一层
- 打游戏用安装好的 Evo：程序在 `E:\Evo Tracker`，数据在 `E:\Evo Tracker Data`。用源码运行 `python code/evo_app.py` 时战绩也记进这个数据文件夹，所以源码版和安装版不能同时开；Evo 开着时不能重新安装
- 下载和一键更新（2026-10-24 用户决定）：**一键更新只下载变了的文件**（增量更新：和玩家现在的版本比，只下变了的那些，0.3.7 → 0.3.8 是 11 MB，完整包是 112 MB），以后每次发布都这样；补丁包只做上一个版本的一个（2026-10-29 用户决定：多做几个上传太久），落后两个版本以上、第一次安装的下完整压缩包。**国内玩家多，默认走腾讯云 COS（上海）**（2026-10-28 用户决定）：官网下载区「国内下载」（COS）和「海外下载」（dl.evotracker.cn）两个一样大的按钮并排，首屏的下载按钮是国内下载；一键更新（0.4.3 起）先走 COS，太慢或出错再换 dl.evotracker.cn，检查更新也先读 COS 上的 latest.json。gh-proxy 用户决定暂时不用。**2026-10-31 起 COS 被封，2026-11-04 起国内下载改用 Mirror酱**（付费：玩家自己买 CDK，开发者有分成；设置页让玩家自己选国际 / 国内渠道，一键更新只走选的那个，见 docs/底座.md"一键更新"）。细节见 docs/底座.md，剩下没做的见 todo.md
- **香港备用线路**（2026-12-03 用户定的；12-04 服务器的转发上线了，Evo 这边的代码随下一版发）：有的国内网络按域名拦 evotracker.cn，所以 Evo 连 evotracker.cn 的功能都要有一条备用线路：经阿里云香港的服务器、用新域名 `cnevo.cn` 转发到 Cloudflare（Evo 里连 evotracker.cn 一律用 `net_route.urlopen`，不直接用 `urllib.request.urlopen`；转发配置在 `server/relay/`，新加的功能要在那里的 `Caddyfile` 和 `net_route.HK_HOSTS` / `HK_PATHS` 加上它的地址；新的 Worker 要按 IP 限速时用 `server/relay/client_ip.js` 取玩家的 IP、存 secret `RELAY_SECRET`，不然经香港来的玩家都算成同一个 IP）。**只有下载安装包不走**（一键更新的压缩包、补丁包）。先连 Cloudflare，连不上才走香港；留一个远程开关，能整体改成先走香港。**以后新加连 evotracker.cn 的功能也要加上香港备用**。细节见 docs/底座.md「香港备用线路」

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

改完东西、决定跑哪些测试时，照 [docs/测试SOP.md](docs/测试SOP.md) 做（2026-11-04 用户定的）。简单说：

- 只改文档、注释：不跑（加、删、改名文件时只跑代码地图那一组）
- 改页面、底座、测试工具、开发脚本：只跑相关的那一两组，`python tests/test_xxx.py`
- 改模型（识别、`config/`、记录程序、录像）：跑用到模型的几组 `python tests/run_all.py --model`（2026-11-21 用户定的：整局重放的组，加上 import 了这次改到的程序的组；改录像不再跑看直播这些无关的，整局重放也只跑一组，约 1 分钟）
- 改数据库 `storage.py`、新赛季更新以后：跑全部 `python tests/run_all.py`（约 4 分钟，59 组）。发版时 `release.py` 自己会跑全部
- `run_all.py` 几组同时跑（2026-11-21 起，默认 8 组，`-j N` 改）：打游戏时别跑
- 测试只 import 项目代码，项目代码不能 import 测试（否则 PyInstaller 会把测试打进安装包）

## 协作约定

- 每完成一个能运行的小功能就提交一次。提交信息用中文：第一行简要说明，下面写改了什么、为什么、怎么验证的（以前写进 progress.md 的里程碑，现在都写在这里）
- 同时开几个窗口时：每个窗口只改自己那条待办，只提交自己改的内容（别的窗口还没提交的改动不带进自己的提交）。提交前先看 `git diff --cached --stat`（别的窗口可能已经 `git add` 了文件）和要提交的每个文件的 diff（同一个文件里可能有别的窗口改的几行），用 `git commit -- 文件` 只提交自己的文件。**例外**：一个文件里既有自己的改动、又有别的窗口的（常见的是 `claude/todo.md`），只暂存了自己那几行（`git apply --cached`）时，不能用 `git commit -- 文件`（它不管暂存区，会把整个文件连别人的几行一起提交），要用不带文件名的 `git commit`，提交完看一眼 `git diff HEAD~1 HEAD -- 文件`
  - 不只开 Claude 的窗口：Antigravity 等别的工具的窗口也可能在同一个文件夹里改东西（2026-11-26 起），上面这几条对它们一样适用
  - 都在主文件夹里干活（`E:\Evo-Apex\Evo`、`E:\Evo-Apex\paiquan-miniprogram`；2026-11-15 用户决定不用 worktree）：worktree 里没有不进 git 的文件（`miniprogram/`、`cloud_sync.py`、`docs/小程序.md`、截图、数据），也看不到别的窗口还没提交的改动。一个 worktree 都不开（用户说"直接不用 worktree 就好"）。Evo 一直在 `main` 上；派圈照它的 `AGENTS.md`（小改动直接提交到 `main`，bug 修复、大功能走 `fix/`、`feat/` 分支）：分支就在主文件夹里切，切之前给同一个文件夹里干活的窗口说一声、工作区干净时才切，做完合回 `main` 马上切回来
  - **窗口之间互相说话**（2026-11-15 用户定的：用户喜欢几个窗口互相交流）：发版、推送、部署云函数、合进 `main`，或者要改别的窗口也在用的东西（同一个文件、云函数、上传的格式、发版的先后）之前，先给开着的相关窗口说一声：说要做什么、问有没有冲突或要等的。做完一件会影响别人的事也说一声：改了什么、对方要注意什么（比如"下一版 Evo 会传武器，发版前要先部署 `evo_pc`"）。收到别的窗口的消息照常回答，要用户拍板的事转给用户，不替用户答应。小事不用广播。Claude 的窗口之间怎么发消息见 CLAUDE.md；别的工具（如 Antigravity）的窗口发不了、也收不到这些消息：动手前先 `git status`、`git diff` 看有没有别的窗口还没提交的改动，要和别的窗口商量的事请用户转告
- **和学弟 wzxlll33 一起开发**（2026-11-07 用户定的；学计算机，GitHub 上的协作者）：需求和所有决定由用户定，他做用户提的需求；他自己的想法先开 Issue，用户同意了才做。`main` 有保护：只能经 PR 合并，要用户批准（`.github/CODEOWNERS` 写的代码负责人），批准以后再推新提交要重新批准；用户是拥有者，照旧可以直接推。用户是最高执行人，只有 wzxlll33 和其他贡献者的改动需要用户审核（2026-11-09 用户定的：GitHub 上关掉了"最后一次推送要别人批准"，用户往贡献者的 PR 分支上推修改以后，自己批准就算数）。
  - **测试版走 `beta` 分支**（2026-11-07 用户定的）：他在功能分支上做，做好直接合进 `beta`（可以直接推，不用 PR；`beta` 不许强推、删除），测试版（如 0.5.5b）都从 `beta` 打包，不进一键更新；测好以后**整个 `beta` 提一个 PR 合进 `main`**，用户批准（某个功能没准备好，先从 `beta` 上撤掉再合）。合并用"Create a merge commit"，保留他的提交（署名）。每次打测试版前先把 `main` 合进 `beta`；**改表结构（`SCHEMA_VERSION`）只在 `beta` 上做**，`main` 不单独改，免得编号撞上（用户的真实数据库已经被 0.5.5b 升到 10）
  - 用户让审他的 PR 时：用大白话讲改了什么、有没有违背项目原则、跑了哪些测试（他那里没有截图，改模型、`storage.py` 的 PR 要在本机跑全部）。只在本机的东西（截图、小程序代码、官网、密钥）先都不给，他要的时候用户再定。不另写专门给他的上手说明。给外部贡献者看的说明在根目录 CONTRIBUTING.md（2026-12-03 用户同意加的，随 PR #37：PR 标题推荐「模块：说明」，英文 `type(scope): 说明` 也收，CI 只提示不拦；GitHub 标签先只用 `bug`、`enhancement`、`waiting-screenshots`，Issue 多了再细分）
- 推送前先 `git fetch`：GitHub 上有合进来的 PR，先合并到本机 `main` 再推
- 推送：先把要推的提交列给用户，用户同意了再推。只推 `main`（`git push origin main`），不用 `git push --all`；本机的 `local/` 分支（`local/site-history`、`local/miniprogram-history`）永远不推；官网仓库 `E:\Evo-Apex\site` 推到私有仓库 `Evo-Apex/site`（`git push origin main`），推之前同样先列给用户
- 发版照 `docs/底座.md`「发布」做：这一版的更新内容（`release/更新内容.txt`，每条一句短话，只写玩家能看到的新东西）先原样贴给用户看，用户点头了才发
- 写给玩家看的文字（界面、更新内容、官网、宣传图）不强调"不联网、数据只在本机"这类卖点（2026-10-24 用户说的）；隐私政策里该写清楚的照实写
- 改动前先说明计划，改动后说明如何验证
- 新增依赖前先说明理由和对内存 / 体积的影响
- 不要删除或覆盖我的截图样本
- 不提交到仓库：`captures/`（测试截图）、`data/`、数据库文件；小程序的 AppSecret、云开发的密钥（也不写进 Evo）；别的玩家的名字和 ID（队友的测试答案只在本机：`tests/replay_20261016_teammates.csv`、`tests/in_match_teammates.json`）
- **小程序和 Evo 里的云同步代码放在哪**（2026-10-24 用户决定小程序不上传 Evo 的 GitHub；2026-12-01 用户改了：派圈助手的仓库已经公开，代码签名又要在 GitHub 上从源码打包）：
  - 小程序「派圈助手」（页面、云函数）在公开仓库 `Evo-Apex/paiquan-miniprogram` 里，集成 Evo 的小程序代码放那里
  - Evo 里打进安装包的云同步代码**在 Evo 仓库里、照常提交**：绑定、上传战绩的 `code/cloud_sync.py`、`code/panel_cloud.py`、`panel/templates/_cloud.html`，国内备用线路 `code/cloud_relay.py`，和测试 `tests/test_cloud_sync.py`、`tests/test_cloud_relay.py`（以前只在本机，之前的提交在本机分支 `local/miniprogram-history`，那个分支照旧不推送）
  - 还是只在本机、不进 Evo 仓库的：`miniprogram/`（只剩派圈助手的预览工具 `paiquan-preview`；以前独立小程序的副本 2026-12-03 删了）、`docs/小程序.md`、`tools/cloud_ping.py`（都写在 `.gitignore` 里）。推送前先查 `git log origin/main..main -- miniprogram docs/小程序.md tools/cloud_ping.py` 为空
  - 小程序的 AppSecret、云开发的密钥照旧不进任何仓库（见上一条）
