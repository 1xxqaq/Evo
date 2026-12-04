"""玩家在工具页主动点击时，从 Steam 的本机登录列表提取公开昵称。"""

import re
from pathlib import Path

import winreg


MAX_BYTES = 1024 * 1024
TOKEN = re.compile(r'\s+|//[^\r\n]*|[{}]|"(?:\\[^\r\n]|[^"\\\r\n])*"')
LOCATIONS = (
    (winreg.HKEY_CURRENT_USER, "SteamPath", 0),
    (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_32KEY),
    (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_64KEY),
)


def _accounts(text):
    depth = 0
    key = None
    accounts = {}
    account = None
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            raise ValueError("无法识别 Steam 昵称文件")
        position = match.end()
        part = match[0]
        if part.isspace() or part.startswith("//"):
            continue
        if part == "{":
            if depth > 1 or key is None or (depth == 0 and key != "users"):
                raise ValueError("无法识别 Steam 昵称文件")
            if depth == 1:
                account = key
            depth += 1
            key = None
        elif part == "}":
            if depth == 0 or key is not None:
                raise ValueError("无法识别 Steam 昵称文件")
            depth -= 1
        elif key is None:
            key = part[1:-1].casefold()
        else:
            if depth != 2:
                raise ValueError("无法识别 Steam 昵称文件")
            if key == "personaname":
                name = re.sub(r'\\(["\\])', r'\1', part[1:-1]).strip()
                if name and account and re.fullmatch(r"[0-9]{17}", account):
                    number = int(account) - 76561197960265728
                    if 0 < number <= 0xffffffff:
                        accounts[str(number)] = name
            key = None
    if position != len(text) or depth != 0 or key is not None:
        raise ValueError("无法识别 Steam 昵称文件")
    return accounts


def login_list():
    """查找同一份 Steam 安装的目录和本机账号列表。"""
    for root, value, view in LOCATIONS:
        try:
            with winreg.OpenKey(root, r"Software\Valve\Steam", 0, winreg.KEY_READ | view) as key:
                folder, _ = winreg.QueryValueEx(key, value)
        except OSError:
            continue
        if not isinstance(folder, str) or not folder or not Path(folder).is_absolute():
            continue
        path = Path(folder) / "config" / "loginusers.vdf"
        try:
            with path.open("rb") as file:
                raw = file.read(MAX_BYTES + 1)
        except FileNotFoundError:
            continue
        if len(raw) > MAX_BYTES:
            raise ValueError("Steam 昵称文件太大")
        return Path(folder), _accounts(raw.decode("utf-8-sig"))
    return None, {}


def read():
    """只返回昵称，缺文件时返回 None。"""
    folder, accounts = login_list()
    return list(dict.fromkeys(accounts.values())) if folder else None
