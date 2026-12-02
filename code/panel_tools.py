"""Evo 窗口的「工具」页面（2026-12-02 用户定的：一个长期的百宝箱；侧边栏在"电竞"下面）：一页卡片，点一张进那个工具。

- /tools（tools.html）：卡片墙，每个工具一张（图标、名字、一句话），清单是下面的 TOOLS。以后加工具就往里加一张
- /tools/launch-options（tools_launch.html）：Apex 启动项，像买菜一样点想要的，下面的框里拼好一整行、一键复制
  （清单在 launch_options.py；只生成文字，不替玩家改 Steam / EA App，也不读游戏的任何文件）
子页上侧边栏的"工具"照样是选中的（_side.html）。规则见 docs/面板.md"工具页"。
"""

from flask import Blueprint, render_template

import launch_options

bp = Blueprint("tools", __name__)
# 工具页的卡片：(页面, 名字, 一句话, 图标)。图标是 24×24 的线条画（和侧边栏一样 stroke 2），写在 tools.html 的 tool_icons 里
TOOLS = (
    ("tools.launch", "启动项", "点选想要的 Apex 启动项，拼成一行，一键复制到 Steam 或 EA App", "launch"),
)


@bp.route("/tools")
def page():
    return render_template("tools.html", tools=TOOLS)


@bp.route("/tools/launch-options")
def launch():
    return render_template("tools_launch.html", groups=launch_options.GROUPS, where=launch_options.WHERE,
                           credit=launch_options.CREDIT)
