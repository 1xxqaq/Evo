"""工具页手动读取和应用 Apex 游戏设置，只修改支持的字段。"""

import math
import re
from decimal import Decimal

import game_aspect
import game_detect
from apex_config_files import ConfigError, ConfigFile, quote, quoted_text, replace_spans, vdf_nodes


VIDEO, SETTINGS, PROFILE = "video", "settings", "profile"
ENUMS = {
    "vsync": (VIDEO, "setting.mat_vsync_mode", ("禁用", "双缓冲", "三重缓冲", "自适应", "自适应（半速）")),
    "antialiasing": (VIDEO, "setting.mat_antialias_mode", {"0": "无", "12": "TSAA"}),
    "shadows": (VIDEO, "setting.csm_cascade_res", {"512": "低", "1024": "高"}),
    "volumetric": (VIDEO, "setting.volumetric_lighting", ("禁用", "启用")),
    "sprintShake": (PROFILE, "sprint_view_shake_style", ("正常", "最小")),
    "colorblind": (PROFILE, "colorblind_mode", ("关闭", "红色盲", "绿色盲", "蓝色盲")),
    "controllerSens": (PROFILE, "gamepad_aim_speed", tuple(range(1, 9))),
    "controllerAds": (PROFILE, "gamepad_aim_speed_ads_0", {"-1": "与视角相同", **{str(i): str(i + 1) for i in range(8)}}),
    "response": (PROFILE, "gamepad_look_curve", ("经典", "稳定", "精准", "快速", "线性")),
    "deadzone": (PROFILE, "gamepad_deadzone_index_look", ("无", "小", "大")),
    "effects": (VIDEO, "setting.particle_cpu_level", ("低", "中", "高")),
}
NUMBERS = {
    "mouseSens": (SETTINGS, "mouse_sensitivity", 0.1, 20, 1),
    "adsSens": (SETTINGS, "mouse_zoomed_sensitivity_scalar_0", 0.1, 10, 1),
    "masterVolume": (VIDEO, "setting.sound_volume", 0, 100, 100),
    "musicVolume": (PROFILE, "sound_volume_music_game", 0, 100, 100),
    "lobbyMusicVolume": (PROFILE, "sound_volume_music_lobby", 0, 100, 100),
    "sfxVolume": (PROFILE, "sound_volume_sfx", 0, 100, 100),
    "dialogueVolume": (PROFILE, "sound_volume_dialogue", 0, 100, 100),
    "voiceVolume": (SETTINGS, "sound_volume_voice", 0, 200, 100),
}
DISPLAY = {"全屏": ("1", "1"), "无边框窗口": ("0", "1"), "窗口": ("0", "0")}
AIM = {"+zoom": "按住", "+toggle_zoom": "切换"}
SCOPE = {"adsSens": (SETTINGS, "mouse_use_per_scope_sensitivity_scalars"),
         "controllerAds": (PROFILE, "gamepad_use_per_scope_ads_settings")}
# 下面三组数值都是 2026-12-04 在游戏菜单里逐档调整、点"应用"后读 videoconfig.txt 实测的（表见 docs/面板.md「游戏设置的实测数值」）。
# 纹理串流预算：每一档写的 stream_memory 和 mat_picmip。dynamic_streaming_budget 每一档都是 1，不跟着这项变，不碰它
TEXTURE_KEYS = ("setting.stream_memory", "setting.mat_picmip")
TEXTURE = {"无": ("0", "2"), "很低": ("160000", "1"), "低": ("300000", "0"), "中": ("600000", "0"),
           "高": ("1000000", "0"), "很高": ("2000000", "0"), "超高": ("3000000", "0")}
# 特效细节：particle_cpu_level 是 0 / 1 / 2（低 / 中 / 高），游戏同时写的 (cl_particle_fallback_base, cl_particle_fallback_multiplier)
PARTICLE_FALLBACK = {"0": ("3", "2"), "1": ("0", "1.75"), "2": ("0", "1")}
ADAPTIVE_MAX = 100  # 自适应分辨率帧率目标：滑条最大 100，0 是关
SUPPORTED = sorted(ENUMS.keys() | NUMBERS.keys() | {"resolution", "displayMode", "mouseAim", "texture",
                                                   "adaptiveFps", "reticle", "laser"})
CFG_LINE = re.compile(r'^[ \t]*([A-Za-z_][\w.]*)[ \t]+("(?:\\[^\r\n]|[^"\\\r\n])*")[ \t]*(?://[^\r\n]*)?\r?$', re.M)
AIM_LINE = re.compile(r'^[ \t]*bind_US_standard[ \t]+"MOUSE2"[ \t]+("[^"\r\n]*")[ \t]+0[ \t]*(?://[^\r\n]*)?\r?$', re.M | re.I)


def require_closed(steam=False):
    names = game_detect.process_names()
    if not names:
        raise ConfigError("无法确认程序是否已退出，请重试")
    if names & game_detect.GAME_PROCESSES:
        raise ConfigError("请先退出 Apex，再应用设置")
    if steam and names & {"steam.exe", "steamwebhelper.exe"}:
        raise ConfigError("请从 Steam 菜单退出客户端，再应用启动项")


def _enum(choices):
    return choices if isinstance(choices, dict) else {str(i): value for i, value in enumerate(choices)}


def _num(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _rgb(value):
    channels = value.split()
    if len(channels) == 3 and all(re.fullmatch(r"[0-9]{1,3}", n) and int(n) <= 255 for n in channels):
        return "#" + "".join(f"{int(n):02x}" for n in channels)
    return None


def adaptive_frame_times(target):
    """自适应分辨率帧率目标（1–100）→ 游戏写的 (dvs_gpuframetime_min, dvs_gpuframetime_max)，单位微秒。

    照实测的值写（docs/面板.md「游戏设置的实测数值」）：一帧的整微秒数，上限比它少 2%，下限再少 3%，
    每一步都舍去小数。目标 30 → 一帧 33333 → (31668, 32667)；60 → (15834, 16333)；100 → (9500, 9800)。"""
    frame = 1000000 // target
    upper = frame - frame * 2 // 100
    return upper - frame * 3 // 100, upper


def adaptive_target(low, high):
    """反过来：文件里的两个值正好是某个目标写出来的才认，对不上（手改过、以后的版本换了算法）留空。"""
    if not (re.fullmatch(r"[0-9]{1,7}", low) and re.fullmatch(r"[0-9]{1,7}", high)):
        return None
    pair = (int(low), int(high))
    return next((target for target in range(1, ADAPTIVE_MAX + 1) if adaptive_frame_times(target) == pair), None)


class GameConfig:
    def __init__(self):
        video = game_aspect.VIDEO_CONFIG
        folder = video.parent
        paths = {VIDEO: video, SETTINGS: folder / "settings.cfg", PROFILE: folder.parent / "profile" / "profile.cfg"}
        self.files, self.tokens, self.values = {}, {}, {}
        for kind, path in paths.items():
            try:
                file = ConfigFile.read(path, limit=1024 * 1024)
            except FileNotFoundError:
                continue
            self.files[kind] = file
            if kind == VIDEO:
                _, tokens = vdf_nodes(file.text, ("videoconfig",))
            else:
                tokens = {}
                for line in CFG_LINE.finditer(file.text):
                    tokens.setdefault(line[1].casefold(), []).append(line)
            self.tokens[kind] = tokens
            self.values[kind] = {key: quoted_text(matches[0]) if kind == VIDEO else matches[0][2][1:-1]
                                 for key, matches in tokens.items() if len(matches) == 1}
        if not self.files:
            raise ConfigError("没找到 Apex 设置文件。请先启动游戏并退出一次")

    def get(self, kind, key):
        return self.values.get(kind, {}).get(key.casefold(), "")

    def _per_scope(self, key):
        return key in SCOPE and self.get(*SCOPE[key]) == "1"

    def _aim(self):
        matches = list(AIM_LINE.finditer(self.files[SETTINGS].text)) if SETTINGS in self.files else []
        return matches[0] if len(matches) == 1 and matches[0][1][1:-1] in AIM else None

    def current(self):
        values, colors = {}, {}
        for key, (kind, option, choices) in ENUMS.items():
            value = _enum(choices).get(self.get(kind, option))
            if value is not None and not self._per_scope(key):
                values[key] = value
        for key, (kind, option, low, high, scale) in NUMBERS.items():
            value = _num(self.get(kind, option))
            if value is not None and low <= value * scale <= high and not self._per_scope(key):
                values[key] = value if scale == 1 else round(value * scale)
        dims = [self.get(VIDEO, key) for key in ("setting.defaultres", "setting.defaultresheight")]
        if all(re.fullmatch(r"[0-9]{1,5}", dim) and int(dim) for dim in dims):
            values["resolution"] = " × ".join(dims)
        mode = tuple(self.get(VIDEO, key) for key in ("setting.fullscreen", "setting.nowindowborder"))
        for label, pair in DISPLAY.items():
            if pair == mode:
                values["displayMode"] = label
        texture = tuple(self.get(VIDEO, key) for key in TEXTURE_KEYS)
        for label, pair in TEXTURE.items():
            if pair == texture:
                values["texture"] = label
        dvs = self.get(VIDEO, "setting.dvs_enable")
        if dvs == "0":
            values["adaptiveFps"] = 0
        elif dvs == "1" and (target := adaptive_target(self.get(VIDEO, "setting.dvs_gpuframetime_min"),
                                                       self.get(VIDEO, "setting.dvs_gpuframetime_max"))):
            values["adaptiveFps"] = target
        if aim := self._aim():
            values["mouseAim"] = AIM[aim[1][1:-1]]
        if reticle := _rgb(self.get(PROFILE, "reticle_color")):
            colors["reticle"] = reticle
        laser = self.get(PROFILE, "laserSightColor")
        if self.get(PROFILE, "laserSightColorCustomized") == "1" and re.fullmatch(r"[0-9]{1,8}", laser):
            color = int(laser)
            if color <= 0xffffff:
                colors["laser"] = "#" + color.to_bytes(3, "little").hex()
        return {"values": values, "colors": colors}

    def prepare(self, requested):
        edits = {}
        preview = []
        current = self.current()
        target_dvs = requested.get("adaptiveFps", self.get(VIDEO, "setting.dvs_enable") == "1")

        def set_field(kind, key, value):
            if kind == VIDEO and not (self.get(VIDEO, "setting.configversion").isdigit()
                                      and int(self.get(VIDEO, "setting.configversion")) >= 10):
                raise ConfigError("画面设置格式不受支持，请在 Apex 内保存一次画面设置")
            matches = self.tokens.get(kind, {}).get(key.casefold(), [])
            if len(matches) != 1:
                raise ConfigError(f"本机配置缺少 {key} 或有重复项，请在 Apex 中保存一次对应设置")
            token = matches[0]
            span = token.span() if kind == VIDEO else token.span(2)
            edits.setdefault(kind, []).append((*span, quote(value)))

        for field, value in requested.items():
            if field not in SUPPORTED or type(value) not in (str, int, float):
                raise ConfigError("设置值无效")
            old = current["values"].get(field, current["colors"].get(field))
            if type(value) in (int, float) and _num(value) is None:
                raise ConfigError("设置值无效")
            if value == old:
                continue
            if self._per_scope(field):
                raise ConfigError("游戏启用了逐倍镜灵敏度，请在游戏内修改对应倍镜")
            if field in ENUMS:
                kind, key, choices = ENUMS[field]
                raw = next((raw for raw, label in _enum(choices).items() if value == label), None)
                if raw is None:
                    raise ConfigError("所选设置值不受支持")
                if field in {"antialiasing", "vsync"} and target_dvs and (
                        (field == "antialiasing" and raw == "0") or (field == "vsync" and raw == "1")):
                    raise ConfigError("请先在 Apex 中关闭自适应分辨率，再关闭 TSAA 或改用双缓冲")
                set_field(kind, key, raw)
                if field == "vsync":
                    set_field(VIDEO, "setting.mat_backbuffer_count", "2" if raw == "2" else "1")
                if field == "effects":
                    base, multiplier = PARTICLE_FALLBACK[raw]
                    set_field(VIDEO, "setting.cl_particle_fallback_base", base)
                    set_field(VIDEO, "setting.cl_particle_fallback_multiplier", multiplier)
            elif field in NUMBERS:
                kind, key, low, high, scale = NUMBERS[field]
                if type(value) not in (int, float) or not low <= value <= high or (scale != 1 and value != int(value)):
                    raise ConfigError("数值超出设置范围")
                set_field(kind, key, format(Decimal(str(value)) / scale, "f"))
            elif field == "adaptiveFps":
                if type(value) is not int or not 0 <= value <= ADAPTIVE_MAX:
                    raise ConfigError(f"自适应分辨率帧率目标应为 0 到 {ADAPTIVE_MAX}")
                if value:
                    aa = requested.get("antialiasing", current["values"].get("antialiasing"))
                    vsync = requested.get("vsync", current["values"].get("vsync"))
                    if aa != "TSAA" or vsync in (None, "双缓冲"):
                        raise ConfigError("开启自适应分辨率需要 TSAA，并使用双缓冲以外的垂直同步设置")
                    low, high = adaptive_frame_times(value)
                    set_field(VIDEO, "setting.dvs_gpuframetime_min", str(low))
                    set_field(VIDEO, "setting.dvs_gpuframetime_max", str(high))
                set_field(VIDEO, "setting.dvs_enable", "1" if value else "0")
            elif field == "texture":
                if value not in TEXTURE:
                    raise ConfigError("纹理串流预算无效")
                for key, raw in zip(TEXTURE_KEYS, TEXTURE[value]):
                    set_field(VIDEO, key, raw)
            elif field == "resolution":
                match = re.fullmatch(r"([0-9]{3,5})\s*[×xX]\s*([0-9]{3,5})", str(value).strip())
                if not match or not (640 <= int(match[1]) <= 7680 and 480 <= int(match[2]) <= 4320):
                    raise ConfigError("请输入支持的分辨率，例如 1920 × 1080")
                set_field(VIDEO, "setting.defaultres", str(int(match[1])))
                set_field(VIDEO, "setting.defaultresheight", str(int(match[2])))
                value = f"{int(match[1])} × {int(match[2])}"
            elif field == "displayMode":
                if value not in DISPLAY:
                    raise ConfigError("显示模式无效")
                fullscreen, border = DISPLAY[value]
                set_field(VIDEO, "setting.fullscreen", fullscreen)
                set_field(VIDEO, "setting.nowindowborder", border)
            elif field == "mouseAim":
                aim = self._aim()
                command = next((raw for raw, label in AIM.items() if value == label), None)
                if not aim or not command:
                    raise ConfigError("当前右键使用了自定义绑定，请在 Apex 中修改瞄准键")
                edits.setdefault(SETTINGS, []).append((*aim.span(1), quote(command)))
            else:
                if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
                    raise ConfigError("颜色必须是六位 RGB 值")
                rgb = bytes.fromhex(value[1:])
                if field == "reticle":
                    set_field(PROFILE, "reticle_color", " ".join(map(str, rgb)))
                else:
                    set_field(PROFILE, "laserSightColor", str(int.from_bytes(rgb, "little")))
                    set_field(PROFILE, "laserSightColorCustomized", "1")
            preview.append({"key": field, "before": old, "after": value})
        changes = [(file, file.encode(replace_spans(file.text, edits[kind])))
                   for kind, file in self.files.items() if kind in edits]
        return preview, changes
