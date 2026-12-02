"""把工具页「启动项」的清单（code/launch_options.py）写成 server/community/options.js：方案分享的服务器按它检查玩家传的方案
（只收清单里的项、数字在范围里、"选一个"的组只选一个）。改了 launch_options.GROUPS 以后运行一次、再部署 server/community；
tests/test_community.py 检查两边对得上。

运行：python tools/community_options.py
"""

import json
from pathlib import Path

import code_path  # noqa: F401  （让下面能 import 程序代码）
import launch_options

OUT = Path(__file__).resolve().parent.parent / "server" / "community" / "options.js"
HEAD = ("// 自动生成，别手改：python tools/community_options.py 从 code/launch_options.py 写的（工具页「启动项」的清单）。\n"
        "// 方案分享的服务器按它检查玩家传的方案：只收清单里的项、数字在范围里、\"选一个\"的组（set）只选一个。顺序就是页面上的顺序\n")


def render():
    return HEAD + "export const OPTIONS = " + json.dumps(launch_options.export(), ensure_ascii=False, indent=2) + ";\n"


def main():
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"写好了 {OUT}（{len(launch_options.export())} 项）")


if __name__ == "__main__":
    main()
