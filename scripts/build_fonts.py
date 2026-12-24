#!/usr/bin/env python3
"""岔頁的字型檔：把霞鶩文楷裁成頁面用得到的字，放在自己的網站上。

以前從 Google Fonts 抓，每一頁要下載二十幾到六十幾片；現在每一頁只抓「大家共用的一份」加「這一頁的一份」。
用的是同一版原始檔、同樣的功能，字形和字寬都一樣，只是拿掉用不到的字。

平常不用自己跑：scripts/build_seo.py 最後會叫它，推上 main 之後 GitHub Actions 也會做。要自己跑的話：
    pip install fonttools brotli
    python3 scripts/build_fonts.py             補上新的字（沒有新字就什麼都不做）
    python3 scripts/build_fonts.py --regroup   首頁和各分頁的字重新分組（新字累積太多時會自己做）

字型檔怎麼分：
  assets/fonts/core-*      每一頁都有的字（下面的 CORE，不會自己變，訪客抓一次就好）
  assets/fonts/p/*         每一則小咒語、每一篇故事自己的字
  assets/fonts/stories-*、frame-*、cards*  故事目錄、偶然成像、偶然成像的牌
  assets/fonts/其他        首頁、收藏室、小工具、申請單這幾頁的字，照「哪幾頁會用到」分組，看到那頁才會下載
  assets/fonts/spells-rest-*  收藏室往後翻才看到的咒語，按「再翻一頁」或篩選時才下載
  assets/fonts/latest-*    首頁的最新消息和最新小咒語
  assets/fonts/new-*       分組之後才加進來的新字。大檔案不動，訪客只要多抓這個小的
收不到的字（訪客自己打的、程式臨時組出來的）由 /font-fallback.js 去 Google Fonts 補。
字型是 SIL Open Font License 1.1，裁字後可以放在自己的網站，授權全文在 assets/fonts/OFL.txt。
"""
import collections, hashlib, html.parser, io, json, os, pathlib, re, sys, tempfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT, CSS = ROOT / "assets/fonts", ROOT / "assets/fonts.css"
FAMILY, WEIGHTS = "LXGW WenKai TC", (400, 700)
SOURCE = "https://raw.githubusercontent.com/google/fonts/main/ofl/lxgwwenkaitc/"
TTF = {400: "LXGWWenKaiTC-Regular.ttf", 700: "LXGWWenKaiTC-Bold.ttf"}
GOOGLE = "https://fonts.googleapis.com/css2?family=LXGW+WenKai+TC:wght@400;700&display=swap"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
MARK = re.compile(r"(<!-- FONTS -->\n).*?(<!-- /FONTS -->)", re.S)

# 每一頁都有的字：頁首、頁尾、按鈕、複製成功的提示，加上最常用的字。改了這裡，每一頁的字型檔都要重做
ASCII = "".join(map(chr, range(0x20, 0x7F))) + "\u00a0·×©–—‘’“”…←↗→♡"
CORE = {
    400: ASCII + "　、。「」《》！，／：？｜一上下不中主也了事互享人什他代以件住何作你來依便個們備內兩其出分到則前劇動協卻原去又及反取口只可吃同告和咒哪問喜嗎回在地場外"
         "多大天好如始子字完定室容實寫對小就己已常建式張很後得從心忘怎性情想意愛感慣憶應戀成我或戰手才把挑排接描提收故整數新方於日是時更最會有本果某格條樣機次歡正每氣沒活"
         "演為無然照版現理甚生用留當發的目直相看真知示程突立笑系紙細結統經緒繹習翻而聲能膩自至與色著藏行表被裡製複要見覺角訊記訴話詳認語說請讀讓資起越跟跳身返述這連進過"
         "道還邊那都配重錄開間閱關隨面頁頭風體麼點功動選文貼給私申單差失敗",
    700: ASCII + "！，？。、「」《》（）一不人你到可在天岔愛戀我是有沒的要頁麼",
}
# 程式畫出來、HTML 裡看不到的固定文字（作品卡片、按鈕、小工具示範、牌組名稱）
DRAWN = {
    "home": {400: "入口準備中另開新分頁，前往外部作品網站「」（）翻到這頁揭曉尚未分類失敗契↓", 700: "點此遊玩（另開新分頁，前往遊玩）契棲川市第七婚籍管理處愛的未完成式"},
    "tools": {400: "常平微眼笑閉", 700: "睡了"},
    "frame.html": {400: "", 700: "獨幕雙幕群像角色實驗種族之源"},
}
BOLD_TAGS = {"h1", "h2", "h3", "h4", "b", "strong", "th", "dt", "legend"}
BOLD_CLASSES = {"logo", "brand", "faq-q", "play", "nm", "ln", "name", "txt"}   # site.css、frame.css 裡寫粗體的
SKIP = {"script", "style", "template", "head", "title"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
CHUNKS, TOO_MANY_NEW = 8, 150


# ---------- 頁面上有哪些字 ----------
class Page(html.parser.HTMLParser):
    """一頁裡看得到的字，分一般和粗體；index.html 還要分是哪個分頁的（<div class="view" data-view="…">）。"""
    def __init__(self, noscript=False):
        super().__init__(convert_charrefs=True)
        self.skip = SKIP if noscript else SKIP | {"noscript"}
        self.stack = [("", False, False, "")]
        self.seen = collections.defaultdict(lambda: {w: set() for w in WEIGHTS})
        self.folded = set()   # 先收起來的（hidden、收藏室第二頁以後的 data-rest），點開才看得到

    def add(self, text):
        _, off, bold, view = self.stack[-1]
        if not off:
            self.seen[view][700 if bold else 400] |= set(text)
        elif off == "hidden":
            self.folded |= set(text)

    def handle_starttag(self, tag, attrs):
        a, (_, off, bold, view) = dict(attrs), self.stack[-1]
        off = "code" if tag in self.skip else off or ("hidden" if ("hidden" in a and "data-view" not in a) or "data-rest" in a else False)
        bold = bold or tag in BOLD_TAGS or bool(BOLD_CLASSES & set((a.get("class") or "").split()))
        self.stack.append((tag, off, bold, a.get("data-view") or view))
        self.add((a.get("placeholder") or "") + (a.get("value") or "" if tag == "input" else ""))
        if tag in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.add(data)


def look(rel, noscript=False):
    p = Page(noscript)
    p.feed((ROOT / rel).read_text(encoding="utf-8"))
    return p


def drawable(chars):
    """排版看不到的（換行、零寬）和表情符號不用收，本來就用系統的。"""
    return {c for c in chars if (c.isprintable() or c in "\u00a0\u3000") and not 0x1F000 <= ord(c) < 0x20000 and c not in "\u200d\ufe0f\ufeff"}


def words(value):
    """JSON 裡的所有文字"""
    return "".join(map(words, value.values() if isinstance(value, dict) else value)) if isinstance(value, (dict, list)) else str(value)


def code_text(rel):
    s = (ROOT / rel).read_text(encoding="utf-8")
    return re.sub(r"(^|[\s;{}(,])//[^\n]*", r"\1", re.sub(r"/\*.*?\*/", "", s, flags=re.S))


def site_text():
    """回傳 (各分頁一打開就看得到的字, 收藏室往後翻才看到的字, 首頁常換的那幾塊用到的字, 這幾頁可能出現的所有字)"""
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    data = {k: json.loads(re.search(r'<script type="application/json" id="data-%s">(.*?)</script>' % k, index, re.S)[1]) for k in ("worlds", "spells", "updates")}
    whole = look("index.html")
    page = whole.seen
    views = {v: {w: page[v][w] | page[""][w] for w in WEIGHTS} for v in ("home", "worlds", "spells", "tools", "order", "about", "lost")}
    worlds = [{k: x[k] for k in ("title", "en", "genres", "line", "status", "cta")} for x in data["worlds"]]
    views["home"][400] |= set(words(worlds[:4]) + words([s["tags"] for s in data["spells"]]))
    views["worlds"][400] |= set(words(worlds) + DRAWN["home"][400])
    for v in ("home", "worlds"):
        views[v][700] |= set("".join(x["title"] for x in worlds))
    views["worlds"][700] |= set(DRAWN["home"][700])
    for v in ("home", "tools"):
        for w in WEIGHTS:
            views[v][w] |= set(DRAWN[v][w])
    # 首頁：最近 6 筆消息、最新 4 則小咒語
    news = sorted(data["updates"], key=lambda u: u["date"], reverse=True)[:6]
    newest = sorted(data["spells"], key=lambda s: s.get("created") or "", reverse=True)[:4]
    latest = words([[u.get("kind"), u.get("title"), u.get("note")] for u in news] + [[s["title"], s["intro"]] for s in newest])
    spells = [[s["title"], s["intro"], s["tags"], [p.get("label", "") for p in s.get("parts") or []]] for s in data["spells"]]
    every = set(words([data["worlds"], data["updates"], spells]) + code_text("assets/site.js") + code_text("assets/frame.js"))
    every |= whole.folded.union(*(v[w] for x in (page, views) for v in x.values() for w in WEIGHTS))
    later = {400: words([[s["intro"], s["tags"], [p.get("label", "") for p in s.get("parts") or []]] for s in data["spells"]]), 700: words([s["title"] for s in data["spells"]])}
    return {v: {w: drawable(s) for w, s in x.items()} for v, x in views.items()}, {w: drawable(s) for w, s in later.items()}, drawable(latest), drawable(every)


def own_text(rel):
    """小咒語、故事：頁面上的字。故事目錄和偶然成像的畫面是程式畫的，把程式裡的字也算進去。"""
    parts = look(rel, noscript="/" not in rel).seen.values()
    seen = {w: set().union(*(v[w] for v in parts)) for w in WEIGHTS}
    if rel == "stories.html":
        seen[400] |= set(re.sub(r'"?(?:content|cover)"?:\s*"(?:\\.|[^"\\])*"', "", code_text(rel)))   # 不含故事全文，全文在各篇自己的頁面
    if rel == "frame.html":
        seen[400] |= set(code_text("assets/frame.js") + words(json.loads((ROOT / "assets/frame/meta.json").read_text(encoding="utf-8"))["tags"]))
        seen[700] |= set(DRAWN[rel][700])
    return {w: drawable(s) for w, s in seen.items()}


def card_text():
    """偶然成像的牌：{字重: 每個字出現幾次}。有名字的牌名字是粗體，沒名字的牌整句是粗體，其他是一般。"""
    out = {w: collections.Counter() for w in WEIGHTS}
    for p in sorted((ROOT / "assets/frame").glob("*.json")):
        cards = json.loads(p.read_text(encoding="utf-8"))
        for c in cards if isinstance(cards, list) else []:
            name, text, prompt = c.get("name") or "", c.get("text") or "", c.get("prompt") or ""
            out[700].update(name + text if not name or c.get("cat") == "origin" else name)
            out[400].update((text if name else "") + prompt)
    return {w: collections.Counter({k: n for k, n in c.items() if k in drawable(c)}) for w, c in out.items()}


def group(views, later, every):
    """照「哪幾頁會用到」分組，每個字只放一組。"""
    out = {}
    for w in WEIGHTS:
        home, spells = views["home"][w], views["spells"][w]
        others = set().union(*(views[v][w] for v in ("worlds", "tools", "order", "about", "lost")))
        plan = [("core", set(CORE[w])), ("home-spells", home & spells), ("spells-tools", spells & others), ("spells", spells), ("home", home), ("tools", others), ("spells-rest", later[w])]
        plan += [("more%d" % (i + 1), {c for c in every if ord(c) % CHUNKS == i}) for i in range(CHUNKS)]   # 照字碼分：加一個字只會動到一個檔
        used = set()
        for name, chars in plan:
            out[name, w] = chars - used
            used |= chars
    return out


# ---------- 裁字 ----------
def download(url):
    cache = pathlib.Path(os.environ.get("FONT_CACHE") or os.path.join(tempfile.gettempdir(), "font-cache"))
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (url.rsplit("/", 1)[-1] if url.endswith((".ttf", ".txt")) else hashlib.sha1(url.encode()).hexdigest())
    if not path.exists():
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=180) as r:
            path.write_bytes(r.read())
    return path


def parse_range(text):
    out = set()
    for part in filter(None, text.split(",")):
        a, _, b = part.strip()[2:].partition("-")
        out |= set(map(chr, range(int(a, 16), int(b or a, 16) + 1)))
    return out


def as_range(chars):
    out = []
    for c in sorted(map(ord, chars)):
        if out and c == out[-1][1] + 1:
            out[-1][1] = c
        else:
            out.append([c, c])
    return ",".join("U+%x" % a if a == b else "U+%x-%x" % (a, b) for a, b in out)


_google = None

def served(weight):
    """Google Fonts 會送、字型裡也有的字：跟以前一樣，其他的（少數符號）用系統字型"""
    global _google
    from fontTools.ttLib import TTFont
    if _google is None:
        css = download(GOOGLE).read_text(encoding="utf-8")
        allowed = set().union(*map(parse_range, re.findall(r"unicode-range:\s*([^;]+);", css)))
        _google = {w: allowed & set(map(chr, TTFont(download(SOURCE + TTF[w]), lazy=True).getBestCmap())) for w in WEIGHTS}
    return _google[weight]


def cut(weight, chars):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    font = TTFont(download(SOURCE + TTF[weight]), lazy=True, recalcTimestamp=False)   # 不更新日期：同樣的字做出來的檔案才會一樣
    o = subset.Options()
    o.layout_features, o.name_IDs, o.hinting = ["calt", "frac", "vert"], [0, 1, 2, 3, 4, 5, 6, 13, 14], True
    o.drop_tables += ["DSIG", "meta"]
    s = subset.Subsetter(o)
    s.populate(unicodes=[ord(c) for c in chars])
    s.subset(font)
    font.flavor = "woff2"
    b = io.BytesIO()
    font.save(b)
    return b.getvalue()


class Shelf:
    """字型檔的架子：檔名後面那串是「這個檔有哪些字」算出來的，字沒變就沿用，不用重做。"""
    def __init__(self, missing):
        self.missing, self.kept, self.made = missing, set(), []   # missing：字型裡沒有的字，記下來就不用每次再找

    def put(self, name, weight, chars):
        chars = chars - self.missing
        path = self.path(name, weight, chars)
        if chars and not path.exists():
            lost = chars - served(weight)
            self.missing |= lost
            chars -= lost
            path = self.path(name, weight, chars)
            if chars and not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(cut(weight, chars))
                self.made.append(path)
        if not chars:
            return None
        self.kept.add(path)
        return path.relative_to(ROOT).as_posix(), chars

    def path(self, name, weight, chars):
        return OUT / ("%s-%d.%s.woff2" % (name, weight, hashlib.sha256(("%d:" % weight + "".join(sorted(chars))).encode()).hexdigest()[:8]))


def rule(weight, src, chars):
    return '@font-face{font-family:"%s";font-style:normal;font-weight:%d;font-display:swap;src:url(%s) format("woff2");unicode-range:%s}' % (FAMILY, weight, src, as_range(chars))


# ---------- 主程式 ----------
def main(regroup=False):
    OUT.mkdir(parents=True, exist_ok=True)
    views, later, latest, every = site_text()
    old, missing = {}, set()
    if CSS.exists() and not regroup:
        css = CSS.read_text(encoding="utf-8")
        missing = set(re.search(r"沒有的字：(\S*)", css)[1])
        old = {(n, int(w)): parse_range(r) for n, w, r in re.findall(r"url\(fonts/([a-z0-9-]+)-(\d+)\.[0-9a-f]+\.woff2\)[^}]*unicode-range:([^}]+)", css) if n != "new"}
    new = {w: every - missing - set().union(set(), *(c for (n, x), c in old.items() if x == w)) for w in WEIGHTS}
    if any(old.get(("core", w)) != set(CORE[w]) - missing for w in WEIGHTS) or max(map(len, new.values())) > TOO_MANY_NEW:
        groups = group(views, later, every)
    else:
        groups = {**old, **{("new", w): c for w, c in new.items()}}
    shelf = Shelf(missing)
    files = {k: shelf.put(k[0], k[1], c) for k, c in groups.items()}
    core = {w: files["core", w][1] for w in WEIGHTS}

    # 首頁常換的那幾塊自己一個檔，不然為了幾個字要把整份小咒語清單的字都抓下來
    own = {"index.html": [(400, f) for f in [shelf.put("latest", 400, latest - set().union(*(groups[k, 400] for k in ("core", "home-spells", "home"))))] if f]}
    # 每則小咒語、每篇故事、故事目錄、偶然成像：自己的字一個檔
    for rel in ["stories.html", "frame.html"] + sorted(p.relative_to(ROOT).as_posix() for d in ("spells", "stories") for p in (ROOT / d).glob("*.html")):
        seen, name = own_text(rel), ("p/" if "/" in rel else "") + rel[:-5].replace("/", "-")
        own[rel] = [(w, f) for w in WEIGHTS for f in [shelf.put(name, w, seen[w] - core[w])] if f]
    # 偶然成像的牌：常出現的字排前面，選了牌組才會下載（assets/frame.js 會先在背景抓）
    for w, count in card_text().items():
        used = core[w].union(*(f[1] for x, f in own["frame.html"] if x == w))
        chars = [c for c, _ in sorted(count.items(), key=lambda x: (-x[1], x[0])) if c not in used]
        own["frame.html"] += [(w, f) for i in range(0, len(chars), 420) for f in [shelf.put("cards%d" % (i // 420 + 1), w, set(chars[i:i + 420]))] if f]

    rules = [rule(w, f[0].removeprefix("assets/"), f[1]) for (n, w), f in files.items() if f]
    css = "/* scripts/build_fonts.py 產生的，不要手改。字型裡沒有的字：%s */\n%s\n" % ("".join(sorted(shelf.missing)), "\n".join(rules))
    if not CSS.exists() or CSS.read_text(encoding="utf-8") != css:
        CSS.write_text(css, encoding="utf-8")
    link = '<link rel="stylesheet" href="assets/fonts.css?v=%s">\n' % hashlib.sha256(css.encode()).hexdigest()[:10]
    preload = lambda src: '<link rel="preload" href="%s" as="font" type="font/woff2" crossorigin>\n' % src
    for rel in ["worlds.html", "spells.html", "tools.html", "order.html", "about.html", *own]:
        page, mine = (ROOT / rel).read_text(encoding="utf-8"), own.get(rel, [])
        soon = [files["core", 400]] + ([files["home-spells", 400]] if rel in ("index.html", "spells.html") else [f for w, f in mine[:1] if w == 400])
        block = "".join(preload(f[0]) for f in soon) + link
        if mine:   # 自己的字寫在樣式表後面：兩邊都有的字，用自己這一份
            block += "<style>\n%s\n</style>\n" % "\n".join(rule(w, *f) for w, f in mine)
        text, n = MARK.subn(lambda m: m[1] + block + m[2], page, count=1)
        assert n == 1, "%s 沒有 <!-- FONTS --> 標記" % rel
        if text != page:
            (ROOT / rel).write_text(text, encoding="utf-8")

    for p in list(OUT.rglob("*.woff2")):
        if p not in shelf.kept:
            p.unlink()
    if not (OUT / "OFL.txt").exists():
        (OUT / "OFL.txt").write_bytes(download(SOURCE + "OFL.txt").read_bytes())
    total = sum(p.stat().st_size for p in shelf.kept)
    print("字型檔 %d 個，共 %.0f KB；這次新做 %d 個" % (len(shelf.kept), total / 1024, len(shelf.made)))


if __name__ == "__main__":
    main("--regroup" in sys.argv)
