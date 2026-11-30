"""游戏界面在不同宽高比下摆在哪：把配置里的坐标（1920×1080 基准）换算成截图上的像素。所有裁小块的地方都经过这里。

2026-10-20 用 16:10 实测（DX12 全屏、启动项 -w 2560 -h 1600，见 docs/识别经验.md）：
- 比 16:9 窄的画面（16:10、4:3、5:4），游戏按宽度缩放界面：界面和 16:9 时一样宽，上下多出一截
  （5:4 是 2026-11-29 网友 16:10 显示器上的截图验证的：照同样的 anchor 换算，画面全都认得出）
- 多出来的高度怎么分，每块界面不一样，写在 config 里每个区域旁边的 "anchor"（不写就用整个文件的 "anchor"）：
  "top" 贴上边、"center" 居中、"bottom" 贴下边，或者 0–1 之间的数（多出来的高度里，这块界面上面空出几成）
- 比 16:9 宽的画面（21:9 带鱼屏，2026-11-30 用网友 3440×1440 的截图量的）反过来：游戏按高度缩放界面，左右多出一截。
  菜单（大厅中间、总结页、经验值页、数据页）摆在中间一块 16:9 里；对局中左下角、右上角、右下角和开局横幅贴着左右边。
  横着贴哪边也写在 "anchor" 里：写成两个值的列表 [竖着, 横着]，如 ["bottom", "left"]；横着是 "left" 贴左边、
  "center" 居中、"right" 贴右边，或者 0–1 之间的数（多出来的宽度里，这块界面左边空出几成）。只写一个值时横着居中
- 16:9 时没有多出来的高度、宽度，anchor 不起作用，结果和以前完全一样
- 游戏的宽高比不一定等于截图的宽高比：DX12 全屏用拉伸分辨率时，游戏按 2560×1600 摆界面，再压扁成显示器的 2560×1440。
  所以分两步：先按游戏的宽高比摆好，再横竖各自拉伸到截图大小。游戏的宽高比用 set_game_aspect() 设（没设 = 和截图一样）
- 黑边（2026-11-30 网友 1920×1440 的截图：4:3 的分辨率、没加去黑边的启动项，Apex 自己在上下各加 120 像素黑边，
  中间是 1920×1200 的 16:10 画面）：set_bars() 设上下左右的黑边各占截图的几成（game_aspect.find_bars 从截图上找），
  换算时只用黑边里面那一块。游戏的宽高比照旧指整个画面（含黑边，也就是视频设置里的分辨率），
  黑边里面的比例 = 它 × 去掉黑边以后宽、高各剩几成之比（4:3 × 1 / (1200/1440) = 16:10）
"""

ANCHORS = {"top": 0.0, "center": 0.5, "bottom": 1.0, "left": 0.0, "right": 1.0}
SAME_ASPECT = 0.01  # 宽高比相差不到这么多，算同一种（1366×768、1360×768 都算 16:9）

_game_aspect = None  # 游戏的宽高比（宽 / 高，含黑边）；None = 和截图一样
_bars = None  # 黑边：(左, 上, 右, 下) 各占截图宽、高的几成；None = 没有黑边


def set_game_aspect(aspect):
    """设置游戏的宽高比（如 16 / 10）；None = 和截图一样。"""
    global _game_aspect
    _game_aspect = aspect


def game_aspect():
    return _game_aspect


def set_bars(bars):
    """设置黑边：(左, 上, 右, 下) 各占截图宽、高的几成（如上下各 120 / 1440）；None = 没有黑边。"""
    global _bars
    _bars = tuple(bars) if bars and any(bars) else None


def bars():
    return _bars


def anchor_value(anchor, default=0.0):
    """"top" / "center" / "bottom" / "left" / "right" / 0–1 的数 → 0–1 的数；没写（None）用 default。"""
    if anchor is None:
        return default
    return ANCHORS[anchor] if isinstance(anchor, str) else float(anchor)


def split_anchor(anchor):
    """config 里的 anchor → (竖着, 横着)，都是 0–1 的数。一个值只管竖着（没写当作贴上边），横着居中；
    两个值的列表是 [竖着, 横着]。"""
    if isinstance(anchor, (list, tuple)):
        vertical, horizontal = anchor
        return anchor_value(vertical), anchor_value(horizontal, 0.5)
    return anchor_value(anchor), 0.5


class Mapping:
    """一张截图上，一块界面（同一个 anchor）的换算：基准坐标 → 截图像素。
    shape：截图的 (高, 宽, ...)；base：基准分辨率 [宽, 高]；aspect：游戏的宽高比（None = 用 set_game_aspect 设的）；
    bars：黑边（None = 用 set_bars 设的）。"""

    def __init__(self, shape, base, anchor=None, aspect=None, bars=None):
        h, w = shape[:2]
        left, top, right, bottom = bars or _bars or (0, 0, 0, 0)
        aspect = (aspect or _game_aspect or w / h) * (1 - left - right) / (1 - top - bottom)  # 黑边里面游戏画面的比例
        bw, bh = base
        vertical, horizontal = split_anchor(anchor)
        self.dx = self.dy = 0.0
        canvas_w, canvas_h = bw, bh  # 游戏的画面有多大（基准像素）
        if aspect < bw / bh - SAME_ASPECT:  # 比 16:9 窄：按宽缩放，上下多出来
            canvas_h = bw / aspect
            self.dy = vertical * (canvas_h - bh)
        elif aspect > bw / bh + SAME_ASPECT:  # 比 16:9 宽：按高缩放，左右多出来
            canvas_w = bh * aspect
            self.dx = horizontal * (canvas_w - bw)
        self.x0, self.y0 = left * w, top * h  # 黑边里面那一块的左上角（截图像素）
        # 基准像素 → 截图像素（横竖各自，压扁过的截图两个不一样）
        self.sx, self.sy = w * (1 - left - right) / canvas_w, h * (1 - top - bottom) / canvas_h

    def box(self, box):
        """基准坐标 [x, y, 宽, 高] → 截图上的像素 (左, 上, 右, 下)。"""
        x, y, w, h = box
        return (round(self.x0 + (x + self.dx) * self.sx), round(self.y0 + (y + self.dy) * self.sy),
                round(self.x0 + (x + self.dx + w) * self.sx), round(self.y0 + (y + self.dy + h) * self.sy))


def cut(img, box, base, anchor=None, aspect=None):
    """按基准坐标从截图上裁一块（原分辨率，不缩放）。"""
    x0, y0, x1, y1 = Mapping(img.shape, base, anchor, aspect).box(box)
    return img[max(0, y0):y1, max(0, x0):x1]
