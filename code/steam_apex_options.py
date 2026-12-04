"""读取并修改用户选中的本机 Steam 账号的 Apex 启动项。"""

import hashlib
import hmac
import re

import steam_nicknames
from apex_config_files import ConfigError, ConfigFile, quote, quoted_text, vdf_nodes


APP_PATH = ("userlocalconfigstore", "software", "valve", "steam", "apps", "1172470")


def accounts(secret):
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
            self.file = ConfigFile.read(folder / "userdata" / number / "config" / "localconfig.vdf")
        except FileNotFoundError as error:
            raise ConfigError("这个账号还没有 Steam 本机配置，请先用该账号登录 Steam") from error
        self.nodes, fields = vdf_nodes(self.file.text, APP_PATH)
        if APP_PATH[:4] not in self.nodes:
            raise ConfigError("无法识别该账号的 Steam 本机配置")
        options = fields.get("launchoptions", [])
        if len(options) > 1:
            raise ConfigError("Steam 配置里有重复的 Apex 启动项")
        self.token = options[0] if options else None
        self.current = quoted_text(self.token) if self.token else ""
        if len(self.current) > 2000 or any(ord(char) < 32 for char in self.current):
            raise ConfigError("已有启动项无法由 Evo 编辑，请先在 Steam 中整理")

    def prepare(self, value):
        if not isinstance(value, str) or len(value) > 2000 or any(ord(char) < 32 for char in value):
            raise ConfigError("启动项须为一行文字，最多 2000 字符")
        value = value.strip()
        if value == self.current:
            return [], []
        text = self.file.text
        if self.token:
            start, end = self.token.span()
            updated = text[:start] + quote(value) + text[end:]
        else:
            depth = max(len(node) for node in self.nodes)
            close = self.nodes[APP_PATH[:depth]][1]
            start = text.rfind("\n", 0, close) + 1
            separator = "\r\n" if "\r\n" in text else "\n"
            if not re.fullmatch(r"[ \t]*", text[start:close]):
                start = close
                prefix = separator
            else:
                prefix = ""
            block = []
            for index in range(depth, len(APP_PATH)):
                block += ["\t" * index + quote(APP_PATH[index]), "\t" * index + "{"]
            block.append("\t" * len(APP_PATH) + '"LaunchOptions"\t\t' + quote(value))
            block.extend("\t" * index + "}" for index in reversed(range(depth, len(APP_PATH))))
            updated = text[:start] + prefix + separator.join(block) + separator + text[start:]
        return [{"key": "launch", "before": self.current, "after": value}], [(self.file, self.file.encode(updated))]
