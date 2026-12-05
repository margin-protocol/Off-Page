#!/usr/bin/env python3
"""偶然成像 FRAME / SHUFFLE 的卡片資料：試算表 → 網站資料，以及格式檢查。

設計部填的是試算表（範本在 data/frame/ 裡），網站讀的是 assets/frame/*.json。
抽卡程式（assets/frame.js）完全不寫死任何卡片，新增牌組或卡片只要改資料。

用法（在 repo 根目錄）：
    python3 scripts/frame_decks.py import data/frame/批次06B.xlsx
        設計部每一批都是「完整的一份」，所以只要匯入最新的那一份。
        也可以給好幾份：同一個編號以後面的檔案為準。
        需要 openpyxl：pip install openpyxl
    python3 scripts/frame_decks.py check
        只檢查 assets/frame/*.json（GitHub Actions 每次推上來都會跑，不需要 openpyxl）。

資料格式 v1.0：之後只會新增選填欄位或標籤，不改名、不刪欄位。
"""
import json, re, sys, pathlib, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "frame"
FORMAT = "1.0"

# 試算表的類別名稱 → 資料裡的代號（代號給程式用，畫面上顯示中文）
CATS = {"情境": "situation", "關係": "relation", "情緒": "emotion",
        "姿態": "pose", "神情": "expression", "服裝": "wardrobe", "道具": "prop",
        "場景": "scene", "構圖": "composition", "鏡頭": "camera", "光影": "lighting", "媒材": "medium",
        "種族": "origin"}   # 種族 AU：選用的附加卡，每位角色抽一張，不算在 6／12 張裡
MODES = {"獨幕": "solo", "雙幕": "duet", "群像": "group"}
FIXED = {"固定場景": "scene", "固定姿態": "pose", "固定光影": "lighting",
         "固定服裝": "wardrobe", "固定道具": "prop", "固定神情": "expression"}

# 常見的同義寫法：匯入時自動換成字典裡的標籤，並列出提醒（不用回頭改試算表）
ALIASES = {"行走": "走", "走路": "走", "站姿": "站", "站立": "站", "坐姿": "坐", "雨傘": "傘", "雨天": "雨", "下雨": "雨",
           "夜裡": "夜晚", "晚上": "夜晚", "早晨": "清晨", "椅子": "座位", "書桌": "桌子", "樓梯間": "樓梯"}
ALIASED = []
# 字典還沒正式收錄、但已經在用的標籤（等設計部確認後寫進試算表的標籤字典，就可以從這裡拿掉）
EXTRA_TAGS = {"動作": ["舞蹈"], "人物接觸": ["物件交換"]}
# 種族卡的時代限制：試算表的排除條件沒填時補上（例如古代、武俠、宮廷的場景不會抽到仿生人）
ORIGIN_EX = {"仿生人": ["古代", "近代", "武俠", "宮廷"]}
# 牌組本身的時代：情境卡沒標時代時補上，讓上面的時代限制也管得到
DECK_ERA = {"INK": "古代"}
ERAS = ["古代", "近代", "現代", "未來"]

def split(v):
    """「室內、雨、窗」→ ['室內','雨','窗']（頓號、逗號、空白都可以當分隔）"""
    if v is None: return []
    out = []
    for x in re.split(r"[、，,／/\s]+", str(v).strip()):
        if not x: continue
        if x in ALIASES:
            ALIASED.append("%s→%s" % (x, ALIASES[x])); x = ALIASES[x]
        if x not in out: out.append(x)
    return out

def text(v):
    return "" if v is None else str(v).strip()

# ---------- 讀試算表 ----------
def read_book(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    def rows(name):
        if name not in wb.sheetnames: return []
        it = wb[name].iter_rows(values_only=True)
        head = [text(h) for h in next(it, [])]
        out = []
        for i, r in enumerate(it, start=2):
            d = {h: r[j] if j < len(r) else None for j, h in enumerate(head) if h}
            if any(text(v) for v in d.values()):
                d["_where"] = "%s／%s 第 %d 列" % (pathlib.Path(path).name, name, i)
                out.append(d)
        return out
    return {n: rows(n) for n in ("標籤字典", "牌組", "情境卡", "一般卡", "隱藏卡")}

def date(v):
    if v in (None, ""): return ""
    if isinstance(v, (datetime.date, datetime.datetime)): return v.strftime("%Y-%m-%d")
    return text(v).replace("/", "-")

def import_books(paths):
    tags, decks, cards, secrets = {}, {}, {}, {}
    for p in paths:
        b = read_book(p)
        for r in b["標籤字典"]:
            group = text(r.get("分類"))
            if group:
                have = tags.setdefault(group, [])
                for t in split(r.get("標籤（用頓號隔開，可以一直加）") or r.get("標籤")):
                    if t not in have: have.append(t)
        for r in b["牌組"]:
            code = text(r.get("代號")).upper()
            if not code: continue
            decks[code] = {"code": code, "name": text(r.get("名稱")), "en": text(r.get("英文")),
                           "line": text(r.get("一句話")), "color": text(r.get("卡背色")),
                           "from": date(r.get("限定開始日")), "to": date(r.get("限定結束日")),
                           "mix": code == "FREE", "_where": r["_where"]}
        def common(r, cat):
            c = {"id": text(r.get("編號")), "deck": text(r.get("牌組")).upper(), "cat": cat,
                 "modes": [MODES.get(m, "?" + m) for m in split(r.get("模式"))],
                 "tags": split(r.get("提供標籤")), "all": split(r.get("相容條件（全部符合）")),
                 "any": split(r.get("相容條件（任一符合）")), "ex": split(r.get("排除條件")),
                 "_where": r["_where"]}
            return c
        for r in b["情境卡"]:
            c = common(r, "situation")
            c.update(name=text(r.get("名稱")), text=text(r.get("文學描述（中）")), prompt=text(r.get("製圖指令（中）")),
                     nameEn=text(r.get("名稱（英）")), textEn=text(r.get("文學描述（英）")), promptEn=text(r.get("製圖指令（英）")),
                     fix={k: text(r.get(col)) for col, k in FIXED.items() if text(r.get(col))})
            era = DECK_ERA.get(c["deck"])
            if era and not set(c["tags"]) & set(ERAS) and era not in c["ex"]: c["tags"].append(era)
            if c["id"]: cards[c["id"]] = c
        for r in b["一般卡"]:
            cat = CATS.get(text(r.get("類別")), "?" + text(r.get("類別")))
            c = common(r, cat)
            c.update(text=text(r.get("卡片文字（中）")), prompt=text(r.get("製圖指令（中）")),
                     textEn=text(r.get("卡片文字（英）")), promptEn=text(r.get("製圖指令（英）")))
            if cat == "origin" and not c["ex"]: c["ex"] = list(ORIGIN_EX.get(c["text"], []))
            if c["id"]: cards[c["id"]] = c
        for r in b["隱藏卡"]:
            c = {"id": text(r.get("編號")), "cat": "secret", "name": text(r.get("名稱")),
                 "text": text(r.get("文學描述（中）")), "prompt": text(r.get("製圖指令（中）")),
                 "nameEn": text(r.get("名稱（英）")), "textEn": text(r.get("文學描述（英）")), "promptEn": text(r.get("製圖指令（英）")),
                 "modes": [MODES.get(m, "?" + m) for m in split(r.get("模式"))], "tags": split(r.get("提供標籤")),
                 "_where": r["_where"]}
            if c["id"]: secrets[c["id"]] = c
    for g, extra in EXTRA_TAGS.items():
        have = tags.setdefault(g, [])
        for t in extra:
            if t not in have: have.append(t)
    # 只放種族卡的牌組（ORIGIN）是附加牌組：不出現在牌組選單，由「種族 AU」開關使用
    for code, d in decks.items():
        mine = [c for c in cards.values() if c["deck"] == code]
        d["addon"] = bool(mine) and all(c["cat"] == "origin" for c in mine)
    return tags, decks, list(cards.values()), list(secrets.values())

# ---------- 檢查（試算表匯入和 check 共用） ----------
def validate(tags, decks, cards, secrets):
    errs, warns = [], []
    known = {t for g in tags.values() for t in g}
    where = lambda c: c.get("_where") or c.get("id")
    for d in decks.values():
        for k in ("from", "to"):
            if d[k] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d[k]):
                errs.append("%s：牌組 %s 的日期「%s」請寫成 2026-12-01" % (where(d), d["code"], d[k]))
        if d["color"] and not re.fullmatch(r"#[0-9A-Fa-f]{6}", d["color"]):
            errs.append("%s：牌組 %s 的卡背色「%s」請寫成 #RRGGBB" % (where(d), d["code"], d["color"]))
    seen = {}
    for c in cards + secrets:
        w = where(c)
        if c["id"] in seen: errs.append("%s：編號 %s 重複了（另一張在 %s）" % (w, c["id"], seen[c["id"]]))
        seen[c["id"]] = w
        if not c["text"]: errs.append("%s：%s 沒有卡片文字" % (w, c["id"]))
        for m in c["modes"]:
            if m.startswith("?"): errs.append("%s：%s 的模式「%s」只能是 獨幕、雙幕、群像" % (w, c["id"], m[1:]))
        for field, label in (("tags", "提供標籤"), ("all", "相容條件（全部符合）"), ("any", "相容條件（任一符合）"), ("ex", "排除條件")):
            for t in c.get(field, []):
                if t not in known: errs.append("%s：%s 的%s「%s」不在標籤字典裡" % (w, c["id"], label, t))
        if c["cat"] == "secret": continue
        if c["cat"].startswith("?"): errs.append("%s：%s 的類別「%s」不認得" % (w, c["id"], c["cat"][1:]))
        if c["deck"] != "ALL" and c["deck"] not in decks: errs.append("%s：%s 的牌組「%s」不在牌組頁" % (w, c["id"], c["deck"]))
        if c["deck"] in decks and decks[c["deck"]]["mix"]: errs.append("%s：%s 寫在 FREE，FREE 會自動混合所有牌組，不用寫卡" % (w, c["id"]))
        if c["cat"] == "situation" and not c.get("name"): warns.append("%s：情境卡 %s 沒有名稱" % (w, c["id"]))
        if set(c.get("tags", [])) & set(c.get("ex", [])): errs.append("%s：%s 的提供標籤和排除條件互相矛盾" % (w, c["id"]))
    return errs, warns

# ---------- 寫出網站資料 ----------
def clean(c):
    d = {k: v for k, v in c.items() if not k.startswith("_") and v not in ("", [], {}, None)}
    for k in ("mix", "addon"):
        if not c.get(k): d.pop(k, None)
    return d

def write_json(tags, decks, cards, secrets):
    OUT.mkdir(parents=True, exist_ok=True)
    groups = {}
    for c in cards: groups.setdefault(c["deck"], []).append(clean(c))
    deck_list = []
    for code, d in decks.items():
        dd = clean(d); dd["count"] = len(groups.get(code, []))
        deck_list.append(dd)
    meta = {"format": FORMAT, "generated": datetime.date.today().isoformat(),
            "tags": tags, "decks": deck_list, "files": sorted(groups), "shared": len(groups.get("ALL", []))}
    for old in OUT.glob("cards-*.json"):
        if old.stem[6:] not in groups: old.unlink()
    for code, lst in groups.items():
        (OUT / ("cards-%s.json" % code)).write_text(json.dumps(lst, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (OUT / "hidden.json").write_text(json.dumps([clean(s) for s in secrets], ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

def load_json():
    meta = json.loads((OUT / "meta.json").read_text(encoding="utf-8"))
    decks = {d["code"]: dict(d, mix=d.get("mix", False), addon=d.get("addon", False), **{k: d.get(k, "") for k in ("from", "to", "color")}) for d in meta["decks"]}
    cards = []
    for code in meta["files"]:
        for c in json.loads((OUT / ("cards-%s.json" % code)).read_text(encoding="utf-8")):
            cards.append({**{"modes": [], "tags": [], "all": [], "any": [], "ex": [], "text": ""}, **c})
    secrets = [{**{"modes": [], "tags": [], "text": ""}, **s} for s in json.loads((OUT / "hidden.json").read_text(encoding="utf-8"))]
    return meta["tags"], decks, cards, secrets

def summary(decks, cards, secrets):
    from collections import Counter
    n = Counter((c["deck"], c["cat"]) for c in cards)
    names = {v: k for k, v in CATS.items()}
    for code in ["ALL"] + list(decks):
        row = ["%s%d" % (names[k], n[(code, k)]) for k in CATS.values() if n[(code, k)]]
        if row: print("  %-6s %s" % (code, "、".join(row)))
    print("  隱藏卡 %d 張；共 %d 張" % (len(secrets), len(cards) + len(secrets)))

def report(errs, warns):
    for w in warns: print("提醒：" + w)
    for e in errs: print("錯誤：" + e)
    return 1 if errs else 0

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "import":
        tags, decks, cards, secrets = import_books(sys.argv[2:])
        errs, warns = validate(tags, decks, cards, secrets)
        if ALIASED:
            from collections import Counter
            warns.append("自動換成字典裡的標籤：" + "、".join("%s（%d 次）" % kv for kv in Counter(ALIASED).items()))
        if report(errs, warns):
            print("有 %d 個錯誤，沒有寫出資料。" % len(errs)); sys.exit(1)
        write_json(tags, decks, cards, secrets)
        print("已寫出 assets/frame/："); summary(decks, cards, secrets)
    elif cmd == "check":
        tags, decks, cards, secrets = load_json()
        errs, warns = validate(tags, decks, cards, secrets)
        code = report(errs, warns)
        print("偶然成像資料：%s" % ("有錯誤" if code else "檢查通過")); summary(decks, cards, secrets)
        sys.exit(code)
    else:
        print(__doc__); sys.exit(2)
