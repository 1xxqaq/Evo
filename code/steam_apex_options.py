"""读取玩家选中的本机 Steam 账号的 Apex 启动项（只读：2026-12-05 用户定的，Evo 不写 Steam 的文件，玩家复制以后自己粘贴）。"""

import hashlib
import hmac

import steam_nicknames
from apex_config_files import ConfigError, ConfigFile, quoted_text, vdf_nodes


APP_PATH = ("userlocalconfigstore", "software", "valve", "steam", "apps", "1172470")


def accounts(secret):
    """本机 Steam 账号：{加了密的账号编号: (账号编号, 昵称)}。页面只拿到加了密的那个，账号编号不出 Evo。"""
    folder, found = steam_nicknames.login_list()
    return folder, {hmac.new(secret.encode(), number.encode(), hashlib.sha256).hexdigest(): (number, name)
                    for number, name in found.items()}


class LaunchOptions:
    def __init__(self, selected, secret):
        folder, found = accounts(secret)
        if selected not in found:
            raise ConfigError("请重新读取并选择 Steam 账号")
        number, self.name = found[selected]
        try:
            file = ConfigFile.read(folder / "userdata" / number / "config" / "localconfig.vdf")
        except FileNotFoundError as error:
            raise ConfigError("这个账号还没有 Steam 本机配置，请先用该账号登录 Steam") from error
        nodes, fields = vdf_nodes(file.text, APP_PATH)
        if APP_PATH[:4] not in nodes:
            raise ConfigError("无法识别该账号的 Steam 本机配置")
        options = fields.get("launchoptions", [])
        if len(options) > 1:
            raise ConfigError("Steam 配置里有重复的 Apex 启动项")
        self.current = quoted_text(options[0]) if options else ""
        if len(self.current) > 2000 or any(ord(char) < 32 for char in self.current):
            raise ConfigError("已有启动项无法由 Evo 读取，请先在 Steam 中整理")
