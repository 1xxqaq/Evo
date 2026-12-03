"""找以前的战绩（old_data.py，2026-12-02 反馈版 #63）：新的 Evo 用的是还没有战绩的数据文件夹时，找这台电脑上以前的战绩，
窗口顶部问一次要不要接着用。

- 去哪找：开机自启的 Evo 会用的数据、C 盘指路文件原来记的、安装版登记的数据文件夹和程序文件夹；上次找到、没回答的也算
- 要有战绩、叫 Evo Tracker Data、不是现在这份、没说过"不用"；几份里选最近一局最晚的
- 现在这份有战绩、用源码运行、环境变量指定的数据文件夹：不找、不问
- 回答："接着用"走设置页"改用那份数据"（data_move.start），"不用了"这一份以后不再问
- 面板：顶部的卡片比别的提问先出来，别的提问等它；Apex 开着时主按钮不能点、写原因
注册表都写在测试用的位置（HKCU\\Software\\Evo-test-olddata），跑完删掉；不碰真的开机启动项和登记。

运行：python tests/test_old_data.py
"""

import shutil
import sqlite3
import tempfile
import winreg
from pathlib import Path
from unittest import mock

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings  # noqa: E402
import data_move  # noqa: E402
import old_data  # noqa: E402
import panel_app  # noqa: E402
import paths  # noqa: E402

BASE_KEY = r"Software\Evo-test-olddata"
RUN_KEY = BASE_KEY + r"\Run"
UNINSTALL_KEY = BASE_KEY + r"\Uninstall\{TEST}_is1"
ROOT = Path(tempfile.mkdtemp(prefix="evo-olddata-"))


def remove_keys():
    for sub in (RUN_KEY, UNINSTALL_KEY, BASE_KEY + r"\Uninstall", BASE_KEY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
        except OSError:
            pass


def set_value(key_path, name, value):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def data_folder(path, games, last="2026-11-29 19:55:24"):
    """建一个数据文件夹，里面的数据库有 games 局（最近一局 last）。games 为 None：只建文件夹、没有数据库。"""
    path = Path(path)
    (path / "data").mkdir(parents=True, exist_ok=True)
    if games is not None:
        conn = sqlite3.connect(path / "data" / "evo.db")
        conn.execute("CREATE TABLE IF NOT EXISTS matches (id INTEGER PRIMARY KEY, ended_at TEXT)")
        conn.execute("DELETE FROM matches")
        conn.executemany("INSERT INTO matches (ended_at) VALUES (?)", [(last,)] * games)
        conn.commit()
        conn.close()
    return path


class Setup:
    """一台假的电脑：现在的 Evo 在 ROOT/<name>/new/Evo，数据在旁边（空的）；C 盘指路文件放在 ROOT/<name>/local。"""

    def __init__(self, name):
        self.root = ROOT / name
        self.exe = self.root / "new" / "Evo" / "Evo.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"")
        self.current = data_folder(self.root / "new" / paths.DATA_NAME, 0)
        self.local = self.root / "local"
        self.local.mkdir()
        remove_keys()
        app_settings.set_value(old_data.OFFER_KEY, None)
        app_settings.set_value(old_data.DECLINED_KEY, None)

    def scan(self, **kw):
        logs = []
        found = old_data.scan(logs.append, data_dir=kw.pop("data_dir", self.current), source=kw.pop("source", "default"),
                              frozen=kw.pop("frozen", True), exe=self.exe, local_dir=self.local, run_key=RUN_KEY,
                              uninstall_key=UNINSTALL_KEY)
        return found, logs

    def old_evo(self, folder, games, last="2026-11-29 19:55:24"):
        """旧的压缩包版：folder/Evo/Evo.exe，战绩在 folder/Evo Tracker Data。返回 Evo.exe 的路径。"""
        exe = self.root / folder / "Evo" / "Evo.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        data_folder(self.root / folder / paths.DATA_NAME, games, last)
        return exe


def scan_checks():
    out = {}
    s = Setup("autostart")
    old_exe = s.old_evo("Evo-0.7.4-win64", 120)
    set_value(RUN_KEY, "Evo Tracker", f'"{old_exe}" --background')
    found, logs = s.scan()
    out["开机自启指向旧文件夹里的 Evo：找到它旁边的战绩（局数、最近一局），记下来、写日志"] = (
        found is not None and Path(found["path"]) == s.root / "Evo-0.7.4-win64" / paths.DATA_NAME
        and found["games"] == 120 and found["last"] == "2026-11-29 19:55" and found["how"] == "开机自启的 Evo"
        and app_settings.get(old_data.OFFER_KEY) == found and any("找到了 120 局" in m for m in logs))

    s.exe.unlink()
    old_exe.unlink()  # 程序删了、战绩还在
    found_gone, _ = s.scan()
    out["开机自启指向的 Evo.exe 已经删了、旁边的战绩还在：照样找到"] = found_gone is not None and found_gone["games"] == 120

    found_src, _ = s.scan(frozen=False)
    found_env, _ = s.scan(source="env")
    out["用源码运行、环境变量指定的数据文件夹：不找"] = found_src is None and found_env is None

    data_folder(s.current, 3)
    found_has, _ = s.scan()
    out["现在这份已经有战绩：不找，记下的也清掉"] = found_has is None and app_settings.get(old_data.OFFER_KEY) is None

    s = Setup("pointer")
    pointed = data_folder(s.root / "Games" / paths.DATA_NAME, 40)
    (s.local / paths.POINTER_NAME).write_text(f"{pointed}\n", encoding="utf-8")
    found, _ = s.scan()
    out["C 盘指路文件原来记的那份：找到"] = found is not None and Path(found["path"]) == pointed
    (s.local / paths.POINTER_NAME).write_text(f"{s.current}\n", encoding="utf-8")  # 第一次打开以后改成了现在这份
    again, _ = s.scan()
    out["指路文件已经改成现在这份（上次没回答）：上次找到的照样问"] = again is not None and Path(again["path"]) == pointed

    s = Setup("installed")
    inst = s.root / "AppData" / "Programs" / "Evo Tracker"
    inst.mkdir(parents=True)
    data_folder(inst.parent / paths.DATA_NAME, 7, "2026-11-01 10:00:00")
    set_value(UNINSTALL_KEY, "InstallLocation", f"{inst}\\")
    registered = data_folder(s.root / "D" / paths.DATA_NAME, 9, "2026-11-20 10:00:00")
    set_value(UNINSTALL_KEY, "EvoDataDir", str(registered))
    found, _ = s.scan()
    names = [how for _folder, how in old_data.candidates(exe=s.exe, local_dir=s.local, run_key=RUN_KEY,
                                                          uninstall_key=UNINSTALL_KEY)]
    out["安装版的程序文件夹、登记的数据文件夹都算；几份里选最近一局最晚的"] = (
        "安装版" in names and "安装版登记的数据文件夹" in names and found is not None
        and Path(found["path"]) == registered and found["games"] == 9)

    s = Setup("skip")
    data_folder(s.root / "Odd" / "MyData", 50)
    (s.local / paths.POINTER_NAME).write_text(f"{s.root / 'Odd' / 'MyData'}\n", encoding="utf-8")
    odd, _ = s.scan()
    out["文件夹不叫 Evo Tracker Data（设置页改不过去）：不问"] = odd is None
    empty = data_folder(s.root / "Empty" / paths.DATA_NAME, 0)
    (s.local / paths.POINTER_NAME).write_text(f"{empty}\n", encoding="utf-8")
    none_found, _ = s.scan()
    out["找到的那份一局都没有：不问"] = none_found is None
    (s.local / paths.POINTER_NAME).write_text(f"{s.current}\n", encoding="utf-8")
    set_value(RUN_KEY, "Evo Tracker", f'"{s.exe}" --background')
    same, _ = s.scan()
    out["开机自启、指路文件指的就是现在这个：不问"] = same is None
    return out


def answer_checks():
    out = {}
    s = Setup("answer")
    old_exe = s.old_evo("Evo-0.7.6-win64", 30)
    set_value(RUN_KEY, "Evo Tracker", f'"{old_exe}" --background')
    found, _ = s.scan()
    logs = []
    with mock.patch.object(data_move, "supported", return_value=True), \
            mock.patch.object(data_move, "blocker", return_value=None), \
            mock.patch.object(paths, "DATA_DIR", s.current):
        shown = old_data.offer()
        with mock.patch.object(data_move, "start") as start:
            old_data.use(logs.append)
        out["接着用：照设置页'改用那份数据'走（不复制），记下的清掉"] = (
            shown is not None and shown["blocked"] is None and start.call_args == mock.call(found["path"], use_existing=True)
            and app_settings.get(old_data.OFFER_KEY) is None and old_data.offer() is None)

        s.scan()
        with mock.patch.object(data_move, "start", side_effect=data_move.MoveError("Apex 正在运行")):
            try:
                old_data.use(logs.append)
                failed = False
            except data_move.MoveError:
                failed = True
        out["改不了（比如 Apex 开着）：报原因，还记着、下次照样问"] = failed and old_data.offer() is not None

        old_data.decline(logs.append)
        declined_now = old_data.offer()
        again, _ = s.scan()
        out["不用了：这一份以后不再问（重新打开 Evo 也不问）"] = (
            declined_now is None and again is None and found["path"] in app_settings.get(old_data.DECLINED_KEY))

    s = Setup("unsupported")
    old_exe = s.old_evo("Old", 5)
    set_value(RUN_KEY, "Evo Tracker", f'"{old_exe}" --background')
    s.scan()
    with mock.patch.object(data_move, "supported", return_value=False):
        out["不能在 Evo 里改数据位置（单独运行面板）：不问"] = old_data.offer() is None
    with mock.patch.object(data_move, "supported", return_value=True), mock.patch.object(paths, "DATA_DIR", s.current):
        data_folder(s.current, 2)
        out["打开以后已经记了一局：不再问，记下的清掉"] = (old_data.offer() is None
                                              and app_settings.get(old_data.OFFER_KEY) is None)
    return out


def panel_checks():
    out = {}
    client, token = panel_app.app.test_client(), panel_app.app.config["TOKEN"]
    found = {"path": r"D:\EVO\Evo-0.7.4-win64\Evo Tracker Data", "games": 120, "last": "2026-11-29 19:55",
             "how": "开机自启的 Evo", "blocked": None}
    title = "找到了你以前的战绩"
    with mock.patch.object(old_data, "offer", return_value=found):
        app_settings.set_value("update_auto", None)
        page = client.get("/").get_data(as_text=True)
        out["顶部问'找到了你以前的战绩'：写着位置、局数、最近一局；别的提问（自动检查新版本）等它"] = (
            title in page and found["path"] in page and ">120<" in page and "2026-11-29 19:55" in page
            and "要不要自动检查新版本" not in page and 'name="use" value="1"' in page)
        with mock.patch.object(old_data, "offer", return_value={**found, "blocked": "Apex 正在运行：关掉游戏后再搬"}):
            blocked = client.get("/").get_data(as_text=True)
        out["Apex 开着：主按钮不能点，写着原因"] = (
            'disabled aria-describedby="old-data-blocked"' in blocked and "Apex 正在运行" in blocked)
        out["没带口令：拒绝"] = client.post("/old-data", data={"use": "0"}).status_code == 403
        with mock.patch.object(old_data, "decline") as decline:
            got = client.post("/old-data", data={"token": token, "use": "0", "next": "/"})
        out["点'不用了'：记下来，回到原来的页面"] = decline.called and got.status_code == 302
        with mock.patch.object(old_data, "use", side_effect=data_move.MoveError("Apex 正在运行")):
            got = client.post("/old-data", data={"token": token, "use": "1", "next": "/"}, follow_redirects=True)
        out["点'接着用'但改不了：顶部写原因"] = "没改成：Apex 正在运行" in got.get_data(as_text=True)
    with mock.patch.object(old_data, "offer", return_value=None):
        page = client.get("/").get_data(as_text=True)
        out["没找到：不问，别的提问照常"] = title not in page and "要不要自动检查新版本" in page
    return out


def main():
    print("找以前的战绩（新的 Evo 用的是空数据文件夹时，找以前的战绩、窗口顶部问一次）")
    try:
        # 假电脑放在临时文件夹里：Evo 会把临时文件夹里的程序当成"在压缩包里直接打开的"、不看它旁边的数据，测试时不管这一条
        with mock.patch.object(paths, "_in_temp", return_value=False):
            checks = {**scan_checks(), **answer_checks(), **panel_checks()}
    finally:
        remove_keys()
        app_settings.set_value(old_data.OFFER_KEY, None)
        app_settings.set_value(old_data.DECLINED_KEY, None)
        shutil.rmtree(ROOT, ignore_errors=True)
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
