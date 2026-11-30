"""内置 OBS 录像（code/obs_engine.py，录制策略"Evo"的新录法，2026-11-30）。

不用真的 OBS 的：
- 开关（EVO_REC_ENGINE）、找精简版 OBS 的文件夹；从 OBS 日志里读能用的编码器；按顺序挑编码器（AV1 编不了改 H.264、一个都没有）
- 编码器的设置照 Evo 自己给 ffmpeg 的（码率、最高 1.5 倍、每 2 秒一个关键帧、B 帧按厂家）
- 设置页的画质、声音翻译成 OBS 的：1080p / 原画面、窗口采集为主显示器采集藏着、只录 Apex / 电脑上所有的声音 / 麦克风（音轨怎么分）
- 写出来的 OBS 设置文件（画布、帧数、编码器、音轨名、录到哪；不放托盘图标）；窗口名里的 # 和 : 转义
- 启动 OBS 的环境变量：代理是不通的（内置 OBS 不联网）、带着控制插件的管道名；Evo 自己的代理设置不带进去
- 控制插件的管道：连不上、连上了一直不回，都在限时内报错，不卡死
- 记录程序：开关开着时录制策略"Evo"用内置 OBS 录、一开始在后台先探编码器；关着照旧 ffmpeg；录制策略 OBS 不受影响
用真的精简版 OBS（dist/obs，tools/obs_lite.py 做的；没有、或者这台电脑没有显卡编码器就跳过）：
- 录整个主显示器 2 秒：MP4 在保存位置的月份文件夹里，H.264 1920×1080 60 帧；.json 写着内置 OBS、编码器、码率、事件时刻；
  全程没有 OBS 的窗口；内置 OBS 不连外网（只试过那个不通的代理）；录完 OBS 关掉，临时文件夹清空，没有崩溃报告
- 录到一半 OBS 没了（崩了、被结束）：问状态时发现，日志说一次，录到的那段照常收（最后两三秒还没写进文件，丢了），不卡住

运行：python tests/test_obs_engine.py
"""

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import match_recording
import obs_engine
import recorder

SAMPLE_LOG = """20:10:47.879: ---------------------------------
20:10:47.879: Available Encoders:
20:10:47.879:   Video Encoders:
20:10:47.879: \t- ffmpeg_svt_av1 (SVT-AV1)
20:10:47.879: \t- h264_texture_amf (AMD HW H.264 (AVC))
20:10:47.879: \t- obs_nvenc_h264_tex (NVIDIA NVENC H.264)
20:10:47.879: \t- obs_x264 (x264)
20:10:47.879:   Audio Encoders:
20:10:47.879: \t- ffmpeg_aac (FFmpeg AAC)
20:10:47.879: ==== Startup complete ===============================================
"""


def unit_checks(tmp):
    out = {}
    rules = recorder.load_rules()
    fake = tmp / "fakeobs"
    (fake / "bin" / "64bit").mkdir(parents=True)
    (fake / "bin" / "64bit" / "obs64.exe").write_bytes(b"")
    out["开关：EVO_REC_ENGINE=obs（大小写、空格不管）才开；找精简版 OBS 先看 EVO_OBS_DIR"] = (
        obs_engine.enabled({"EVO_REC_ENGINE": " OBS "}) and not obs_engine.enabled({}) and not obs_engine.enabled({"EVO_REC_ENGINE": "ffmpeg"})
        and obs_engine.find_dir({"EVO_OBS_DIR": str(fake)}) == fake)
    found = obs_engine.parse_encoders(SAMPLE_LOG)
    out[f"从 OBS 日志里读能用的视频编码器，音频编码器不算（{found}）"] = found == [
        "ffmpeg_svt_av1", "h264_texture_amf", "obs_nvenc_h264_tex", "obs_x264"]
    out["挑编码器：N 卡优先；只有 A 卡用 A 卡；AV1 编不了改 H.264；只有软件编码的（x264）算没有"] = (
        obs_engine.pick_encoder(rules, "h264", found) == ("h264", "obs_nvenc_h264_tex")
        and obs_engine.pick_encoder(rules, "h264", ["h264_texture_amf", "obs_x264"]) == ("h264", "h264_texture_amf")
        and obs_engine.pick_encoder(rules, "av1", found) == ("h264", "obs_nvenc_h264_tex")
        and obs_engine.pick_encoder(rules, "av1", ["obs_nvenc_av1_tex", "obs_nvenc_h264_tex"]) == ("av1", "obs_nvenc_av1_tex")
        and obs_engine.pick_encoder(rules, "h264", ["obs_x264", "ffmpeg_svt_av1"])[1] is None)
    nv = obs_engine.encoder_settings(rules, "obs_nvenc_h264_tex", 5600)
    amd = obs_engine.encoder_settings(rules, "h264_texture_amf", 5600)
    intel = obs_engine.encoder_settings(rules, "obs_qsv11_v2", 5600)
    out[f"编码器的设置照 Evo 给 ffmpeg 的：N 卡 VBR p4、最高 1.5 倍、每 2 秒一个关键帧、B 帧 3；A 卡 B 帧 2；Intel 不开（{nv}）"] = (
        nv["rate_control"] == "VBR" and nv["preset2"] == "p4" and nv["bitrate"] == 5600 and nv["max_bitrate"] == 8400
        and nv["keyint_sec"] == 2 and nv["bf"] == 3 and amd["bf"] == 2 and amd["preset"] == "balanced" and intel["bf"] == 0)
    out["窗口名里的 # 和 : 照 OBS 的规矩换成 #22、#3A"] = (
        obs_engine.window_spec("Apex: #1", "Respawn001", "r5apex_dx12.exe") == "Apex#3A #221:Respawn001:r5apex_dx12.exe")

    window = {"mode": "window", "spec": "Apex Legends:Respawn001:r5apex_dx12.exe", "size": (2560, 1440), "monitor_id": "MON"}
    opts = recorder.Options(size="1080p", fps=60, quality="standard", audio=True, audio_source="game", mic=True, mic_volume=50)
    plan = obs_engine.make_plan(rules, opts, "obs_nvenc_h264_tex", window, tmp / "rec")
    kinds = [(s["kind"], s.get("visible", True), s.get("mixers")) for s in plan["sources"]]
    out[f"1080p、只录 Apex + 麦克风：画布 1920×1080；窗口采集为主、显示器采集藏着；第 1 条混好的，原声各一条（{kinds}）"] = (
        plan["canvas"] == (1920, 1080) and plan["output"] == (1920, 1080) and plan["audio_tracks"] == ["mix", "game", "mic"]
        and plan["tracks"] == 7 and kinds == [("window_capture", True, None), ("monitor_capture", False, None),
                                              ("wasapi_process_output_capture", True, 3), ("wasapi_input_capture", True, 5)]
        and plan["sources"][3]["volume"] == 0.5 and plan["track_names"] == {1: "混音", 2: "游戏", 3: "麦克风"}
        and plan["bitrate"] == recorder.bitrate(rules, 1920, 1080, 60, "h264", "standard"))
    native = obs_engine.make_plan(rules, recorder.Options(size="native", audio=True, audio_source="system"), "obs_nvenc_h264_tex",
                                  {**window, "size": (2561, 1441)}, tmp / "rec")
    out["原画面：画布是窗口的大小（凑成双数）；电脑上所有的声音用桌面音频，一条音轨"] = (
        native["canvas"] == (2560, 1440) and native["audio_tracks"] == ["system"] and native["tracks"] == 1
        and [s["kind"] for s in native["sources"]][-1] == "wasapi_output_capture" and native["sources"][-1]["mixers"] == 1)
    silent = obs_engine.make_plan(rules, recorder.Options(audio=False), "obs_nvenc_h264_tex",
                                  {"mode": "monitor", "spec": None, "size": (1920, 1200), "monitor_id": "MON"}, tmp / "rec")
    out["不录声音、录整个屏幕：只有显示器采集（亮着），没有声音源"] = (
        [s["kind"] for s in silent["sources"]] == ["monitor_capture"] and silent["sources"][0].get("visible", True)
        and silent["audio_tracks"] == [] and silent["tracks"] == 1)

    obs_engine.write_config(fake, plan)
    conf = obs_engine.config_dir(fake)
    ini = (conf / "basic" / "profiles" / "Evo" / "basic.ini").read_text(encoding="utf-8")
    enc = json.loads((conf / "basic" / "profiles" / "Evo" / "recordEncoder.json").read_text(encoding="utf-8"))
    scene = json.loads((conf / "basic" / "scenes" / "Evo.json").read_text(encoding="utf-8"))
    items = scene["sources"][-1]["settings"]["items"]
    user = (conf / "user.ini").read_text(encoding="utf-8")
    rec_dir = str(tmp / "rec").replace("\\", "\\\\")
    out["写出来的 OBS 设置：画布和输出、60 帧、编码器、录到哪（混合 MP4）、三条音轨的名字；画面等比放进画布；不放托盘图标、不弹向导"] = (
        "BaseCX=1920" in ini and "OutputCY=1080" in ini and "FPSInt=60" in ini and "RecEncoder=obs_nvenc_h264_tex" in ini
        and f"RecFilePath={rec_dir}" in ini and "RecFormat2=hybrid_mp4" in ini and "RecTracks=7" in ini
        and "Track3Name=麦克风" in ini and enc["bf"] == 3 and items[0]["bounds_type"] == 2 and items[0]["bounds"] == {"x": 1920.0, "y": 1080.0}
        and items[1]["visible"] is False and "SysTrayEnabled=false" in user and "FirstRun=true" in user
        and not (conf / "plugin_config" / "obs-websocket").exists())

    env = obs_engine.launch_env("evo-obs-test", {"PATH": "x", "HTTPS_PROXY": "http://corp:8080", "EVO_OBS_PIPE": "old"})
    out[f"启动 OBS 的环境变量：代理换成不通的（内置 OBS 不联网），玩家自己的代理不带进去，带着这次的管道名"] = (
        env["https_proxy"] == env["http_proxy"] == env["all_proxy"] == obs_engine.NO_NETWORK_PROXY
        and "HTTPS_PROXY" not in env and env["EVO_OBS_PIPE"] == "evo-obs-test" and env["PATH"] == "x"
        and "EVO_OBS_PIPE" not in obs_engine.launch_env(None, {"EVO_OBS_PIPE": "old"}))
    return out


def silent_pipe(name, stop):
    """一个只接受连接、从不回答的命名管道（模拟 OBS 卡住）。"""
    k32 = ctypes.windll.kernel32
    k32.CreateNamedPipeW.restype = wt.HANDLE
    handle = k32.CreateNamedPipeW(rf"\\.\pipe\{name}", 3, 0, 1, 4096, 4096, 0, None)

    def run():
        k32.ConnectNamedPipe(handle, None)
        stop.wait(10)
        k32.CloseHandle(handle)
    threading.Thread(target=run, daemon=True).start()


def pipe_checks():
    out = {}
    t0 = time.monotonic()
    try:
        obs_engine.pipe_request("evo-obs-nobody-here", "status", timeout=0.5)
        nobody = "回答了"
    except obs_engine.PipeError as e:
        nobody = str(e)
    took1 = time.monotonic() - t0
    stop = threading.Event()
    silent_pipe("evo-obs-test-silent", stop)
    time.sleep(0.2)
    t0 = time.monotonic()
    try:
        obs_engine.pipe_request("evo-obs-test-silent", "status", timeout=1)
        hung = "回答了"
    except obs_engine.PipeError as e:
        hung = str(e)
    took2 = time.monotonic() - t0
    stop.set()
    out[f"控制插件的管道：没人开着（{nobody}，{took1:.1f} 秒）、连上了一直不回（{hung}，{took2:.1f} 秒）都在限时内报错，不卡死"] = (
        "连不上" in nobody and took1 < 1.5 and "没有回答" in hung and took2 < 2.5)
    return out


class FakeEngineRec:
    made = []

    def __init__(self, ffmpeg, options, out_dir, log=print, rules=None):
        self.out_dir, self.events, self.hud_changes = out_dir, [], []
        FakeEngineRec.made.append(self)

    def start(self, pid):
        pass


def match_checks(tmp):
    out = {}
    warmed = []
    engine = SimpleNamespace(enabled=lambda: True, warm_up=lambda log=print: warmed.append(True))
    made = []

    class Plain(FakeEngineRec):
        def __init__(self, *a, **k):
            made.append("ffmpeg")
            super().__init__(*a, **k)

    FakeEngineRec.made = []
    settings = {"recording_enabled": True}
    mr = match_recording.MatchRecorder(lambda s: None, settings=lambda: settings, data_dir=tmp, factory=Plain,
                                       engine_factory=FakeEngineRec, engine=engine, find_pid=lambda: 1)
    time.sleep(0.2)
    mr._start(SimpleNamespace(started=1, state="alive", saw_start=True))
    used_engine = len(FakeEngineRec.made) == 1 and not made
    off = SimpleNamespace(enabled=lambda: False, warm_up=lambda log=print: warmed.append("不该探"))
    mr2 = match_recording.MatchRecorder(lambda s: None, settings=lambda: settings, data_dir=tmp, factory=Plain,
                                        engine_factory=FakeEngineRec, engine=off, find_pid=lambda: 1)
    mr2._start(SimpleNamespace(started=1, state="alive", saw_start=True))
    obs_settings = {"recording_enabled": True, "recording_strategy": "obs"}
    fake_obs = SimpleNamespace(running=lambda: True, find_exe=lambda *a: None, launch=lambda exe: False)
    picked = []

    class ObsRec(FakeEngineRec):
        def __init__(self, *a, settings=None, **k):
            picked.append("obs")
            super().__init__(*a, **k)

    mr3 = match_recording.MatchRecorder(lambda s: None, settings=lambda: obs_settings, data_dir=tmp, factory=Plain,
                                        obs_factory=ObsRec, obs=fake_obs, engine_factory=FakeEngineRec, engine=engine,
                                        find_pid=lambda: 1)
    mr3._ensure_obs = lambda settings=None: "running"
    mr3._start(SimpleNamespace(started=1, state="alive", saw_start=True))
    out[f"记录程序：开关开着时录制策略'Evo'用内置 OBS 录，一开始在后台先探编码器（{warmed}）；关着照旧 ffmpeg；录制策略 OBS 照旧用玩家的 OBS"] = (
        used_engine and warmed == [True] and made == ["ffmpeg"] and picked == ["obs"] and len(FakeEngineRec.made) == 3)
    return out


def outside_connections(pid):
    """这个进程连过的不是本机的地址（netstat）。"""
    text = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace").stdout
    addrs = [line.split()[2] for line in text.splitlines() if line.strip().endswith(f" {pid}") and len(line.split()) >= 5]
    return [a for a in addrs if not a.startswith(("127.0.0.1", "[::1]", "0.0.0.0", "[::]", "*"))]


def real_checks(tmp):
    out = {}
    obs_dir = obs_engine.find_dir()
    ffmpeg = recorder.find_ffmpeg()
    if obs_dir is None or ffmpeg is None:
        print("  （没有精简版 OBS（先运行 python tools/obs_lite.py）或 ffmpeg：跳过真录的那些）")
        return out
    rules = recorder.load_rules()
    available = obs_engine.available_encoders(obs_dir, log=print)
    if obs_engine.pick_encoder(rules, "h264", available)[1] is None:
        print(f"  （这台电脑的 OBS 没有显卡编码器（{available}）：跳过真录的那些）")
        return out
    crashes = obs_engine.config_dir(obs_dir) / "crashes"
    before = set(crashes.glob("*")) if crashes.exists() else set()
    out_dir = tmp / "录像"
    logs = []
    rec = obs_engine.EmbeddedRecording(ffmpeg, recorder.Options(source="desktop", size="1080p", fps=60, audio=True,
                                                                audio_source="system", mic=True),
                                       out_dir, log=logs.append, rules=rules, obs_dir=obs_dir)
    rec.start(None)
    proc = rec.proc
    windows = obs_engine.windows_of(proc.pid, visible_only=True)
    time.sleep(0.5)
    rec.mark("knocked")
    away = outside_connections(proc.pid)
    time.sleep(1.5)
    rec.poll()
    mp4 = rec.finish({"mode": "测试"})
    meta = json.loads(mp4.with_suffix(".json").read_text(encoding="utf-8")) if mp4 else {}
    info = recorder.run_ffmpeg(ffmpeg, ["-i", str(mp4)])[1] if mp4 else ""
    video = re.search(r"Video: (\w+).*?, (\d+x\d+).*?, ([\d.]+) fps", info)
    t = (meta.get("events") or [{}])[0].get("t")
    out[f"真录整个主显示器 2 秒：MP4 在月份文件夹里（{mp4 and mp4.relative_to(out_dir)}），{video and video.groups()}，"
        f"时长 {meta.get('duration')} 秒；日志写明内置 OBS（{logs[:1]}）"] = (
        mp4 is not None and mp4.parent.parent == out_dir and video is not None and video.group(1) == "h264"
        and video.group(2) == "1920x1080" and float(video.group(3)) == 60 and 1.5 < (meta.get("duration") or 0) < 3.5
        and any("内置 OBS" in line and "开始" in line for line in logs))
    out[f".json：写着内置 OBS、编码器、码率、整个屏幕、三条音轨；倒地在 {t} 秒（应约 0.5）"] = (
        meta.get("options", {}).get("engine") == "obs" and meta.get("obs", {}).get("embedded") is True
        and meta.get("encoder") in rules["obs_encoders"]["h264"] and meta.get("bitrate") and t is not None and 0.3 < t < 1.2
        and meta.get("options", {}).get("source") == "desktop" and meta.get("audio") == {"tracks": ["mix", "system", "mic"]})
    audio = re.findall(r"Stream #0:\d+.*?: Audio: .*", info)
    titles = [t.strip() for t in re.findall(r"handler_name\s*: (.+)", info)[1:]]  # 第一个是画面（OBS Video Handler）
    out[f"MP4 里三条音轨写着名字（{titles}），只有第 1 条是默认（{['default' in a for a in audio]}；OBS 录的原来每条都叫"
        f" OBS Audio Handler、都是默认）"] = (
        titles == ["混音", "电脑上所有的声音", "麦克风"] and ["(default)" in a for a in audio] == [True, False, False])
    out[f"全程看不到 OBS（窗口 {windows}）；内置 OBS 不连外网（{away or '没有'}）；录完 OBS 关了、临时文件夹清空、没有崩溃报告"] = (
        windows == [] and away == [] and proc.poll() is not None
        and not list((out_dir / obs_engine.TEMP_DIR_NAME).glob("*"))
        and (set(crashes.glob("*")) if crashes.exists() else set()) == before)

    logs = []
    rec = obs_engine.EmbeddedRecording(ffmpeg, recorder.Options(source="desktop", size="720p", fps=30, audio=False),
                                       out_dir, log=logs.append, rules=rules, obs_dir=obs_dir)
    rec.start(None)
    time.sleep(7)  # OBS 每隔几秒才往文件里写一次（混合 MP4 的一段）：录 2.5 秒就没了的话文件还是空的
    rec.proc.kill()  # OBS 没了（崩了、被结束）
    rec.proc.wait(5)
    rec._next_status = 0
    t0 = time.monotonic()
    rec.poll()
    mp4 = rec.finish({})
    took = time.monotonic() - t0
    out[f"录到一半 OBS 没了：问状态时发现、日志说一次（{[l for l in logs if '不录了' in l]}），不卡住（{took:.1f} 秒），"
        f"录到的那段照常收（{mp4 and mp4.name}）"] = (
        rec.lost and sum("不录了" in line for line in logs) == 1 and took < 15 and mp4 is not None)
    return out


def main():
    print("内置 OBS 录像（录制策略 Evo 的新录法）")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder).resolve()
        checks = unit_checks(tmp)
        checks.update(pipe_checks())
        checks.update(match_checks(tmp))
        checks.update(real_checks(tmp))
        shutil.rmtree(tmp, ignore_errors=True)
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
