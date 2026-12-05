"""首页一键启动游戏（code/game_launch.py、panel_app 的 /launch/*、_quick_launch.html）。

不触碰真实注册表和真实程序：用临时假 .exe 和 SCAN_OVERRIDE / LAUNCH_OVERRIDE 测试：
- 识别逻辑：优先选中正在运行的加速器、Steam 与 EA App 去重、自定义 .exe 路径校验（拒绝相对路径、非 .exe、不存在文件）
- 启动逻辑：一键启动（加速器未运行时拉起加速器并按延迟定时启游戏、delay=0 立刻双启、加速器已运行时直接启游戏、
  未配加速器直接启游戏、游戏已运行时不重复启）、只开加速器、直接启动游戏
- 接口与页面：总览页展示识别结果与三个按钮、无口令 POST 返回 403、保存配置与延迟越界 / 路径无效校验、重新识别接口
- 不误认（2026-12-05 审 PR #51 时补的）：卸载项的图标是卸载程序、名字里带 "bohe" 的别家软件（Bohemia Interactive）、
  EA 版 Apex 卸载项的图标是安装 / 卸载程序，都不当成加速器 / 游戏
- 自定义程序可以自己起名字（2026-12-05 维护者要的）：起了名就显示名字，没起显示程序文件名；名字去掉控制字符、最多 NAME_MAX 个字

运行：python tests/test_quick_launch.py
"""

import json
import re
import sys
import tempfile
from pathlib import Path

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings
import game_launch
import panel_app
import storage


def main():
    print("首页一键启动游戏（识别加速器与游戏、一键启动与配置接口）")
    out = {}
    folder = Path(tempfile.mkdtemp(prefix="evo-launch-"))
    db = folder / "evo.db"
    storage.connect(db).close()
    panel_app.app.config["DB"] = str(db)
    client = panel_app.app.test_client()
    token = panel_app.app.config["TOKEN"]

    acc_uu = folder / "uu_launcher.exe"
    acc_lg = folder / "leigod_launcher.exe"
    custom_game = folder / "r5apex_dx12.exe"
    custom_acc = folder / "myacc.exe"
    bad_file = folder / "note.txt"
    for p in (acc_uu, acc_lg, custom_game, custom_acc, bad_file):
        p.write_bytes(b"MZ")

    fake_games = [{"id": "steam", "name": "Apex Legends（Steam）", "kind": "uri",
                   "target": game_launch.STEAM_URI, "path": str(folder / "SteamApex")}]
    fake_accs = [
        {"id": "leigod", "name": "雷神加速器", "exes": ["leigod.exe", "leigod_launcher.exe"], "path": str(acc_lg)},
        {"id": "uu", "name": "网易 UU 加速器", "exes": ["uu.exe", "uu_launcher.exe"], "path": str(acc_uu)},
    ]
    launched = []
    timers = []

    class FakeTimer:
        def __init__(self, delay, fn):
            self.delay, self.fn, self.daemon, self.started = delay, fn, False, False

        def start(self):
            self.started = True
            timers.append(self)

    real_scan, real_launch = game_launch.SCAN_OVERRIDE, game_launch.LAUNCH_OVERRIDE
    game_launch.SCAN_OVERRIDE = lambda: (list(fake_games), list(fake_accs))
    game_launch.LAUNCH_OVERRIDE = lambda kind, target: launched.append((kind, target))
    try:
        app_settings.set_value(game_launch.SETTING_KEY, None)

        # 1. 路径安全校验
        out["自定义路径校验：接受存在的绝对路径 .exe，拒绝相对路径、非 .exe、不存在文件"] = (
            game_launch.valid_exe(str(custom_game)) == str(custom_game)
            and game_launch.valid_exe(str(bad_file)) is None
            and game_launch.valid_exe("relative.exe") is None
            and game_launch.valid_exe(str(folder / "missing.exe")) is None)

        # 2. 识别与自动优先选中运行中的加速器
        st_idle = game_launch.view(settings={}, processes=[])
        st_uu_on = game_launch.view(settings={}, processes=[(100, "uu_launcher.exe")])
        st_game_on = game_launch.view(settings={}, processes=[(200, "r5apex_dx12.exe")])
        out["默认选第一个识别到的游戏；多个加速器时优先选中正在运行的那个；横条里的加速器简称去掉「加速器」三个字"] = (
            st_idle["selected_game"]["id"] == "steam" and st_idle["selected_acc"]["id"] == "leigod"
            and [a["short"] for a in st_idle["accelerators"]] == ["雷神", "网易 UU"]
            and game_launch.short_name("加速器") == "加速器"
            and not st_idle["acc_running"] and not st_idle["game_running"]
            and st_uu_on["selected_acc"]["id"] == "uu" and st_uu_on["acc_running"]
            and st_game_on["game_running"])

        # 3. 一键启动：加速器未运行时先开加速器并按延迟定时启动游戏
        launched.clear()
        timers.clear()
        ok, res = game_launch.run("both", settings={"quick_launch": {"delay": 6}}, processes=[], timer_factory=FakeTimer)
        out["一键启动（加速器未运行）：立刻拉起加速器，并按延迟定时启动游戏"] = (
            ok and res["delayed"] == 6 and launched == [("exe", str(acc_lg))]
            and len(timers) == 1 and timers[0].delay == 6 and timers[0].started)
        timers[0].fn()
        out["延迟到点后自动拉起 Steam 版 Apex"] = launched == [("exe", str(acc_lg)), ("uri", game_launch.STEAM_URI)]

        # 4. 延迟为 0：立刻双启；加速器已在运行：直接启游戏；游戏已在运行：不重复启动
        launched.clear()
        ok0, res0 = game_launch.run("both", settings={"quick_launch": {"delay": 0}}, processes=[], timer_factory=FakeTimer)
        out["延迟设 0 秒：一键启动同时拉起加速器与游戏"] = (
            ok0 and res0["delayed"] == 0 and launched == [("exe", str(acc_lg)), ("uri", game_launch.STEAM_URI)])

        launched.clear()
        ok_run, _ = game_launch.run("both", settings={}, processes=[(100, "uu_launcher.exe")], timer_factory=FakeTimer)
        out["加速器已在运行：一键启动直接启动游戏，不重复拉起加速器"] = (
            ok_run and launched == [("uri", game_launch.STEAM_URI)])

        launched.clear()
        ok_dup, res_dup = game_launch.run("both", settings={}, processes=[(200, "r5apex_dx12.exe")])
        out["Apex 已在运行：一键启动不再重复拉起"] = ok_dup and not launched and "已经在运行" in res_dup["text"]

        # 5. 只开加速器 & 直接启动游戏
        launched.clear()
        ok_acc, _ = game_launch.run("accelerator", settings={}, processes=[])
        ok_g, _ = game_launch.run("game", settings={}, processes=[])
        out["只开加速器 / 直接启动游戏各自独立拉起对应目标"] = (
            ok_acc and ok_g and launched == [("exe", str(acc_lg)), ("uri", game_launch.STEAM_URI)])

        # 6. 总览页渲染、CSRF 保护与配置保存接口
        home = client.get("/").get_data(as_text=True)
        m_state = re.search(r'<script type="application/json" id="ql-state">(.*?)</script>', home, re.S)
        page_state = json.loads(m_state.group(1)) if m_state else {}
        out["总览页一键启动是一条横条（Steam 端 / EA 端、加速器菜单、一键启动），状态给脚本画，配置在对话框里"] = (
            'id="quick-launch"' in home and 'id="ql-seg"' in home and 'id="ql-acc-btn"' in home and 'id="ql-menu"' in home
            and "Steam 端" in home and "EA 端" in home and "一键启动" in home and "只开加速器" in home
            and page_state.get("selected_game", {}).get("id") == "steam"
            and [a["id"] for a in page_state.get("accelerators", [])] == ["leigod", "uu"]
            and '<dialog class="dialog launch-dialog" id="ql-dialog"' in home and 'id="ql-config"' in home
            and "直接启动游戏" in home and "雷神加速器" in home and "Apex Legends（Steam）" in home)

        no_tok = client.post("/launch/run", data={"action": "both"},
                             headers={"X-Evo-Fetch": "1", "Origin": "http://localhost"})
        # 一键启动允许原生表单提交，但要认得出是从本面板页面发的：
        # 跨站来源、不透明来源、端口不对、没有 Origin 又不是同源，都不许拉起本机程序
        launched.clear()
        my_origin = "http://" + client.application.config["SERVER_NAME"] if client.application.config.get("SERVER_NAME") else "http://localhost"
        cross_run = client.post("/launch/run", data={"token": token, "action": "game"},
                                headers={"Origin": "https://example.com"})
        cross_config = client.post("/launch/config", data={"token": token, "game": "custom", "game_path": str(custom_game),
                                                          "accelerator": "none", "delay": "5"},
                                  headers={"Origin": "http://127.0.0.1:5000"})
        null_origin = client.post("/launch/run", data={"token": token, "action": "game"},
                                  headers={"Origin": "null"})
        bad_port = client.post("/launch/run", data={"token": token, "action": "game"},
                               headers={"Origin": "http://localhost:9999"})
        no_origin = client.post("/launch/run", data={"token": token, "action": "game"})
        bad_delay = client.post("/launch/config", data={"token": token, "game": "steam", "accelerator": "uu", "delay": "99"},
                                headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        bad_path = client.post("/launch/config",
                               data={"token": token, "game": "custom", "game_path": str(bad_file), "accelerator": "none", "delay": "5"},
                               headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        saved = client.post("/launch/config",
                            data={"token": token, "game": "custom", "game_path": str(custom_game),
                                  "accelerator": "custom", "accelerator_path": str(custom_acc), "delay": "8"},
                            headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        status = client.get("/launch/status?refresh=1").get_json() or {}
        launched.clear()  # 前面跨站请求被拦下后，只清一次，再验正常启动
        # 无脚本的原生表单：同源的 Sec-Fetch-Site 就是它的来源凭据
        native = client.post("/launch/run", data={"token": token, "action": "game"},
                             headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
        run_r = client.post("/launch/run", data={"token": token, "action": "game"},
                            headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        out["接口校验：无口令 403、跨站/不透明/端口不符/来源不明 403、原生同源表单可用、延迟越界/非 exe 路径 400、保存自定义路径后生效并可启动"] = (
            no_tok.status_code == 403 and cross_run.status_code == 403 and cross_config.status_code == 403
            and null_origin.status_code == 403 and bad_port.status_code == 403 and no_origin.status_code == 403
            and bad_delay.status_code == 400 and bad_path.status_code == 400
            and saved.status_code == 200 and (saved.get_json() or {}).get("ok") is True
            and status.get("ok") is True and status["state"]["selected_game"]["target"] == str(custom_game)
            and status["state"]["selected_acc"]["path"] == str(custom_acc) and status["state"]["config"]["delay"] == 8
            and native.status_code in (200, 302) and run_r.status_code == 200
            and launched == [("exe", str(custom_game)), ("exe", str(custom_game))])

        # 7. 不误认：只认清单里的程序名
        uninst = folder / "uninst.exe"
        bohemia = folder / "BohemiaLauncher.exe"
        for f in (uninst, bohemia):
            f.write_bytes(b"MZ")
        empty_dir = folder / "acc_dir_empty"
        empty_dir.mkdir()
        accs_found = game_launch._scan_accelerators(uninstall=[
            {"name": "Bohemia Interactive Launcher", "icon": str(bohemia), "location": ""},
            {"name": "UU加速器", "icon": f'"{uninst}",0', "location": str(empty_dir)},
            {"name": "雷神加速器", "icon": f'"{acc_lg}",0', "location": ""},
        ])
        games_found = game_launch._scan_games(uninstall=[
            {"name": "Apex Legends", "icon": str(uninst), "location": str(empty_dir)},
        ])
        out["不误认：卸载程序、Bohemia 的程序不当加速器，EA 卸载项的卸载程序不当游戏；清单里的程序照常认"] = (
            [(a["id"], a["path"]) for a in accs_found] == [("leigod", str(acc_lg))]
            and not any(g.get("target") == str(uninst) or g.get("path") == str(uninst) for g in games_found))

        # 8. 自定义程序起名字
        named = client.post("/launch/config",
                            data={"token": token, "game": "custom", "game_path": str(custom_game),
                                  "game_name": "  我的\x07Apex  ",
                                  "accelerator": "custom", "accelerator_path": str(custom_acc),
                                  "accelerator_name": "加" * 30, "delay": "5"},
                            headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        named_state = (named.get_json() or {}).get("state") or {}
        named_page = client.get("/").get_data(as_text=True)
        unnamed = client.post("/launch/config",
                              data={"token": token, "game": "custom", "game_path": str(custom_game), "game_name": "",
                                    "accelerator": "none", "accelerator_name": "没填路径的名字不存", "delay": "5"},
                              headers={"X-Evo-Fetch": "1", "Origin": my_origin})
        unnamed_state = (unnamed.get_json() or {}).get("state") or {}
        out["自定义程序起名字：显示起的名字（去掉控制字符、最多 20 字），没起显示文件名，没填路径不存名字，下拉框里自定义只有一项"] = (
            named.status_code == 200 and named_state.get("selected_game", {}).get("name") == "我的Apex"
            and named_state.get("selected_acc", {}).get("name") == "加" * game_launch.NAME_MAX
            and "我的Apex" in named_page and 'name="game_name"' in named_page and 'name="accelerator_name"' in named_page
            and named_page.count('<option value="custom"') == 2
            and unnamed.status_code == 200
            and unnamed_state.get("selected_game", {}).get("name") == "自定义（r5apex_dx12.exe）"
            and unnamed_state.get("config", {}).get("accelerator_name") == "")
    finally:
        game_launch.SCAN_OVERRIDE = real_scan
        game_launch.LAUNCH_OVERRIDE = real_launch
        app_settings.set_value(game_launch.SETTING_KEY, None)
    return report(out)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
