"""工具页「启动项」的清单（2026-12-02 用户要的；最早参考了 shengerq 在 PR #25 里给的那份，一项一项核实过）。

页面在 panel_tools.launch / tools_launch.html：玩家像买菜一样点想要的，页面把选上的按这里的顺序拼成一行，复制到 Steam / EA App。
Evo 只生成文字，不替玩家改 Steam / EA App 的设置（2026-12-05 用户又定了一次：Steam 只读取 + 复制）。
玩家同意以后能读出某个 Steam 账号现在的启动项、换进页面里改（panel_tools.local_config、steam_apex_options.py），改好照样复制、自己粘贴。

GROUPS：每组一张卡片（id、标题），里面
- sets：几项里只能选一个的（窗口模式、配音……）：id、标题、options，可以有 note（写在标题下面，几项共用的说明）
- items：各自独立的几项
每一项：id（存在玩家电脑上，改名会丢掉玩家选过的，别随便改）、label（名字）、args（参数；要填数字的写成 {key}）、
note（一句话：实际会怎样）、fields（要填的数字：key、label、unit、default、min、max；没有就不写）。
核实下来已经没用、或者说法对不上的不放（用户定的）。每项为什么这样写见 docs/面板.md"工具页"。
"""

import re

CREDIT = {"name": "shengerq", "url": "https://github.com/shengerq"}  # 启动项页最下面一行的感谢（用户定的：点名字打开他的 GitHub）
WHERE = (  # 页面右边"贴到哪儿"
    ("Steam", "库 → 右键 Apex Legends → 属性 → 通用 → 启动选项"),
    ("EA App", "库 → Apex Legends 卡片上的「⋯」→ 查看属性 → 高级启动选项（在 Steam 买的要在 Steam 里设）"),
)

GROUPS = (
    {"id": "perf", "title": "帧数和信息", "sets": (
        {"id": "fps", "title": "最高帧数", "options": (
            {"id": "fps_cap", "label": "锁帧", "args": "+fps_max {fps}", "note": "最高帧数锁在这个数",
             "fields": ({"key": "fps", "label": "最高帧数", "unit": "FPS", "default": 144, "min": 30, "max": 1000},)},
            {"id": "fps_uncap", "label": "不锁帧", "args": "+fps_max 0", "note": "不另外限制最高帧数（游戏自己还有上限）"},
        )},
    ), "items": (
        {"id": "lobby_fps", "label": "大厅不锁 60 帧", "args": "+lobby_max_fps 0", "note": "大厅和菜单里不再锁在 60 帧"},
        {"id": "showfps", "label": "显示帧数", "args": "+cl_showfps 1", "note": "屏幕角上显示帧数和网络信息"},
        {"id": "showpos", "label": "显示速度和位置", "args": "+cl_showpos 1", "note": "左上角显示移动速度、位置和视角"},
        {"id": "input_thread", "label": "画面不占输入的核心", "args": "-no_render_on_input_thread",
         "note": "官方给的：6 核以上的 CPU 可能更顺，核心少的可能反而更卡"},
        {"id": "reflex", "label": "N 卡低延迟（Reflex）", "args": "+gfx_nvnUseLowLatency 1",
         "note": "打开 NVIDIA Reflex 低延迟，只对 N 卡有用；和游戏设置里打开 NVIDIA Reflex 一样"},
    )},
    {"id": "display", "title": "画面和窗口", "sets": (
        {"id": "window", "title": "窗口模式", "options": (
            {"id": "fullscreen", "label": "全屏", "args": "-fullscreen", "note": "用全屏启动"},
            {"id": "windowed", "label": "窗口", "args": "-window", "note": "用带边框的窗口启动"},
            {"id": "borderless", "label": "无边框窗口", "args": "-window -noborder", "note": "用不带边框的窗口启动"},
        )},
        {"id": "fov", "title": "视野（FOV）", "note": "游戏设置里最多调到 110，这两个都比它大：看得更宽，远处的东西显得更小", "options": (
            {"id": "fov_120", "label": "视野约 120", "args": "+cl_fovScale 1.7", "note": "相当于设置里调到约 120"},
            {"id": "fov_116", "label": "视野约 116", "args": "+cl_fovScale 1.6325", "note": "相当于设置里调到约 116"},
        )},
    ), "items": (
        {"id": "res", "label": "分辨率", "args": "-w {w} -h {h}",
         "note": "游戏画面用这个分辨率；4:3 拉伸常见 1440×1080、1920×1440、2560×1920，16:10 常见 1920×1200、2560×1600",
         "fields": ({"key": "w", "label": "宽", "unit": "", "default": 1920, "min": 640, "max": 7680},
                    {"key": "h", "label": "高", "unit": "", "default": 1080, "min": 480, "max": 4320})},
        {"id": "letterbox", "label": "去黑边", "args": "+mat_letterbox_aspect_goal 0 +mat_letterbox_aspect_threshold 0",
         "note": "4:3、16:10 拉伸时铺满屏幕、不留黑边（有的电脑还要在显卡设置里把缩放改成全屏）"},
        {"id": "softened", "label": "低暴力画面", "args": "+cl_is_softened_locale 1", "note": "击杀时不溅血，换成红色闪光"},
    )},
    {"id": "startup", "title": "启动", "sets": (), "items": (
        {"id": "novid", "label": "跳过开场动画", "args": "-novid", "note": "开游戏时不放开场视频"},
    )},
    {"id": "audio", "title": "配音", "sets": (
        {"id": "voice", "title": "配音语言",
         "note": "只换配音，界面文字不变；电脑上要有这种语言的语音文件，没有的先把游戏语言切过去下载一次", "options": (
            {"id": "voice_zh", "label": "中文配音", "args": "+miles_language mandarin", "note": "传奇们说中文"},
            {"id": "voice_en", "label": "英文配音", "args": "+miles_language english", "note": "传奇们说英文"},
            {"id": "voice_ja", "label": "日语配音", "args": "+miles_language japanese", "note": "传奇们说日语"},
        )},
    ), "items": ()},
)

FIELD = re.compile(r"\{(\w+)\}")


def entries():
    """所有项，按页面上的顺序（每组先"选一个"的，再各自独立的）：(组 id, 选一个的组 id 或 None, 项)。"""
    for group in GROUPS:
        for one in group["sets"]:
            for item in one["options"]:
                yield group["id"], one["id"], item
        for item in group["items"]:
            yield group["id"], None, item


def preview(item):
    """页面上每一项下面写的参数：要填数字的先填上默认值。"""
    values = {f["key"]: f["default"] for f in item.get("fields", ())}
    return FIELD.sub(lambda m: str(values[m.group(1)]), item["args"])


def _add_previews():
    for _, _, item in entries():
        item["preview"] = preview(item)


_add_previews()


def export():
    """给方案分享的服务器（server/community）按白名单检查用的清单，按页面上的顺序：
    [{"id", "set"（选一个的组 id 或 None）, "label", "args", "fields": [{"key", "min", "max"}]}]。
    tools/community_options.py 把它写成 server/community/options.js。"""
    return [{"id": item["id"], "set": set_id, "label": item["label"], "args": item["args"],
             "fields": [{"key": f["key"], "min": f["min"], "max": f["max"]} for f in item.get("fields", ())]}
            for _, set_id, item in entries()]
