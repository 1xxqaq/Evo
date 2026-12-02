"""素材池网站征集清单的示例图（开发工具）：python tools/pool_examples.py [--review]

2026-12-02 用户要的："征集清单换成我们当前素材库里的真实截图，玩家更清楚"。每一类事件一张 640×360 的 WebP，
写到 server/pool/web/img/ex/<事件>.webp（网站的 app.js 按事件名找）。只用开发者自己的截图和录像（16:9 简体）：
- 对局中的几类（击倒、助攻击倒、击杀、观战、捍卫者横幅、右上角数字、对局中画面）：从数据文件夹 recordings 里的整局录像，
  在 Evo 标的事件时刻截一帧（ffmpeg，要装好、在 PATH 里）
- 总结页、经验值页、大厅、开局、淘汰画面：captures/live/20261201_220326 里 Evo 存下的截图
- 开箱界面、开箱结束：用户给的两张截图，放在 captures/pool_examples/（不进 git）
别的玩家的名字、ID，开发者自己的游戏名，左上角那块调试信息（NAME / POS / ANG / VEL）都打马赛克（MASKS，按画面的比例；
对局中统一盖左下角的队友和自己、右上角击杀信息、左右边缘队友方向标、顶上指南针那一行）。网站谁都能看，换图以后一定要
用 --review 出的检查图放大看一遍还有没有露出来的名字。素材都在开发者电脑上，别的电脑上跑不了。
"""

import glob
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import code_path  # noqa: F401  先把 code/ 加进搜索路径（见 code_path.py）

ROOT = code_path.ROOT
OUT = ROOT / "server" / "pool" / "web" / "img" / "ex"
RECORDINGS = Path(r"E:\Evo Tracker Data\recordings")
RUN = ROOT / "captures" / "live" / "20261201_220326"
PACKS = ROOT / "captures" / "pool_examples"
W, H = 640, 360

DEBUG = (0.0, 0.0, 0.095, 0.065)
HUD = [DEBUG, (0.0, 0.74, 0.26, 1.0), (0.60, 0.10, 0.99, 0.34), (0.0, 0.16, 0.16, 0.74), (0.86, 0.34, 1.0, 0.80), (0.10, 0.0, 0.72, 0.105)]

# 事件 → (来源, 打码的区域)。来源：("录像", 录像文件名开头, 秒) 或 截图路径
SOURCES = {
    "summary": (RUN / "summary" / "01_221000.png", [(0.10, 0.26, 0.32, 0.31), (0.37, 0.26, 0.50, 0.31), (0.65, 0.26, 0.82, 0.31),
                                                    (0.0, 0.84, 0.42, 0.89), (0.60, 0.84, 0.97, 0.89), (0.0, 0.915, 0.13, 0.955)]),
    "xp": (RUN / "xp" / "xp_221007_still.png", [(0.0, 0.915, 0.15, 0.955)]),
    "lobby": (RUN / "lobby" / "lobby_220343_enter.png", [(0.0, 0.07, 0.14, 0.13), (0.30, 0.945, 0.72, 0.985)]),
    "match_start": (RUN / "match_start" / "match_start_220612_enter.png", [(0.0, 0.905, 0.13, 0.945)]),
    "hud_top": (("录像", "2026-11-30_235231", 80.0), HUD),
    "knock": (("录像", "2026-11-30_235231", 101.9), HUD + [(0.429, 0.655, 0.64, 0.712), (0.38, 0.705, 0.62, 0.74)]),
    "assist_knock": (("录像", "2026-11-21_220135", 387.7), HUD + [(0.455, 0.68, 0.67, 0.72), (0.25, 0.50, 0.48, 0.56)]),
    "kill": (("录像", "2026-11-30_235231", 114.1), HUD),
    "eliminated": (RUN / "eliminated" / "eliminated_221500_enter.png", [(0.0, 0.935, 0.16, 0.975)]),
    "champion": (("录像", "2026-11-21_214305", 1050.5), [DEBUG, (0.90, 0.0, 1.0, 0.13), (0.55, 0.53, 0.75, 0.58)]),
    "spectate": (("录像", "2026-11-21_214305", 410.0), HUD + [(0.38, 0.90, 0.64, 1.0), (0.66, 0.90, 1.0, 1.0), (0.44, 0.41, 0.66, 0.50)]),
    "pack_open": (PACKS / "pack_open.webp", [(0.0, 0.0, 0.115, 0.075)]),
    "pack_multi": (PACKS / "pack_multi.webp", [(0.0, 0.0, 0.115, 0.075)]),
    "in_match": (("录像", "2026-11-30_235231", 95.0), HUD),
}


def frame_from_recording(prefix, seconds, folder):
    """从整局录像（不是剪出来的片段：文件名只有日期、时间、传奇三段）里截一帧，存成 PNG，返回路径。"""
    found = [p for p in glob.glob(str(RECORDINGS / "*" / f"{prefix}_*.mp4")) if os.path.basename(p).count("_") == 2]
    if not found:
        sys.exit(f"找不到录像 {prefix}（数据文件夹的 recordings 里）")
    out = Path(folder) / f"{prefix}_{seconds}.png"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(seconds), "-i", found[0], "-frames:v", "1",
                    "-vf", "scale=1280:-1", str(out)], check=True)
    return out


def mosaic(img, box, block=14):
    """把 box（按画面的比例）里打成马赛克：缩小再放大，看不出字。"""
    w, h = img.size
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    part = img.crop((x0, y0, x1, y1))
    small = part.resize((max(1, (x1 - x0) // block), max(1, (y1 - y0) // block)), Image.BILINEAR)
    img.paste(small.resize(part.size, Image.NEAREST), (x0, y0))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    with tempfile.TemporaryDirectory(prefix="evo-pool-ex-") as tmp:
        for event, (src, boxes) in SOURCES.items():
            path = frame_from_recording(src[1], src[2], tmp) if isinstance(src, tuple) else src
            img = Image.open(path).convert("RGB").resize((1280, 720), Image.LANCZOS)  # 先在 1280 宽上打码，块大一些
            for box in boxes:
                mosaic(img, box)
            out = OUT / f"{event}.webp"
            img.resize((W, H), Image.LANCZOS).save(out, "WEBP", quality=80, method=6)
            made.append((event, out))
            print(f"{event}: {out.relative_to(ROOT)}（{out.stat().st_size // 1024} KB）")
    if "--review" in sys.argv:  # 检查图：两张一排、放大到 960 宽，看有没有露出来的名字
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 26)
        tw, th = 960, 540
        sheet = Image.new("RGB", (tw * 2, th * ((len(made) + 1) // 2)), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (event, out) in enumerate(made):
            sheet.paste(Image.open(out).resize((tw, th)), ((i % 2) * tw, (i // 2) * th))
            draw.text(((i % 2) * tw + 8, (i // 2) * th + 6), event, font=font, fill="yellow", stroke_width=2, stroke_fill="black")
        review = Path(tempfile.gettempdir()) / "evo_pool_examples_review.jpg"
        sheet.save(review, quality=85)
        print(f"检查图：{review}")


if __name__ == "__main__":
    main()
