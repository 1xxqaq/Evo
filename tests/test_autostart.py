"""开机自动启动（autostart.py）：Windows 开机启动项（注册表 HKCU 的 Run）。

- 开、关、读状态；在任务管理器"启动应用"里关掉了显示关，在 Evo 里重新打开时恢复
- 启动项指向另一个位置的 Evo：那个还在就不动；不在了（程序换了位置），打开 Evo 时改成现在这个
- 装了安装版、旧的压缩包版还在（2026-11-30）：用同一份数据时接过来，反过来不接
- 用源码运行、在压缩包里直接打开：不能设置
- 被安全软件拦住（写不进去、写了没生效）：返回没开成
- 面板：没开着时首页问（回答了"自动检查新版本"以后才问）：开启、15 天之后提醒（之后多一个永远不再提醒）；
  设置页的开关（关掉也算推迟一次）；没开成的提示（用户定的说法）
全部写在测试用的注册表位置（HKCU\\Software\\Evo-test），跑完删掉，不碰真正的开机启动项。

运行：python tests/test_autostart.py
"""

import sys
import tempfile
import time
import winreg
from pathlib import Path
from unittest import mock

from fake_game import ROOT, report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings  # noqa: E402
import autostart  # noqa: E402
import panel_app  # noqa: E402
import storage  # noqa: E402
import telemetry  # noqa: E402

TEST_KEY = r"Software\Evo-test"
autostart.RUN_KEY = TEST_KEY + r"\Run"
autostart.APPROVED_KEY = TEST_KEY + r"\StartupApproved"
EXE = ROOT / "_autostart_test" / "Evo.exe"  # 不在临时文件夹里、不用真的存在
OTHER = Path(sys.executable).resolve()  # "另一个位置的 Evo"：要一个真的存在的文件
DISABLED = bytes([3, 0, 0, 0]) + bytes(8)  # 任务管理器里关掉后 Windows 写的值（第一个字节单数）


def run_value():
    return autostart._read(autostart.RUN_KEY)


def set_run(text):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, autostart.VALUE_NAME, 0, winreg.REG_SZ, text)


def turn_off_in_windows():
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, autostart.APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, autostart.VALUE_NAME, 0, winreg.REG_BINARY, DISABLED)


def remove_test_key():
    for sub in (autostart.RUN_KEY, autostart.APPROVED_KEY, TEST_KEY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
        except FileNotFoundError:
            pass


def module_checks():
    out = {}
    out["启动项的命令读得出程序：带引号和参数、不带引号"] = (
        autostart.target(r'"D:\Evo Tracker\Evo.exe" --background') == Path(r"D:\Evo Tracker\Evo.exe")
        and autostart.target(r"D:\Evo\Evo.exe --background") == Path(r"D:\Evo\Evo.exe")
        and autostart.target("") is None)

    with mock.patch.object(autostart, "EXE", None):
        out["用源码运行：不能设置（写明原因），开不了"] = "源码" in (autostart.unavailable() or "") and not autostart.enable()
    with mock.patch.object(autostart, "EXE", Path(tempfile.gettempdir()) / "Evo-0.4.0" / "Evo" / "Evo.exe"):
        out["在压缩包里直接打开（临时文件夹）：不能设置"] = "压缩包" in (autostart.unavailable() or "")

    with mock.patch.object(autostart, "EXE", EXE):
        out["打包好的 Evo：能设置"] = autostart.unavailable() is None
        out["一开始：关着"] = autostart.status() == {"on": False, "off_in_windows": False, "other": None}
        out["打开：成功"] = autostart.enable()
        out["启动项写的是 \"Evo.exe\" --background，状态是开着"] = (
            run_value() == f'"{EXE}" --background' and autostart.status()["on"])
        logs = []
        autostart.after_start(logs.append)
        out["打开 Evo 时日志写\"开机自启：已开启\"，启动项不变"] = logs == ["开机自启：已开启"] and run_value() == f'"{EXE}" --background'

        turn_off_in_windows()
        now = autostart.status()
        out["在任务管理器里关掉了：显示关，并说明是在 Windows 里关的"] = not now["on"] and now["off_in_windows"]
        out["在 Evo 里重新打开：Windows 的\"关掉\"记录删掉，显示开着"] = (
            autostart.enable() and autostart._read(autostart.APPROVED_KEY) is None and autostart.status()["on"])

        turn_off_in_windows()
        out["关掉：启动项和 Windows 的记录都删掉"] = (
            autostart.disable() and run_value() is None and autostart._read(autostart.APPROVED_KEY) is None)
        out["本来就没有时再关：也算关好了"] = autostart.disable()

        set_run(f'"{OTHER}" --background')
        now = autostart.status()
        out["启动项指向另一个还在的 Evo：显示关，写出那个位置"] = not now["on"] and now["other"] == str(OTHER)
        logs = []
        autostart.after_start(logs.append)
        out["那个 Evo 还在：打开时不改它"] = run_value() == f'"{OTHER}" --background' and "另一个位置" in logs[0]
        out["关掉：不动另一个 Evo 的启动项"] = autostart.disable() and run_value() == f'"{OTHER}" --background'
        out["打开：换成现在这个"] = autostart.enable() and autostart.status()["on"]

        gone = ROOT / "_autostart_gone" / "Evo.exe"
        set_run(f'"{gone}" --background')
        logs = []
        autostart.after_start(logs.append)
        out["程序换了位置（原来的 Evo.exe 不在了）：打开时改成现在这个，写进日志"] = (
            run_value() == f'"{EXE}" --background' and "已经不在了" in logs[0] and logs[-1] == "开机自启：已开启")

        autostart.disable()
        with mock.patch.object(autostart, "_write", side_effect=PermissionError("拒绝访问")):
            out["写不进去（安全软件拒绝）：没开成"] = not autostart.enable() and run_value() is None
        with mock.patch.object(autostart, "_write", lambda exe: None):
            out["写了没生效（安全软件悄悄拦住）：读回来核对，没开成"] = not autostart.enable()
        logs = []
        autostart.after_start(logs.append)
        out["关着时打开 Evo：什么都不改、日志不写"] = logs == [] and run_value() is None
    return out


def panel_checks():
    out = {}
    panel_app.app.config["DB"] = str(Path(tempfile.mkdtemp(prefix="evo-autostart-")) / "panel.db")
    storage.connect(panel_app.app.config["DB"]).close()
    client, token = panel_app.app.test_client(), panel_app.app.config["TOKEN"]
    ask = "是否选择开机自启Evo？"  # 2026-12-02 用户写的说法
    later, never = "15天之后提醒我", "永远不再提醒我"

    def flat(html):  # 模板里属性分几行写：空白合成一个空格再比
        return " ".join(html.split())

    def page(url="/"):
        return flat(client.get(url).get_data(as_text=True))

    def post(url="/settings/autostart", **form):
        return client.post(url, data={"token": token, **form}, follow_redirects=True)

    def posted(url="/settings/autostart", **form):
        return flat(post(url, **form).get_data(as_text=True))

    def reset():
        for key in (autostart.REMIND_KEY, autostart.NEVER_KEY, "autostart_asked"):
            app_settings.set_value(key, None)

    def remind_after():
        return app_settings.get(autostart.REMIND_KEY) or 0

    def about_15_days(value):
        return abs(value - (time.time() + 15 * 86400)) < 60

    remove_test_key()  # 上一组（安装版接过来）留下的启动项指向别的 Evo：那样首页不问
    with mock.patch.object(autostart, "EXE", EXE):
        app_settings.set_value("update_auto", None)
        app_settings.set_value(telemetry.CONSENT_KEY, None)
        reset()
        first = page()
        out["第一次打开：先只问\"自动检查新版本\"，不同时问开机自启"] = "要不要自动检查新版本和公告？" in first and ask not in first
        app_settings.set_value("update_auto", False)
        home = page()
        out["回答了检查更新以后：首页（总览）顶部问开机自启，用户写的说明，按钮\"开启\"和\"15天之后提醒我\""] = (
            ask in home and "Evo在后台静默运行，占用内存和CPU极少" in home and ">开启</button>" in home and later in home)
        out["还没推迟过：没有\"永远不再提醒我\""] = never not in home
        matches = page("/matches")
        out["别的页面不问开机自启；这时也先不问匿名统计（一次只问一件事）"] = (
            ask not in matches and "愿意发送匿名的对局数据" not in matches)
        app_settings.set_value("autostart_asked", True)
        out["以前点过\"不用了\"（autostart_asked）的老玩家：照样问"] = ask in page()

        got = posted(on="1", next="/")
        out["点\"开启\"：开好，提示开了，不再问"] = (
            autostart.status()["on"] and "已开启开机自动启动" in got and ask not in got)

        settings = page("/settings")
        out["设置页：第一栏叫\"常规\"，有开机自动启动的开关，显示开着"] = (
            '<h2 id="h-general">常规</h2>' in settings and 'aria-labelledby="autostart-name"' in settings
            and 'aria-checked="true" aria-labelledby="autostart-name"' in settings)
        out["设置页底部\"还在开发中\"不再提开机自动启动"] = "开机自动启动、每局结束后的通知" not in settings

        got = posted(on="0", inline="1", next="/settings")
        out["设置页关掉：启动项删掉，开关显示关"] = (
            run_value() is None and 'aria-checked="false" aria-labelledby="autostart-name"' in got)
        out["设置页关掉也算推迟一次：15 天以内首页不问"] = about_15_days(remind_after()) and ask not in page()

        reset()
        got = posted("/settings/autostart/remind", when="later", next="/")
        out["点\"15天之后提醒我\"：不开，提示 15 天之后再提醒，记下 15 天以后的时间，首页不再问"] = (
            run_value() is None and "15 天之后再提醒你" in got and about_15_days(remind_after()) and ask not in got)
        with mock.patch.object(autostart.time, "time", return_value=time.time() + 14 * 86400):
            out["过了 14 天：还不问"] = ask not in page()
        with mock.patch.object(autostart.time, "time", return_value=time.time() + 15 * 86400 + 60):
            again = page()
            out["过了 15 天：又问，这次多一个\"永远不再提醒我\""] = ask in again and later in again and never in again
            got = posted("/settings/autostart/remind", when="never", next="/")
            out["点\"永远不再提醒我\"：不开，以后不再问"] = (
                run_value() is None and app_settings.get(autostart.NEVER_KEY) is True
                and "以后不再提醒" in got and ask not in got)
        with mock.patch.object(autostart.time, "time", return_value=time.time() + 400 * 86400):
            out["不再提醒以后，过多久都不问"] = ask not in page()
        out["不再提醒以后，设置页的开关照样能开"] = "已开启开机自动启动" in posted(on="1", next="/settings")
        autostart.disable()

        reset()
        turn_off_in_windows()
        set_run(f'"{EXE}" --background')
        out["在任务管理器里关掉了（现在开机不会启动）：照样问"] = ask in page()
        out["设置页写明是在 Windows 的启动应用里关掉的"] = "启动应用" in page("/settings")
        autostart.disable()

        set_run(f'"{OTHER}" --background')
        out["启动项指向另一个位置的 Evo：不问（免得两个来回抢）"] = ask not in page()
        remove_test_key()

        with mock.patch.object(autostart, "_write", side_effect=PermissionError("拒绝访问")):
            got = posted(on="1", inline="1", next="/settings")
            out["设置页开关没开成：开关下面写\"没有成功开启自启，请检查是否被杀毒软件拦截\"，开关还是关"] = (
                'id="autostart-error" role="alert">没有成功开启自启，请检查是否被杀毒软件拦截<' in got
                and 'aria-checked="false" aria-labelledby="autostart-name" aria-describedby="autostart-error"' in got)
            out["这句提示只显示一次"] = "没有成功开启自启" not in page("/settings")
            reset()
            got = posted(on="1", next="/")
            out["首页提问点了没开成：提示写在页面顶部，提问还在"] = (
                'class="flash flash-error" role="status">没有成功开启自启，请检查是否被杀毒软件拦截<' in got and ask in got)

        out["没带口令：拒绝"] = (client.post("/settings/autostart", data={"on": "1"}).status_code == 403
                            and client.post("/settings/autostart/remind", data={"when": "later"}).status_code == 403)
        out["不认识的选项：拒绝"] = post("/settings/autostart/remind", when="soon").status_code == 400

    with mock.patch.object(autostart, "EXE", None):
        reset()
        out["用源码运行：不问"] = ask not in page()
        settings = page("/settings")
        out["用源码运行：设置页的开关变灰，写明原因"] = (
            "用源码运行时不能设置" in settings and 'aria-labelledby="autostart-name" disabled' in settings)
        out["用源码运行：提交开关、推迟都被拒绝"] = (
            post(on="1").status_code == 400 and post("/settings/autostart/remind", when="later").status_code == 400)
    app_settings.set_value("update_auto", None)
    reset()
    return out


def takeover_checks():
    """2026-11-30：装了安装版、旧的压缩包版还在时，开机自启接过来（同一份数据才接；这个不是安装版、那个也是安装版都不接）。"""
    import paths

    out = {}
    root = Path(tempfile.mkdtemp(prefix="evo-takeover-"))

    def evo(rel, installed=False):
        exe = root / rel / "Evo.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        if installed:
            (exe.parent / "unins000.exe").write_bytes(b"")
            (exe.parent / "unins000.dat").write_bytes(b"")
        return exe

    me = evo("inst/Evo Tracker", installed=True)
    old = evo("Downloads/Evo-0.7.6-win64/Evo")
    data = old.parent.parent / "Evo Tracker Data"
    (data / "data").mkdir(parents=True)
    (data / "data" / "evo.db").write_bytes(b"x")
    with mock.patch.object(paths, "_in_temp", lambda p: False):
        out["安装版 + 用同一份数据的压缩包版：接过来"] = autostart.takes_over(old, me=me, data_dir=data)
        out["用的不是同一份数据：不接"] = not autostart.takes_over(old, me=me, data_dir=root / "别的数据")
        out["这个不是安装版：不接"] = not autostart.takes_over(old, me=evo("zip2/Evo"), data_dir=data)
        out["那个也是安装版：不接（免得两个来回抢）"] = not autostart.takes_over(
            evo("inst2/Evo", installed=True), me=me, data_dir=data)
        logs = []
        set_run(autostart.command(old))
        with mock.patch.object(autostart, "EXE", me), mock.patch.object(paths, "DATA_DIR", data):
            autostart.after_start(logs.append)
        out["打开安装版时：启动项改成安装版，日志写原因"] = (
            autostart.target(run_value()) == me and any("压缩包版" in line for line in logs))
        set_run(autostart.command(old))
        with mock.patch.object(autostart, "EXE", me), mock.patch.object(paths, "DATA_DIR", root / "别的数据"):
            autostart.after_start(logs.append)
        out["数据不一样时：启动项不动"] = autostart.target(run_value()) == old
    return out


def main():
    print("开机自动启动（注册表启动项、任务管理器里关掉、换了程序位置、装了安装版、被拦住、面板）")
    remove_test_key()
    try:
        checks = {**module_checks(), **takeover_checks(), **panel_checks()}
    finally:
        remove_test_key()
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
