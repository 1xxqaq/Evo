"""发赞助位：把本机的赞助表和图片检查一遍，转成 promo.json，连图片一起上传到 R2，Evo 总览页、侧边栏的赞助位读它
（格式和 Evo 怎么读、怎么显示见 code/promo_data.py）。

    python tools/promo.py               检查表和图片 → 打印预览 → 输入 y 才上传 → 下载回来核对
    python tools/promo.py --check       只检查、打印预览，不上传
    python tools/promo.py --out 文件夹  只生成 promo.json、复制图片到这个文件夹，不上传（示例行也放过）。在本机看效果：
        python tools/promo.py --out dist/promo-preview
        $env:EVO_PROMO_URL = "file:///E:/Evo-Apex/Evo/dist/promo-preview/promo.json"（PowerShell，只对这个窗口有效）
        python code/evo_app.py   → 打开 Evo 窗口过几秒读到，再打开一次页面就显示（安装版的 Evo 要先关掉；要开着"自动检查新版本"）
    python tools/promo.py --clear       撤下所有赞助（传一份空的清单，玩家下次打开页面就没有了，存着的图片也删掉）
    python tools/promo.py --show        看线上现在是什么
    python tools/promo.py --init        运营/promo/ 里还没有表时，建一张示例表

表（E:\\Evo-Apex\\运营\\promo\\赞助.csv，Evo 仓库旁边的「运营」文件夹，只在本机、不进 git），图片放在表旁边。列：
  - 编号：小写字母开头，只有小写字母、数字、下划线，最多 24 个（如 acc_2612）。匿名统计按它计数，换一批素材就换一个编号
  - 位置：侧边栏 / 总览页 / 都放
  - 图片：表旁边的图片文件名（小写字母、数字、- 和 _，png / jpg / webp），2:1（如 736×368），最大 512 KB
  - 赞助商：最多 30 个字（读屏软件念、关掉时说的是它）
  - 标题、说明：总览页卡片上的（最多 20 个字、40 个字；说明可以空着，标题空着时写赞助商）
  - 链接：https 开头，点了在玩家的浏览器里打开；卡片上写着要去的网站
  - 标签：广告 / 赞助 / 推荐（空着是"广告"；放自家的东西用"推荐"）
  - 开始、结束：2026-12-10 这样（按玩家电脑上的日期，两头都算），可以空着
  - 版本：只给这些版本的 Evo 看，写法同公告（如 >=0.8.2），可以空着
  - 权重：同一个位置有几条时按它随机（1–100，空着是 1）
  表里带"示例"两个字的行不能上传，先删掉。用 Excel 编辑时另存为「CSV UTF-8（逗号分隔）」（GBK 也认）。

传到 R2：https://dl.evotracker.cn/promo/promo.json 和同一个文件夹里的图片（先传图片、再传清单）。
Evo 开着"自动检查新版本"时，打开页面几秒后读（30 分钟内不重读），图片下好了**下一次打开页面**才显示。加 --yes 不再问"确认上传吗"。
"""

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
from pathlib import Path

import code_path  # noqa: F401  先把 code/ 加进搜索路径，下面才能 import 程序代码（见 code_path.py）
import promo_data
from release import DIST, Stop

FOLDER = code_path.ROOT.parent / "运营" / "promo"
TABLE = FOLDER / "赞助.csv"
COLUMNS = ["编号", "位置", "图片", "赞助商", "标题", "说明", "链接", "标签", "开始", "结束", "版本", "权重"]
WHERE = {"侧边栏": ["side"], "总览页": ["card"], "都放": ["side", "card"]}
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
NAME = "promo.json"
PREFIX = "promo"  # R2 里的文件夹
EXAMPLE = "示例"
RATIO = (1.9, 2.1)  # 宽 / 高，2:1 上下差一点也行
MIN_WIDTH = 368  # 侧边栏小卡 184 像素宽，高分屏要两倍


def read_table(path):
    """读表，返回 [(行号, {列名: 内容}), ...]（空行跳过）。GBK、UTF-8（带不带 BOM）、UTF-16 都认。"""
    try:
        raw = path.read_bytes()
    except OSError:
        raise Stop(f"找不到 {path}（先运行 python tools/promo.py --init 建示例表）") from None
    for encoding in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Stop(f"{path.name} 读不出来：用 Excel 另存为「CSV UTF-8（逗号分隔）」再试")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    header = [cell.strip() for cell in rows[0]] if rows else []
    while header and not header[-1]:
        header.pop()
    if header != COLUMNS:
        raise Stop(f"{path.name} 第 1 行（表头）要是：{','.join(COLUMNS)}\n    现在是：{','.join(header)}")
    out = []
    for number, row in enumerate(rows[1:], start=2):
        cells = [" ".join(cell.split()) for cell in row] + [""] * len(COLUMNS)
        if any(c.strip() for c in row[len(COLUMNS):]):
            raise Stop(f"{path.name} 第 {number} 行多了一列（文字里有英文逗号时，整格用英文双引号括起来，或者改成中文逗号）")
        if any(cells[:len(COLUMNS)]):
            out.append((number, dict(zip(COLUMNS, cells))))
    return out


def image_size(body):
    """图片的 (宽, 高)；读不出来返回 None。"""
    import cv2
    import numpy as np
    picture = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_UNCHANGED)
    return None if picture is None else (picture.shape[1], picture.shape[0])


def check(rows, folder, examples=False):
    """检查每一行和图片，返回 (promo.json 里的 items, {图片名: 内容})；有不对的一起列出来停下。"""
    items, images, errors, seen = [], {}, [], set()
    for number, row in rows:
        where = f"第 {number} 行"
        pid, image = row["编号"], row["图片"]
        if not promo_data.ID_RE.fullmatch(pid):
            errors.append(f"{where}：编号要小写字母开头，只有小写字母、数字、下划线，最多 24 个（现在是「{pid}」）")
        elif pid in seen:
            errors.append(f"{where}：编号「{pid}」重复了")
        seen.add(pid)
        if row["位置"] not in WHERE:
            errors.append(f"{where}：位置要写「侧边栏」「总览页」或「都放」（现在是「{row['位置']}」）")
        body = None
        if not promo_data.IMAGE_RE.fullmatch(image):
            errors.append(f"{where}：图片名只能有小写字母、数字、- 和 _，是 png / jpg / webp（现在是「{image}」）")
        else:
            try:
                body = (folder / image).read_bytes()
            except OSError:
                errors.append(f"{where}：表旁边找不到图片 {image}")
        if body is not None:
            size = image_size(body)
            if len(body) > promo_data.MAX_IMAGE:
                errors.append(f"{where}：{image} 有 {len(body) // 1024} KB，最大 {promo_data.MAX_IMAGE // 1024} KB（压缩一下，webp 最小）")
            if size is None:
                errors.append(f"{where}：{image} 读不出来，不是正常的图片")
            elif not RATIO[0] <= size[0] / size[1] <= RATIO[1] or size[0] < MIN_WIDTH:
                errors.append(f"{where}：{image} 是 {size[0]}×{size[1]}，要 2:1、至少 {MIN_WIDTH} 像素宽（如 736×368）")
        for column, limit in (("赞助商", promo_data.SPONSOR_MAX), ("标题", promo_data.TITLE_MAX), ("说明", promo_data.TEXT_MAX)):
            if len(row[column]) > limit:
                errors.append(f"{where}：{column}最多 {limit} 个字（现在 {len(row[column])} 个）")
        if not row["赞助商"]:
            errors.append(f"{where}：赞助商是空的")
        if not promo_data.safe_link(row["链接"]):
            errors.append(f"{where}：链接要 https:// 开头、不带空格（现在是「{row['链接']}」）")
        tag = row["标签"] or "广告"
        if tag not in promo_data.TAGS:
            errors.append(f"{where}：标签要写「广告」「赞助」或「推荐」（现在是「{row['标签']}」）")
        for column in ("开始", "结束"):
            if row[column] and not promo_data.DATE_RE.fullmatch(row[column]):
                errors.append(f"{where}：{column}要写成 2026-12-10 这样（现在是「{row[column]}」）")
        if row["开始"] and row["结束"] and row["开始"] > row["结束"]:
            errors.append(f"{where}：开始比结束晚")
        if row["版本"] and promo_data.notice_check.versions_ok(row["版本"]) is None:
            errors.append(f"{where}：版本写法不对（如 >=0.8.2，几个条件用英文逗号隔开）")
        weight = int(row["权重"]) if row["权重"].isdigit() else (1 if not row["权重"] else 0)
        if not 1 <= weight <= 100:
            errors.append(f"{where}：权重要是 1–100 的整数（现在是「{row['权重']}」）")
        if not examples and any(EXAMPLE in row[c] for c in ("赞助商", "标题", "说明")):
            errors.append(f"{where}：还是示例（带「{EXAMPLE}」两个字），换成真的或删掉")
        if body is None or row["位置"] not in WHERE:
            continue
        item = {"id": pid, "slots": WHERE[row["位置"]], "image": image, "sha256": hashlib.sha256(body).hexdigest(),
                "sponsor": row["赞助商"], "title": row["标题"], "text": row["说明"], "link": row["链接"], "tag": tag,
                "from": row["开始"] or None, "until": row["结束"] or None, "versions": row["版本"] or None, "weight": weight}
        items.append({k: v for k, v in item.items() if v not in (None, "")})
        images[image] = body
    if len(rows) > promo_data.MAX_ITEMS:
        errors.append(f"最多 {promo_data.MAX_ITEMS} 条（现在 {len(rows)} 条）")
    if errors:
        raise Stop("表里有几处要改：\n    " + "\n    ".join(errors))
    return items, images


def build(items):
    data = {"v": promo_data.FORMAT, "items": items}
    shown = promo_data.clean(data)
    if shown is None or len(shown) != len(items):
        raise Stop("生成的清单 Evo 读出来少了几条（不该发生）")
    return data


def describe(data):
    """打印给人看：每一条 Evo 读出来的样子。"""
    shown = promo_data.clean(data)
    if shown is None:
        return "  格式不对，Evo 读不出来"
    if not shown:
        return "  空的（Evo 里什么都不显示）"
    place = {("side",): "侧边栏", ("card",): "总览页", ("side", "card"): "侧边栏 + 总览页"}
    lines = []
    for i in shown:
        when = f"{i['from'] or '现在'} 到 {i['until'] or '一直'}"
        lines.append(f"  [{i['tag']}] {i['id']}：{i['sponsor']} · {place[tuple(i['slots'])]} · {when} · 权重 {i['weight']}"
                     + (f" · 版本 {i['versions']}" if i["versions"] else ""))
        lines.append(f"      标题「{i['title'] or i['sponsor']}」" + (f" 说明「{i['text']}」" if i["text"] else "")
                     + f" → {i['domain']}（{i['image']}）")
    return "\n".join(lines)


def online():
    """线上现在的清单（没有、格式不对返回 None）。"""
    from publish import DL, remote_bytes
    body = remote_bytes(f"{DL}/{PREFIX}/{NAME}")
    try:
        return json.loads(body.decode("utf-8")) if body is not None else None
    except ValueError:
        return None


def upload(data, images):
    """先传图片、再传清单（反过来的话玩家可能读到清单、图片还没有），每个都下载回来核对。"""
    from publish import BUCKET, DL, remote_bytes, wrangler
    local = DIST / "promo"
    local.mkdir(parents=True, exist_ok=True)
    files = [(name, body, TYPES[name.rsplit(".", 1)[1]]) for name, body in images.items()]
    files.append((NAME, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), "application/json; charset=utf-8"))
    for name, body, content_type in files:
        (local / name).write_bytes(body)
        print(f"\n上传到 R2：{DL}/{PREFIX}/{name}（{len(body) / 1024:.1f} KB）")
        wrangler("r2", "object", "put", f"{BUCKET}/{PREFIX}/{name}", "--file", str(local / name), "--remote",
                 "--cache-control", "no-cache", "--content-type", content_type)
        if remote_bytes(f"{DL}/{PREFIX}/{name}") != body:
            raise Stop(f"{DL}/{PREFIX}/{name} 和本机的 {local / name} 不一样")
        print("    ✅ 下载回来核对过，一样")


def init(path):
    if path.exists():
        raise Stop(f"{path} 已经有了，不覆盖")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [COLUMNS, ["example_1", "都放", "example.png", "示例赞助商", "示例：标题最多 20 个字", "示例：一句说明",
                      "https://evotracker.cn/", "推荐", "", "", "", ""]]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    print(f"建好了 {path}（里面是示例，换成真的；图片放在表旁边）")


def confirm(args, question):
    try:
        return args.yes or input(f"\n{question}输入 y 继续：").strip().lower() == "y"
    except EOFError:  # 没有人在键盘前（比如 Claude 运行的）：不上传
        return False


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="发赞助位（说明见 tools/promo.py 开头）")
    parser.add_argument("--check", action="store_true", help="只检查、打印预览，不上传")
    parser.add_argument("--out", help="只生成清单、复制图片到这个文件夹，不上传")
    parser.add_argument("--clear", action="store_true", help="撤下所有赞助（传一份空的清单）")
    parser.add_argument("--show", action="store_true", help="看线上现在是什么")
    parser.add_argument("--init", action="store_true", help="建一张示例表")
    parser.add_argument("--file", default=str(TABLE), help="表在哪（默认 ../运营/promo/赞助.csv，图片放在表旁边）")
    parser.add_argument("--yes", action="store_true", help="不再问确认")
    args = parser.parse_args()
    path = Path(args.file)
    try:
        if args.init:
            init(path)
            return 0
        if args.show or args.clear:
            current = online()
            print(f"线上的 {PREFIX}/{NAME}：\n" + ("  没有这个文件" if current is None else describe(current)))
            if args.show:
                return 0
            if not confirm(args, "确认撤下所有赞助吗？"):
                print("没有上传")
                return 1
            upload({"v": promo_data.FORMAT, "items": []}, {})
            print("\n撤下了：玩家下次打开页面读到空清单，再打开一次页面赞助位就没有了")
            return 0
        items, images = check(read_table(path), path.parent, examples=bool(args.out))
        data = build(items)
        if args.check:
            print("表和图片没有问题，Evo 里会显示：\n" + describe(data))
            return 0
        if args.out:
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            (out / NAME).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            for name in images:
                shutil.copyfile(path.parent / name, out / name)
            print(describe(data) + f"\n写到了 {out}（没有上传）")
            return 0
        current = online()
        print("线上现在：\n" + ("  没有这个文件" if current is None else describe(current)))
        print("要换成：\n" + describe(data))
        if not confirm(args, "确认上传吗？"):
            print("没有上传")
            return 1
        upload(data, images)
        print("\n发好了：玩家打开页面几秒后读到（30 分钟内读过的要等一会儿），再打开一次页面就显示")
        return 0
    except Stop as e:
        print(f"❌ {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
