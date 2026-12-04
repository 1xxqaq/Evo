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
TEXTURE_KEYS = ("setting.stream_memory", "setting.mat_picmip", "setting.dynamic_streaming_budget")
TEXTURE = {"无": ("0", "2", "0"), "很低": ("160000", "1", "1"),
           **{label: (str(memory), "0", "1") for label, memory in zip(
               ("低", "中", "高", "很高", "超高"), (300000, 600000, 1000000, 2000000, 3000000))}}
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
        frame_time = _num(self.get(VIDEO, "setting.dvs_gpuframetime_min"))
        if dvs == "0":
            values["adaptiveFps"] = 0
        elif dvs == "1" and frame_time and frame_time >= 9000:
            values["adaptiveFps"] = min(100, max(1, round(950000 / frame_time)))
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
                    base, multiplier = (("3", "2"), ("0", "1.75"), ("0", "1"))[int(raw)]
                    set_field(VIDEO, "setting.cl_particle_fallback_base", base)
                    set_field(VIDEO, "setting.cl_particle_fallback_multiplier", multiplier)
            elif field in NUMBERS:
                kind, key, low, high, scale = NUMBERS[field]
                if type(value) not in (int, float) or not low <= value <= high or (scale != 1 and value != int(value)):
                    raise ConfigError("数值超出设置范围")
                set_field(kind, key, format(Decimal(str(value)) / scale, "f"))
            elif field == "adaptiveFps":
                if type(value) is not int or not 0 <= value <= 100:
                    raise ConfigError("自适应分辨率帧率目标应为 0 到 100")
                if value:
                    aa = requested.get("antialiasing", current["values"].get("antialiasing"))
                    vsync = requested.get("vsync", current["values"].get("vsync"))
                    if aa != "TSAA" or vsync in (None, "双缓冲"):
                        raise ConfigError("开启自适应分辨率需要 TSAA，并使用双缓冲以外的垂直同步设置")
                    frame = 1000000 // value
                    set_field(VIDEO, "setting.dvs_gpuframetime_min", str(frame - frame * 3 // 100 - frame * 2 // 100))
                    set_field(VIDEO, "setting.dvs_gpuframetime_max", str(frame - frame * 2 // 100))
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
