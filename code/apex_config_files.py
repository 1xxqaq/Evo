"""Apex 和 Steam 配置的保留格式读写，写入前保存原件并检查文件版本。

Steam 的文件只读（2026-12-05 用户定的）：write_changes 只用来写 Apex 的游戏设置。"""

import hashlib
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

KEEP_BACKUPS = 20  # 写游戏设置前的备份只留最近 20 次，免得越堆越多


class ConfigError(ValueError):
    pass


def _refuse_links(path):
    """文件本身和上面各级文件夹有一级是链接（符号链接、目录联接）就不读写。

    逐级问 is_symlink / is_junction，不拿 resolve() 和原路径比：路径里有 Windows 短文件名
    （如 C:\\Users\\XXXXXX~1）时两种写法不一样，会被误判成链接。"""
    path = Path(path).absolute()
    for level in (path, *path.parents):
        if level.is_symlink() or level.is_junction():
            name = level.name or str(level)
            raise ConfigError(f"「{name}」是指向别的位置的链接（符号链接或目录联接），为了不改错文件，"
                              "Evo 不读写链接里的配置，请在游戏或 Steam 里修改")


@dataclass
class ConfigFile:
    path: Path
    raw: bytes
    text: str
    encoding: str
    bom: bytes

    @classmethod
    def read(cls, path, limit=16 * 1024 * 1024):
        _refuse_links(path)
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ConfigError(f"{path.name} 超出可读取大小")
        for bom, encoding in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
            if raw.startswith(bom):
                break
        else:
            bom, encoding = b"", "utf-8"
        return cls(path, raw, raw[len(bom):].decode(encoding), encoding, bom)

    def encode(self, text):
        return self.bom + text.encode(self.encoding)


TOKEN = re.compile(r'\s+|//[^\r\n]*|[{}]|"(?:\\[^\r\n]|[^"\\\r\n])*"')


def vdf_nodes(text, target):
    """返回目标路径各层的位置以及目标下的字符串键值。"""
    stack = []
    key = None
    nodes, fields = {}, {}
    end = 0
    for part in TOKEN.finditer(text):
        if part.start() != end:
            raise ConfigError("配置文件格式无法识别")
        end = part.end()
        word = part[0]
        if word.isspace() or word.startswith("//"):
            continue
        if word == "{":
            if key is None:
                raise ConfigError("配置文件缺少分组名称")
            stack.append(key)
            marker = tuple(stack)
            if marker == target[:len(stack)]:
                if marker in nodes:
                    raise ConfigError("配置文件里有重复分组")
                nodes[marker] = [part.end(), None]
            key = None
        elif word == "}":
            if not stack or key is not None:
                raise ConfigError("配置文件的括号不完整")
            marker = tuple(stack)
            if marker in nodes:
                nodes[marker][1] = part.start()
            stack.pop()
        elif key is None:
            key = word[1:-1].casefold()
        else:
            if tuple(stack) == target:
                fields.setdefault(key, []).append(part)
            key = None
    if stack or key is not None or text[end:].strip("\x00"):
        raise ConfigError("配置文件格式不完整")
    return nodes, fields


def quoted_text(token):
    return re.sub(r'\\(["\\])', r'\1', token[0][1:-1])


def quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', r'\"') + '"'


def replace_spans(text, edits):
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text


def revision(files):
    return {file.path.name: hashlib.sha256(str(file.path).encode() + b"\0" + file.raw).hexdigest()
            for file in files}


def _atomic(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".evo-", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with temporary.open("wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_changes(changes, backup_root, guard):
    """changes 是 [(原件, 新字节)]。备份全部原件后逐文件替换，普通写入失败时回滚。"""
    for file, _ in changes:
        if not file.path.stat().st_mode & stat.S_IWRITE:
            raise ConfigError(f"{file.path.name} 被设成了只读（可能是你为了拉伸分辨率设的），Evo 不会改它；要改请先取消只读")
    guard()
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("backup-%Y%m%d-%H%M%S-%f-"), dir=backup_root))
    for file, _ in changes:
        (backup / file.path.name).write_bytes(file.raw)
    written = []
    try:
        for file, updated in changes:
            guard()
            if ConfigFile.read(file.path).raw != file.raw:
                raise ConfigError(f"{file.path.name} 已改变，请重新读取")
            _atomic(file.path, updated)
            written.append((file, updated))
            if ConfigFile.read(file.path).raw != updated:
                raise ConfigError(f"{file.path.name} 写入后核对失败")
    except (OSError, ValueError) as error:
        for file, updated in reversed(written):
            try:
                if ConfigFile.read(file.path).raw != updated:
                    raise ConfigError("配置已被其他程序更改")
                _atomic(file.path, file.raw)
            except (OSError, ValueError) as rollback_error:
                raise ConfigError(f"部分设置未能自动恢复。原文件备份在 {backup}") from rollback_error
        if isinstance(error, ConfigError):
            raise
        raise ConfigError(f"写入失败，原文件备份在 {backup}") from error
    _prune_backups(backup_root, backup)
    return str(backup)


def _prune_backups(backup_root, current):
    """写成功以后只留最近 KEEP_BACKUPS 次的备份：这次的一定留，别的按文件夹名（以时间开头）从新到旧留。
    只在写成功以后删，写失败的那次留着；链接不碰。"""
    folders = sorted((folder for folder in backup_root.glob("backup-*") if folder != current
                      and folder.is_dir() and not folder.is_symlink() and not folder.is_junction()),
                     key=lambda folder: folder.name, reverse=True)
    for folder in folders[KEEP_BACKUPS - 1:]:
        shutil.rmtree(folder, ignore_errors=True)
