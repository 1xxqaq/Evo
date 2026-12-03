"""发收支公示：把本机的收支表（仓库旁边的 运营/finance/收支.csv）检查一遍，转成 finance.json 上传到 R2，Evo 设置页的「收支公示」卡片读它
（格式和 Evo 怎么读见 code/finance_data.py）。

    python tools/finance.py               检查表 → 打印预览（合计、每一笔）→ 输入 y 才上传 → 下载回来核对
    python tools/finance.py --check       只检查表、打印预览，不上传
    python tools/finance.py --out 文件    只生成 json 写到这个文件，不上传（示例行也放过）。在本机看效果：
        python tools/finance.py --out dist/finance-preview.json
        $env:EVO_FINANCE_URL = "file:///E:/Evo-Apex/Evo/dist/finance-preview.json"（PowerShell，只对这个窗口有效）
        python code/evo_app.py   → 设置页右下角的卡片读这份文件（安装版的 Evo 要先关掉）
    python tools/finance.py --show        看线上现在是什么
    python tools/finance.py --init        运营/finance/ 里还没有表时，建一张示例表

表（E:\\Evo-Apex\\运营\\finance\\收支.csv，Evo 仓库旁边的「运营」文件夹，只在本机、不进 git）四列：类型,名称,金额,备注
  - 类型：收入 或 支出
  - 名称：最多 40 个字，比如"Mirror酱 分成""Cloudflare Workers 付费版"
  - 金额：人民币元，最多两位小数（可以带 ¥ 和千位逗号），不能是负数。美元等外币自己换算好，原价写在备注里
  - 备注：可以空着，最多 120 个字
  一笔一行，Evo 里按表里的顺序显示；收入、支出的合计 Evo 自己加。用 Excel 编辑时另存为「CSV UTF-8（逗号分隔）」
  （中文 Windows 上 Excel 默认存的 GBK 也认）。表里带"示例"两个字的行不能上传，先删掉。

传到 R2（https://dl.evotracker.cn/finance.json），文件里的"截至"日期是上传那天（北京时间）。
Evo 开着"自动检查新版本"时，玩家打开设置页就会读（10 分钟内不重读），所以传上去以后玩家下次打开设置页就能看到。
加 --yes 不再问"确认上传吗"。
"""

import argparse
import csv
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import code_path  # noqa: F401  先把 code/ 加进搜索路径，下面才能 import 程序代码（见 code_path.py）
import finance_data
from release import DIST, Stop

TABLE = code_path.ROOT.parent / "运营" / "finance" / "收支.csv"  # 2026-12-03 起在仓库旁边的「运营」文件夹
COLUMNS = ["类型", "名称", "金额", "备注"]
KIND_KEYS = {text: key for key, text in finance_data.KINDS.items()}  # {"收入": "in", "支出": "out"}
NAME = "finance.json"
CONTENT_TYPE = "application/json; charset=utf-8"
EXAMPLE = "示例"
BEIJING = timezone(timedelta(hours=8))
AMOUNT_RE = re.compile(r"\d+(\.\d{1,2})?")


def read_table(path):
    """读表，返回 [(行号, {列名: 内容}), ...]（空行跳过）。GBK、UTF-8（带不带 BOM）、UTF-16 都认。"""
    try:
        raw = path.read_bytes()
    except OSError:
        raise Stop(f"找不到 {path}（先运行 python tools/finance.py --init 建示例表）") from None
    encodings = ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Stop(f"{path.name} 读不出来：用 Excel 另存为「CSV UTF-8（逗号分隔）」再试")
    first = text.split("\n", 1)[0]
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t" if "\t" in first and "," not in first else ","))
    header = [cell.strip() for cell in rows[0]] if rows else []
    while header and not header[-1]:
        header.pop()
    if header != COLUMNS:
        raise Stop(f"{path.name} 第 1 行（表头）要是：{','.join(COLUMNS)}\n    现在是：{','.join(header)}")
    out = []
    for number, row in enumerate(rows[1:], start=2):
        cells = [" ".join(cell.split()) for cell in row] + [""] * len(COLUMNS)
        if any(c.strip() for c in row[len(COLUMNS):]):
            raise Stop(f"{path.name} 第 {number} 行多了一列（备注里有英文逗号时，整格用英文双引号括起来，或者改成中文逗号）")
        if any(cells[:len(COLUMNS)]):
            out.append((number, dict(zip(COLUMNS, cells))))
    return out


def parse_amount(text):
    """"¥1,234.5" → Decimal("1234.5")；不像样返回 None。"""
    text = text.replace("¥", "").replace("￥", "").replace(",", "").replace("，", "").replace(" ", "")
    if not AMOUNT_RE.fullmatch(text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def check(rows, examples=False):
    """检查每一行，返回 finance.json 里的 items；有不对的一起列出来停下。examples：示例行也放过（--out 生成本机预览用，上传时不放过）。"""
    items, errors = [], []
    for number, row in rows:
        where = f"第 {number} 行"
        kind = KIND_KEYS.get(row["类型"])
        amount = parse_amount(row["金额"])
        if kind is None:
            errors.append(f"{where}：类型要写「收入」或「支出」（现在是「{row['类型']}」）")
        if not row["名称"]:
            errors.append(f"{where}：名称是空的")
        elif len(row["名称"]) > finance_data.NAME_MAX:
            errors.append(f"{where}：名称最多 {finance_data.NAME_MAX} 个字（现在 {len(row['名称'])} 个）")
        if amount is None or amount > finance_data.AMOUNT_MAX:
            errors.append(f"{where}：金额要是不小于 0 的数字、最多两位小数（现在是「{row['金额']}」）")
        if len(row["备注"]) > finance_data.NOTE_MAX:
            errors.append(f"{where}：备注最多 {finance_data.NOTE_MAX} 个字（现在 {len(row['备注'])} 个）")
        if not examples and (EXAMPLE in row["名称"] or EXAMPLE in row["备注"]):
            errors.append(f"{where}：还是示例（带「{EXAMPLE}」两个字），换成真的或删掉")
        if kind and row["名称"] and amount is not None:
            item = {"kind": kind, "name": row["名称"], "amount": float(amount) if amount % 1 else int(amount)}
            if row["备注"]:
                item["note"] = row["备注"]
            items.append(item)
    if len(rows) > finance_data.MAX_ITEMS:
        errors.append(f"最多 {finance_data.MAX_ITEMS} 笔（现在 {len(rows)} 笔），早的可以合并成一行")
    if errors:
        raise Stop("表里有几处要改：\n    " + "\n    ".join(errors))
    return items


def build(items, today=None):
    today = today or datetime.now(BEIJING).date()
    data = {"v": finance_data.FORMAT, "updated": today.isoformat(), "items": items}
    shown = finance_data.clean(data)
    if shown is None or len(shown["items"]) != len(items):
        raise Stop("生成的文件 Evo 读出来少了几笔（不该发生）")
    return data


def describe(data):
    """打印给人看：合计和每一笔（Evo 读出来的样子）。"""
    shown = finance_data.clean(data)
    if shown is None:
        return "  格式不对，Evo 读不出来"
    lines = [f"  截至 {shown['updated']}：收入 +{finance_data.money(shown['income'])}，"
             f"支出 −{finance_data.money(shown['expense'])}，共 {len(shown['items'])} 笔"]
    for item in shown["items"]:
        sign = "+" if item["kind"] == "in" else "−"
        lines.append(f"    {finance_data.KINDS[item['kind']]}  {item['name']}  {sign}{finance_data.money(item['cents'])}"
                     + (f"  （{item['note']}）" if item["note"] else ""))
    return "\n".join(lines)


def online():
    """线上现在的文件（没有、格式不对返回 None）。"""
    from publish import DL, remote_bytes  # 用到 R2 时才引入（只检查表、--out 不需要）
    body = remote_bytes(f"{DL}/{NAME}")
    try:
        return json.loads(body.decode("utf-8")) if body is not None else None
    except ValueError:
        return None


def upload(data):
    from publish import BUCKET, DL, remote_bytes, wrangler
    local = DIST / NAME
    body = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(body)
    print(f"\n上传到 R2：{DL}/{NAME}（{len(body) / 1024:.1f} KB）")
    wrangler("r2", "object", "put", f"{BUCKET}/{NAME}", "--file", str(local), "--remote",
             "--cache-control", "no-cache", "--content-type", CONTENT_TYPE)
    if remote_bytes(f"{DL}/{NAME}") != body:
        raise Stop(f"{DL}/{NAME} 和本机的 {local} 不一样")
    print("    ✅ 下载回来核对过，一样")


def init(path):
    if path.exists():
        raise Stop(f"{path} 已经有了，不覆盖")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [COLUMNS, ["收入", "示例：Mirror酱 分成", "100", "11 月"],
            ["支出", "示例：域名 evotracker.cn", "38", "一年"],
            ["支出", "示例：Cloudflare Workers 付费版", "36.2", "每月 5 美元，按付款那天的汇率"]]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    print(f"建好了 {path}（里面是示例，换成真的）")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="发收支公示（说明见 finance.py 开头）")
    parser.add_argument("--check", action="store_true", help="只检查表、打印预览，不上传")
    parser.add_argument("--out", help="只生成 json 写到这个文件，不上传")
    parser.add_argument("--show", action="store_true", help="看线上现在是什么")
    parser.add_argument("--init", action="store_true", help="建一张示例表")
    parser.add_argument("--file", default=str(TABLE), help="表在哪（默认 ../运营/finance/收支.csv）")
    parser.add_argument("--yes", action="store_true", help="不再问确认")
    args = parser.parse_args()
    path = Path(args.file)
    try:
        if args.init:
            init(path)
            return 0
        if args.show:
            current = online()
            print(f"线上的 {NAME}：\n" + ("  没有这个文件" if current is None else describe(current)))
            return 0
        data = build(check(read_table(path), examples=bool(args.out)))
        if args.check:
            print("表没有问题，Evo 里会显示：\n" + describe(data))
            return 0
        if args.out:
            Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            print(describe(data) + f"\n写到了 {args.out}（没有上传）")
            return 0
        current = online()
        print("线上现在：\n" + ("  没有这个文件" if current is None else describe(current)))
        print("要换成：\n" + describe(data))
        try:
            agreed = args.yes or input("\n确认上传吗？输入 y 上传：").strip().lower() == "y"
        except EOFError:  # 没有人在键盘前（比如 Claude 运行的）：不上传
            agreed = False
        if not agreed:
            print("没有上传")
            return 1
        upload(data)
        print("\n发好了：玩家下次打开设置页就能看到（开着自动检查新版本的，10 分钟内读过的要等一会儿）")
        return 0
    except Stop as e:
        print(f"❌ {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
