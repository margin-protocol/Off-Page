#!/usr/bin/env python3
"""岔頁的 SEO／AEO 產生器。

要改什麼，就改哪個檔案：
  改樣式（顏色、字體、版面）→ assets/site.css
  改程式（按鈕、篩選、切換分頁、申請單計算）→ assets/site.js
  改內容（咒語、作品、公告、頁面上的文字）→ index.html
  改常見問題 → 這支腳本裡的 FAQ

index.html 仍是唯一的內容原稿（首頁＋所有資料）；樣式和程式抽成兩個共用檔，
所有頁面都連到同一份，瀏覽器看過一次就會記住，不用每頁重新下載。

這支腳本會：
  1. 更新 index.html 裡自動產生的區塊（結構化資料、常見問題、小咒語清單、noscript）
  2. 依 assets/site.css、assets/site.js 的內容算出版本號，寫進網址的 ?v=…，
     檔案一改，版本號就跟著變，瀏覽器才會抓新的（不用手動改）
  3. 從 index.html 複製出各分頁：worlds.html、spells.html、tools.html、order.html、about.html
  4. 每則公開的小咒語產生一頁：spells/<id>.html（只放這一則咒語和共用的頁首頁尾，不再複製整個網站）
  4b. stories.html 補上結構化資料和 noscript 故事目錄（故事照舊直接改 stories.html）
  4c. 每篇角色故事產生一頁：stories/<角色 id>-<第幾篇>.html（舊的 stories.html#/volume/… 連結會自動轉過去）
  4d. 新的字補進字型檔（scripts/build_fonts.py；沒裝 fonttools 就先跳過，推上 GitHub 之後會補）
  5. 產生 sitemap.xml 和 llms.txt
     日期用「這個檔案最後一次真的有變動」的 git 提交日期：內容沒變就沿用，不會每跑一次就變成今天

改完之後，在 repo 根目錄執行：
    python3 scripts/build_seo.py
（推到 GitHub 後，GitHub Actions 也會自動幫你跑。）
"""
import json, re, html, datetime, pathlib, shutil, hashlib, subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = "https://margin-protocol.github.io/Off-Page/"
TODAY = datetime.date.today().isoformat()
esc = lambda s: html.escape(str(s), quote=True)
jsesc = lambda s: esc(s).replace("&#x27;", "&#39;")   # 跟網頁裡 JS 的 esc() 輸出一致

src = (ROOT / "index.html").read_text(encoding="utf-8")

# ---------- 日期：用 git 紀錄，而不是每次都蓋今天 ----------
def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except Exception:
        return None

def git_date(rel):
    """這個檔案最後一次提交的日期（YYYY-MM-DD）；沒有 git 紀錄就回傳 None。"""
    out = git("log", "-1", "--format=%cs", "--", rel)
    return out.strip() if out and out.strip() else None

LASTMOD = {}   # 產生出來的檔案 → 內容最後一次變動的日期
# 每一頁的字型區塊是 build_fonts.py 寫的（每頁不一樣），重新產生頁面時原樣留著，也不算內容有變
FONTS = re.compile(r"<!-- FONTS -->.*?<!-- /FONTS -->", re.S)
OLD_FONTS = {p.relative_to(ROOT).as_posix(): m.group(0) for d in (".", "spells", "stories") for p in (ROOT / d).glob("*.html")
             for m in [FONTS.search(p.read_text(encoding="utf-8"))] if m}

def lastmod_for(rel, text, normalize=lambda t: t):
    """新內容跟上一次提交的一樣，就沿用那次提交的日期；有變（或還沒提交過）才算今天。"""
    old = git("show", "HEAD:" + rel)
    if old is not None and normalize(FONTS.sub("", old)) == normalize(FONTS.sub("", text)):
        return git_date(rel) or TODAY
    return TODAY

def write(rel, text, normalize=lambda t: t):
    if rel in OLD_FONTS:
        text = FONTS.sub(lambda m: OLD_FONTS[rel], text, count=1)
    LASTMOD[rel] = lastmod_for(rel, text, normalize)
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

def data(i):
    m = re.search(r'<script type="application/json" id="data-%s">(.*?)</script>' % i, src, re.S)
    return json.loads(m.group(1))

worlds = data("worlds")
spells = [s for s in data("spells") if s.get("public", True)]
spell_url = lambda s: BASE + "spells/%s.html" % s["id"]
no = lambda s: "NO. %03d" % (spells.index(s) + 1)
fmt = lambda d: (d or "").replace("-", ".")

# 常見問題：(分組, 問題, 答案)。答案可以用 <a href="tools.html">連結</a> 或 <b>粗體</b>。
# 分組 "site" 顯示在「關於」頁，"order" 顯示在「戀人入住申請所」頁；也會進結構化資料和 llms.txt。
THREADS = '<a href="https://www.threads.com/@xiaxia_7575" target="_blank" rel="noopener">Threads @xiaxia_7575</a>'
FAQ = [
 ("site", "岔頁 OFF PAGE 是什麼？",
  "岔頁是 MARGIN PROTOCOL 的創作收藏室。這裡收錄原創互動敘事世界觀<b>《NULL》《棲川市》《第七婚籍管理處》《愛的未完成式》</b>、<a href=\"./stories.html\">角色故事</a>、<a href=\"spells.html\">小咒語收藏室</a>，以及<a href=\"tools.html\">小工具</a>：讓角色住進 iPhone 主畫面的小工具，和讓角色陪你記住生活小事的手帳 APP<a href=\"tools.html#little-days\">《上次什麼時候？》</a>。"),
 ("site", "小咒語是什麼？怎麼用？",
  "小咒語是寫給 AI 角色扮演用的情境提示，每一則都設定一個會讓故事轉向的狀況。到<a href=\"spells.html\">小咒語收藏室</a>挑一則、按複製，貼進你和角色的對話裡就能用；連載型的咒語可以一回一回分開複製。"),
 ("site", "角色故事在哪裡看？",
  "在<a href=\"./stories.html\">角色故事館</a>。目前有《棲川市》與《NULL》兩本刊物，翻開刊物、選一個角色，就能讀到他們各自的故事。"),
 ("site", "可以自己做角色主畫面小工具嗎？要花錢嗎？",
  "可以。<a href=\"tools.html\">小工具頁</a>有一步一步的教學和可以直接複製的指令，用自己的 Claude 帳號請 Claude 幫你做，不用寫程式，也不用申請 API 金鑰。如果只要小工具、不需要和她聊天，用事先寫好的台詞就能<b>完全免費</b>。"),
 ("site", "Android 可以用嗎？",
  "角色主畫面小工具目前只支援 iPhone，因為它是用 Scriptable 做的，而 Scriptable 沒有 Android 版。<a href=\"tools.html#little-days\">《上次什麼時候？》</a>則是網頁 APP，iPhone 和 Android 都能用。"),
 ("site", "《上次什麼時候？》是什麼？要錢嗎？",
  "<a href=\"tools.html#little-days\">《上次什麼時候？》</a>是一個<b>免費</b>的生活提醒手帳 APP，不用註冊。記下上次換貓砂、洗床單、換牙刷是什麼時候，它會自動算好下一次；也可以上傳自己的角色或 OC，讓角色提醒你、留便條紙給你。打開網址後加到手機主畫面就能使用，台詞可以自己寫，也能複製 APP 準備好的指令，請 AI 用角色的口吻幫你寫。"),
 ("site", "《上次什麼時候？》的資料存在哪裡？",
  "全部只存在你自己的手機裡，不會上傳你的紀錄和角色圖片，也不需要帳號。也因為這樣，換手機或清除瀏覽器資料前，請先在 APP 的「設定與備份」匯出備份。"),
 ("site", "偶然成像 FRAME / SHUFFLE 是什麼？",
  "<a href=\"frame.html\">偶然成像</a>是一個<b>免費</b>的視覺敘事抽卡工具。填好角色、選一套主題牌組，就會抽出情境、關係、姿態、場景、鏡頭與光影，組成一段可以直接複製到生圖平台的中英文指令；可以鎖定喜歡的卡、單張重抽，也能先指定關係和種族 AU。角色資料只存在你自己的瀏覽器。"),
 ("order", "委託費用是多少？",
  "基本入住費 <b>NT$300</b>：固定模板客製化，含角色名稱、對你的稱呼、重要日期、配色，以及完整 Scriptable JS 檔與圖文安裝教學。另外可以加購完整台詞包（+NT$400–600）、進階互動功能包（+NT$300）、Q 版角色素材（6 張 +NT$300、12 張 +NT$500）等項目。"),
 ("order", "多久可以拿到？怎麼付款？",
  "資料齊全後，基本方案 <b>7 個工作天</b>，有加購為 10–14 個工作天；急件加收 50%。付款方式為 LINE Pay 或銀行轉帳，全額預付，NT$1,000 以上可以先付五成。每月限 10 位。"),
 ("order", "可以委託真人，或是別人家的角色嗎？",
  "只接角色，<b>不接真人</b>（包含真人照片與以真人為原型的改畫）。原創或二創角色都可以；如果是別人家的角色，請先取得親媽同意，並確認對方可以接受的二創範圍。"),
 ("order", "我沒有角色圖，或想用繪師畫的圖可以嗎？",
  "沒有圖可以加購 Q 版角色素材（AI 生成，我會整理去背、統一大小與位置）。想用繪師的圖也歡迎，請先跟繪師確認圖可以交給第三方裁切、去背、放進小工具，最好請繪師提供去背 PNG。"),
 ("order", "小工具裡可以跟角色聊天嗎？",
  "觸摸互動和預設台詞不需要 AI。想和角色自由聊天，需要自己準備聊天頁（例如用自己的 Claude 帳號做一個），我再幫你把小工具的聊天入口連過去。點聊天按鈕會開啟那個頁面，不是在小工具裡直接對話。"),
 ("order", "裝好之後出問題怎麼辦？",
  "交付後 7 天內，可重現的程式錯誤免費修。不過本服務不提供遠端操作、一對一安裝指導或手機設定協助，安裝需要依照教學自己完成。"),
 ("order", "要怎麼委託？",
  "在下面填好入住申請單，再到 " + THREADS + " 私訊給我。我確認內容、回覆報價，付款後開始排單；完成後先給你預覽截圖，確認後交付 JS 檔、素材與安裝教學。"),
]
plain = lambda h: html.unescape(re.sub(r"<[^>]+>", "", h))

WORLD_DESC = {w["id"]: "、".join(w["genres"]) + "。" + w["line"] for w in worlds}

# ---------- 各分頁的標題與描述（標題要跟 index.html 裡 router 的 TITLES 一致） ----------
PAGES = {
 "home":   ("",            "岔頁 OFF PAGE｜原創互動敘事、角色故事與小咒語",
            "岔頁 OFF PAGE 是 MARGIN PROTOCOL 的創作入口：原創互動敘事世界觀《NULL》《棲川市》《第七婚籍管理處》《愛的未完成式》、角色故事、可直接複製的 AI 角色扮演小咒語，以及 iPhone Scriptable 角色主畫面小工具教學與客製委託。"),
 "worlds": ("worlds.html", "世界觀收藏｜岔頁 OFF PAGE",
            "岔頁的原創互動敘事世界觀：" + "、".join("%s《%s》" % (w["genres"][0], w["title"]) for w in worlds) + "。每個世界都有自己的入口。"),
 "spells": ("spells.html", "小咒語收藏室｜岔頁 OFF PAGE",
            "小咒語收藏室：%d 則可以直接複製、貼給角色的 AI 角色扮演情境提示，依戀愛日常、吃醋與曖昧、衝突與和解等標籤分類，也能隨機抽一則。" % len(spells)),
 "tools":  ("tools.html",  "小工具｜角色主畫面小工具・上次什麼時候？｜岔頁 OFF PAGE",
            "岔頁的小工具：讓角色住進 iPhone 主畫面的 Scriptable 小工具（介紹與自製教學，範例角色聞止水），以及生活提醒手帳 APP《上次什麼時候？》——記住換貓砂、洗床單這些小事，讓你的角色陪你一起記。"),
 "order":  ("order.html",  "戀人入住申請所｜岔頁 OFF PAGE",
            "岔頁｜戀人入住申請所：iPhone Scriptable 角色主畫面小工具客製委託。基本入住費 NT$300 起，12 組配色可選，可加購台詞包與 Q 版素材；只接角色，不接真人。"),
 "about":  ("about.html",  "關於岔頁｜岔頁 OFF PAGE",
            "關於岔頁：寫角色、建立世界、設計互動敘事的創作收藏室。岔頁 OFF PAGE 的常見問題也在這裡。"),
}

# ---------- 結構化資料 ----------
AUTHOR = {"@id": BASE + "#margin-protocol"}
PERSON = {"@type": "Organization", "@id": BASE + "#margin-protocol", "name": "MARGIN PROTOCOL", "alternateName": "頁邊協定", "url": "https://margin-protocol.github.io/studio/",
          "description": "獨立創作工作室：文學、互動敘事、創意程式與數位作品。",
          "sameAs": ["https://www.threads.com/@xiaxia_7575", "https://github.com/margin-protocol"]}
WEBSITE = {"@type": "WebSite", "@id": BASE + "#website", "url": BASE, "name": "岔頁 OFF PAGE",
           "alternateName": ["岔頁", "OFF PAGE"], "inLanguage": "zh-Hant",
           "description": "原創互動敘事作品入口、角色故事與小咒語收藏室。", "publisher": AUTHOR}

def faq_ld(group):
    return {"@type": "FAQPage", "inLanguage": "zh-Hant",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
                           for g, q, a in FAQ if g == group]}

def crumbs(*items):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(items, 1)]}

def world_parts():
    return [{"@type": "CreativeWork", "name": w["title"], "alternateName": w["en"], "url": w["url"], "genre": w["genres"],
             "description": w["line"], "inLanguage": "zh-Hant", "author": AUTHOR} for w in worlds]

def page_ld(key):
    path, title, desc = PAGES[key]
    url = BASE + path
    def web(t="WebPage", **kw):
        d = {"@type": t, "@id": url + "#page", "url": url, "name": title, "description": desc,
             "inLanguage": "zh-Hant", "isPartOf": {"@id": BASE + "#website"}}
        d.update(kw)
        return d
    home = ("岔頁 OFF PAGE", BASE)
    if key == "home":
        return [WEBSITE, PERSON, web("CollectionPage", about=AUTHOR, dateModified=HOME_DATE,
                                     primaryImageOfPage=BASE + "images/og.jpg", hasPart=world_parts())]
    if key == "worlds":
        return [web("CollectionPage", hasPart=world_parts()), crumbs(home, ("世界觀收藏", url))]
    if key == "spells":
        return [web("CollectionPage", mainEntity={"@type": "ItemList", "numberOfItems": len(spells), "itemListElement": [
                    {"@type": "ListItem", "position": i, "url": spell_url(s), "name": s["title"]} for i, s in enumerate(spells, 1)]}),
                crumbs(home, ("小咒語收藏室", url))]
    if key == "tools":
        app = {"@type": "WebApplication", "@id": url + "#little-days", "name": "上次什麼時候？",
               "alternateName": "Little Days", "url": "https://little-days-793.pages.dev/", "applicationCategory": "LifestyleApplication",
               "operatingSystem": "iOS, Android, Web", "inLanguage": "zh-Hant", "isAccessibleForFree": True,
               "offers": {"@type": "Offer", "price": "0", "priceCurrency": "TWD"},
               "image": BASE + "assets/little-days/cover.webp", "author": {"@id": PERSON["@id"]},
               "description": "生活提醒手帳 APP：記錄上次完成某件事的日期並自動算出下一次，可上傳自己的角色當陪伴者、收到便條紙，有小房間、庫存提醒與月度回顧。資料只存在使用者的手機。"}
        widget = {"@type": "CreativeWork", "@id": url + "#tool-widget", "name": "角色主畫面小工具",
                  "about": "iPhone Scriptable 角色主畫面小工具", "url": url + "#tool-widget", "author": {"@id": PERSON["@id"]}}
        return [web(hasPart=[{"@id": widget["@id"]}, {"@id": app["@id"]}]), widget, app, crumbs(home, ("小工具", url))]
    if key == "order":
        return [web(), {"@type": "Service", "@id": url + "#service", "name": "岔頁｜戀人入住申請所",
                        "serviceType": "iPhone Scriptable 角色主畫面小工具客製化", "url": url, "provider": PERSON,
                        "description": "把喜歡的角色做成 iPhone 主畫面小工具：含客製化 Scriptable JS 檔與圖文安裝教學。只接角色，不接真人。",
                        "offers": {"@type": "Offer", "price": "300", "priceCurrency": "TWD", "name": "基本入住費・固定模板客製化", "url": url}},
                faq_ld("order"), crumbs(home, ("小工具", BASE + "tools.html"), ("戀人入住申請所", url))]
    if key == "about":
        return [web("ProfilePage", mainEntity=PERSON), faq_ld("site"), crumbs(home, ("關於岔頁", url))]

def spell_ld(s):
    url = spell_url(s)
    return [{"@type": "CreativeWork", "@id": url + "#spell", "url": url, "name": s["title"], "headline": s["title"],
             "description": s["intro"], "keywords": "、".join(s["tags"] + s.get("keywords", [])), "genre": "AI 角色扮演情境提示",
             "inLanguage": "zh-Hant", "dateCreated": s.get("created"), "dateModified": s.get("updated") or s.get("created"),
             "author": PERSON, "image": BASE + "images/og.jpg",
             "isPartOf": {"@type": "CollectionPage", "name": "小咒語收藏室", "url": BASE + "spells.html"}},
            crumbs(("岔頁 OFF PAGE", BASE), ("小咒語收藏室", BASE + "spells.html"), (s["title"], url))]

def ld_block(graph):
    j = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return '<!-- SEO:LD:START -->\n<script type="application/ld+json">\n%s\n</script>\n<!-- SEO:LD:END -->' % j

# ---------- 預先寫進 HTML 的內容（不跑 JavaScript 也看得到） ----------
def tags_html(s):
    return "".join('<span class="tag">%s</span>' % jsesc(t) for t in s["tags"]) + \
           ('<span class="tag">共 %d 回</span>' % len(s["parts"]) if s.get("parts") else "")

def sample_html(s):
    return '<span class="sample">範例</span>' if s.get("sample") else ""

# 收藏室的目錄：一行一則，一個跨頁 24 則（桌機左欄讀完讀右欄）。跟 assets/site.js 的 rowHtml、leafHtml 是同一套標記，兩邊要一起改。
# 第二個跨頁開始標 data-rest：程式一開就會把它們收起來、按「再翻一頁」才攤開，所以 site.css 先藏好，瀏覽器才不會為了等一下就不見的字先下載字型。
PER_PAGE = 24
SITEM = """
        <a class="sitem" href="spells/%s.html">
          <span class="pg">%s</span>
          <h3>%s%s</h3>
          <p>%s</p>
          <span class="kinds">%s</span>
        </a>"""

def kinds(s):
    return "・".join([jsesc(t) for t in s["tags"]] + (["共 %d 回" % len(s["parts"])] if s.get("parts") else []))

def sgrid_html():
    leaves = [spells[i:i + PER_PAGE] for i in range(0, len(spells), PER_PAGE)]
    return "".join('\n      <div class="leaf"%s style="--rows:%d">%s\n      </div>' % (" data-rest" if i else "", (len(leaf) + 1) // 2, "".join(
        SITEM % (jsesc(s["id"]), no(s)[4:], jsesc(s["title"]), sample_html(s), jsesc(s["intro"]), kinds(s)) for s in leaf))
        for i, leaf in enumerate(leaves))

def faq_section(group, sid, title, lead):
    items = [(q, a) for g, q, a in FAQ if g == group]
    h = ['<!-- SEO:FAQ-%s:START -->' % group.upper(),
         '    <section class="wrap sec faq" aria-labelledby="%s">' % sid,
         '      <div class="sec-head"><span class="label">QUESTIONS</span><div><h2 id="%s">%s<em>FAQ</em></h2><p>%s</p></div></div>' % (sid, title, lead),
         '      <div class="faq-list">']
    for i, (q, a) in enumerate(items, 1):
        h += ['        <details class="faq-item"%s>' % (' open' if i == 1 else ''),
              '          <summary><span class="faq-no">Q.%02d</span><span class="faq-q">%s</span><span class="faq-ic" aria-hidden="true"></span></summary>' % (i, esc(q)),
              '          <div class="faq-a"><p>%s</p></div>' % a,
              '        </details>']
    h += ['      </div>', '    </section>', '<!-- SEO:FAQ-%s:END -->' % group.upper()]
    return "\n".join(h)

ns = ['<!-- SEO:NOSCRIPT:START -->', '<noscript>', '<section class="wrap sec">', '<h2>世界觀收藏</h2>', '<ul>']
for w in worlds:
    ns.append('<li><a href="%s">%s（%s）</a>：%s</li>' % (esc(w["url"]), esc(w["title"]), esc(w["en"]), esc(WORLD_DESC[w["id"]])))
ns += ['</ul>', '<h2>更多頁面</h2>', '<ul>',
       '<li><a href="spells.html">小咒語收藏室</a>：可以直接複製、貼給角色的 AI 角色扮演情境提示。</li>',
       '<li><a href="./stories.html">角色故事館</a>：《棲川市》與《NULL》的角色短篇。</li>',
       '<li><a href="tools.html">角色主畫面小工具</a>：讓角色住進 iPhone 主畫面的教學。</li>',
       '<li><a href="tools.html#little-days">上次什麼時候？</a>：生活提醒手帳 APP，讓角色陪你記住生活小事。</li>',
       '<li><a href="order.html">戀人入住申請所</a>：角色小工具客製委託。</li>',
       '<li><a href="about.html">關於岔頁</a>與常見問題。</li>',
       '</ul>', '</section>', '</noscript>', '<!-- SEO:NOSCRIPT:END -->']

def put(text, name, block, anchor):
    pat = re.compile(r'<!-- SEO:%s:START -->.*?<!-- SEO:%s:END -->' % (name, name), re.S)
    if pat.search(text):
        return pat.sub(lambda m: block, text)
    i = text.index(anchor)
    return text[:i] + block + "\n" + text[i:]

HOME_DATE = "@@DATE-MODIFIED@@"   # 先放佔位字，內容比對完再換成真正的日期
out = put(src, "LD", ld_block(page_ld("home")), "</head>")
out = put(out, "NOSCRIPT", "\n".join(ns), "</main>")
out = put(out, "FAQ-ORDER", faq_section("order", "h-faq-order", "委託常見問題", "還有其他想問的，歡迎直接到 Threads 私訊。"),
          '    <section class="wrap sec order" id="rs-form"')
out = put(out, "FAQ-SITE", faq_section("site", "h-faq-site", "常見問題", "第一次翻開岔頁？先從這裡開始。"),
          '  </div>\n\n  <!-- ===== 404 ===== -->')
out, n = re.subn(r'<div class="sgrid" id="sgrid">.*?</div><!-- /sgrid -->|<div class="sgrid" id="sgrid"></div>',
                 lambda m: '<div class="sgrid" id="sgrid">' + sgrid_html() + '\n      </div><!-- /sgrid -->', out, count=1, flags=re.S)
assert n == 1, "sgrid"
# 首頁最上面的公告橫幅：先寫進 HTML，畫面不會等程式跑完才往下推；訪客關掉過的那一則，在畫面出現前就收起來
top = max(data("updates"), key=lambda u: u["date"])
away = ' target="_blank" rel="noopener"' if re.match(r"https?:", top.get("link") or "") else ""
notice = '''<div class="annc" id="notice" role="status" data-id="%s">
      <a id="notice-link" href="%s"%s><span class="nt-tag">NEW <time id="notice-date">%s</time></span><span class="nt-ttl" id="notice-title">%s</span><span class="nt-go">看看 →</span></a>
      <button type="button" id="notice-close" aria-label="關閉這則公告">×</button>
      <script>try{const n=document.getElementById('notice');n.hidden=localStorage.getItem('offpage-notice-closed')===n.dataset.id}catch(e){}</script>
    </div>''' % (esc(top["date"] + "|" + top["title"]), esc(top.get("link") or "./"), away, top["date"][5:].replace("-", "."), esc(top["title"]))
out, n = re.subn(r'<div class="annc" id="notice".*?</div>', lambda m: notice, out, count=1, flags=re.S)
assert n == 1, "notice"
# ---------- 共用的樣式與程式：網址加上內容版本號 ?v=… ----------
def asset_version(name):
    return hashlib.sha256((ROOT / "assets" / name).read_bytes()).hexdigest()[:10]

for name, attr in (("site.css", "href"), ("site.js", "src")):
    out, n = re.subn(r'%s="assets/%s(?:\?v=[^"]*)?"' % (attr, re.escape(name)),
                     lambda m, name=name, attr=attr: '%s="assets/%s?v=%s"' % (attr, name, asset_version(name)), out)
    assert n == 1, "index.html 裡要有一個連到 assets/%s 的標籤" % name
_undate = lambda t: re.sub(r'"dateModified": "[^"]*"', '"dateModified": "@@DATE-MODIFIED@@"', t)
HOME_DATE = lastmod_for("index.html", out, _undate)
out = out.replace("@@DATE-MODIFIED@@", HOME_DATE)
write("index.html", out, _undate)

# ---------- 從 index.html 複製出各分頁 ----------
def set_meta(page, title, desc, url, og_type="website"):
    subs = [(r'<title>.*?</title>', '<title>%s</title>' % esc(title)),
            (r'<meta name="description" content="[^"]*"', '<meta name="description" content="%s"' % esc(desc)),
            (r'<link rel="canonical" href="[^"]*"', '<link rel="canonical" href="%s"' % url),
            (r'<meta property="og:url" content="[^"]*"', '<meta property="og:url" content="%s"' % url),
            (r'<meta property="og:title" content="[^"]*"', '<meta property="og:title" content="%s"' % esc(title)),
            (r'<meta property="og:description" content="[^"]*"', '<meta property="og:description" content="%s"' % esc(desc)),
            (r'<meta property="og:type" content="[^"]*"', '<meta property="og:type" content="%s"' % og_type)]
    for pat, rep in subs:
        page, k = re.subn(pat, lambda m, rep=rep: rep, page, count=1, flags=re.S)
        assert k == 1, pat
    return page

def show_view(page, view):
    return re.sub(r'<div class="view" id="v-(\w+)" data-view="\w+"(?: hidden)?>',
                  lambda m: '<div class="view" id="v-%s" data-view="%s"%s>' % (m.group(1), m.group(1), "" if m.group(1) == view else " hidden"),
                  page)

def fill_spell(page, s):
    parts = s.get("parts") or [{"label": "", "text": s.get("text", "")}]
    if len(parts) > 1:
        body = "".join('<section class="part"><div class="part-head"><b><span class="no">PART %02d / %02d</span>%s</b>'
                       '<button class="btn quiet sm" type="button" data-part="%d">複製這一回</button></div>'
                       '<div class="incant">%s</div></section>' % (i + 1, len(parts), jsesc(p["label"]), i, jsesc(p["text"]))
                       for i, p in enumerate(parts))
    else:
        body = '<div class="incant">%s</div>' % jsesc(parts[0]["text"])
    fills = [('<span class="label" id="d-pg">PAGE 002 / SPELL</span>', '<span class="label" id="d-pg">PAGE 002 / %s</span>' % no(s)),
             ('<div class="dates" id="d-dates"></div>', '<div class="dates" id="d-dates">建立　%s<br>更新　%s</div>' % (fmt(s.get("created")), fmt(s.get("updated")))),
             ('<h1 id="d-title"></h1>', '<h1 id="d-title">%s%s</h1>' % (jsesc(s["title"]), sample_html(s))),
             ('<p class="intro" id="d-intro"></p>', '<p class="intro" id="d-intro">%s</p>' % jsesc(s["intro"])),
             ('<div class="tags" id="d-tags"></div>', '<div class="tags" id="d-tags">%s</div>' % tags_html(s)),
             ('<p class="note" id="d-note" hidden></p>', '<p class="note" id="d-note"%s>%s</p>' % ("" if s.get("note") else " hidden", jsesc(s.get("note", "")))),
             ('<div id="d-parts"></div>', '<div id="d-parts">%s</div>' % body)]
    sib = lambda k, lab: next(('<a class="%s" href="%s%s.html"><span class="lab">%s</span>%s</a>' % (k, BASE + "spells/", x["id"], lab, jsesc(x["title"]))
                               for x in spells if s.get(k) and x["id"] == s[k]), "")
    series = sib("prev", "← 上一篇") + sib("next", "續篇 →")
    fills.append(('<nav class="series" id="d-series" aria-label="同系列咒語" hidden></nav>',
                  '<nav class="series" id="d-series" aria-label="同系列咒語"%s>%s</nav>' % ("" if series else " hidden", series)))
    if len(parts) > 1:
        fills.append(('<button class="btn" type="button" id="d-copy">', '<button class="btn" type="button" id="d-copy" hidden>'))
    for a, b in fills:
        assert page.count(a) == 1, a
        page = page.replace(a, b, 1)
    return page

def slim_spell(page, s):
    """小咒語頁只留：共用的 <head>、頁首、這一則咒語、頁尾。
    其他分頁（首頁、收藏室、小工具…）和所有咒語的全文都不放，進出小咒語頁本來就是整頁載入。"""
    page, k = re.subn(r'<script type="application/json" id="data-worlds">.*?</script>\n?', "", page, count=1, flags=re.S)
    assert k == 1, "data-worlds"
    # 「隨機下一則」只需要編號和網址；這一則本身留完整資料（複製按鈕用）
    mini = [x if x is s else {"id": x["id"], "title": x["title"], "tags": x["tags"]} for x in spells]
    blob = json.dumps(mini, ensure_ascii=False).replace("</", "<\\/")
    page, k = re.subn(r'(<script type="application/json" id="data-spells">).*?(</script>)',
                      lambda m: m.group(1) + "\n" + blob + "\n" + m.group(2), page, count=1, flags=re.S)
    assert k == 1, "data-spells"
    start = page.index('<main id="main" tabindex="-1">') + len('<main id="main" tabindex="-1">')
    end = page.index("</main>")
    view = re.search(r'\n  <!-- ===== SPELL DETAIL ===== -->\n  <div class="view" id="v-spell".*?\n  </div>\n', page[start:end], re.S)
    assert view and 'id="d-title"' in view.group(0), "v-spell"
    return page[:start] + "\n" + view.group(0) + page[end:]

def derive(key=None, spell=None):
    page = out
    if spell:
        s = spell
        title = "%s｜小咒語｜岔頁 OFF PAGE" % s["title"]
        desc = "%s——AI 角色扮演小咒語，標籤：%s。可以直接複製，貼進你和角色的對話。" % (s["intro"], "、".join(s["tags"]))
        page = set_meta(page, title, desc, spell_url(s), "article")
        page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<base href="../">', 1)
        page = page.replace('<html lang="zh-Hant">', '<html lang="zh-Hant" data-route="spell">', 1)
        page = show_view(page, "spell")
        page = put(page, "LD", ld_block(spell_ld(s)), "</head>")
        page = fill_spell(page, s)
        page = slim_spell(page, s)
    else:
        path, title, desc = PAGES[key]
        page = set_meta(page, title, desc, BASE + path)
        page = page.replace('<html lang="zh-Hant">', '<html lang="zh-Hant" data-route="%s">' % key, 1)
        page = show_view(page, key)
        page = put(page, "LD", ld_block(page_ld(key)), "</head>")
    page = re.sub(r'<!-- SEO:NOSCRIPT:START -->.*?<!-- SEO:NOSCRIPT:END -->\n?', "", page, flags=re.S)
    page = page.replace("<body>", "<body>\n<!-- 這個檔案是 scripts/build_seo.py 從 index.html 自動產生的：請改 index.html，不要改這裡。 -->", 1)
    return page

for key in PAGES:
    if key != "home":
        write(PAGES[key][0], derive(key))
sdir = ROOT / "spells"
if sdir.exists():
    shutil.rmtree(sdir)      # 下架或改名的咒語，舊頁面會一起清掉
sdir.mkdir()
for s in spells:
    write("spells/%s.html" % s["id"], derive(spell=s))

# ---------- stories.html：補結構化資料和 noscript 目錄（故事內容本身照舊改 stories.html） ----------
STORY_FORM = "https://docs.google.com/forms/d/e/1FAIpQLSeCM-JC5M2bLHIBaQpkWS6924nHlA_H_S5h4HKzfOp8E_5fxw/viewform"
story_path = lambda cid, i: "stories/%s-%d.html" % (cid, i + 1)    # 跟 stories.html 裡的 storyUrl() 一致

def safe_image(src):   # 跟 stories.html 裡的 safeImage() 一致
    v = str(src or "").strip()
    ok = re.match(r'^(https://|\./|images/|assets/)', v, re.I) and not re.search(r'[<>"\x00-\x1f]', v)
    return jsesc(v) if ok else ""

def read_stories():
    page = (ROOT / "stories.html").read_text(encoding="utf-8")
    dec = json.JSONDecoder()
    chars = {}
    for m in re.finditer(r'\{id:"(\w+)",name:"([^"]*)",desc:"([^"]*)"[^\n]*?stories:', page):
        chars[m.group(1)] = (m.group(2), m.group(3), dec.raw_decode(page, m.end())[0])
    vols = json.loads(re.sub(r'([{,])(\w+):', r'\1"\2":', re.search(r'const volumes=(\{.*?\});\n', page).group(1)))
    return page, chars, vols

def all_stories(chars, vols):
    """(volume key, volume, character id, name, desc, story index, story)，照刊物和角色的順序。"""
    for vk, v in vols.items():
        for cid in v["ids"]:
            if cid in chars:
                name, desc, sts = chars[cid]
                for i, st in enumerate(sts):
                    yield vk, v, cid, name, desc, i, st

def stories_seo():
    p = ROOT / "stories.html"
    page, chars, vols = read_stories()
    url = BASE + "stories.html"
    org = {"@id": BASE + "#margin-protocol"}
    parts, lis = [], []
    for vk, v in vols.items():
        items = []
        for cid in v["ids"]:
            if cid not in chars:
                continue
            name, desc, sts = chars[cid]
            for i, st in enumerate(sts):
                parts.append({"@type": "CreativeWork", "name": st["title"], "url": BASE + story_path(cid, i), "genre": "角色短篇",
                              "abstract": st.get("prompt", ""), "character": {"@type": "Person", "name": name},
                              "datePublished": st.get("date"), "inLanguage": "zh-Hant", "author": org})
            titles = "、".join('<a href="%s">《%s》</a>' % (story_path(cid, i), esc(st["title"])) for i, st in enumerate(sts))
            items.append("<li>%s（%s）%s</li>" % (esc(name), esc(desc), "：" + titles if titles else ""))
        lis.append("<h2>%s %s</h2><p>%s</p><ul>%s</ul>" % (esc(v["name"]), esc(v["en"]), esc(v["desc"]), "".join(items)))
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "@id": url + "#page", "url": url, "name": "角色故事｜岔頁 OFF PAGE",
         "description": "岔頁角色故事館：收錄原創世界觀《棲川市》與《NULL》的角色短篇。", "inLanguage": "zh-Hant",
         "isPartOf": {"@id": BASE + "#website"}, "publisher": org, "hasPart": parts},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "岔頁 OFF PAGE", "item": BASE},
            {"@type": "ListItem", "position": 2, "name": "角色故事", "item": url}]}]}
    nos = ('<!-- SEO:NOSCRIPT:START --><noscript><div class="wrap"><h1>角色故事館</h1>%s</div></noscript><!-- SEO:NOSCRIPT:END -->'
           % "".join(lis))
    # 第一本刊物的封面是這一頁最大的圖，程式跑完才會放進畫面：先請瀏覽器抓起來
    page = set_story_head(page, ld, '<link rel="preload" as="image" href="images/qichuan-cover.webp" fetchpriority="high">\n')
    page = re.sub(r'<!-- SEO:NOSCRIPT:START -->.*?<!-- SEO:NOSCRIPT:END -->', "", page, flags=re.S)
    page, k2 = re.subn(r'(<main class="wrap" id="app"></main>)', lambda m: m.group(1) + nos, page, count=1)
    assert k2 == 1, "stories.html 的 <main id=app> 找不到"
    write("stories.html", page)
    return page, chars, vols

def set_story_head(page, ld, early=''):
    head = ('<!-- SEO:HEAD:START -->\n'
            '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">\n'
            '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n'
            '<meta property="og:image:alt" content="岔頁 OFF PAGE">\n<meta name="theme-color" content="#F7F3EC">\n'
            '<link rel="alternate" type="text/plain" href="%sllms.txt" title="llms.txt">\n'
            '%s<script type="application/ld+json">%s</script>\n<!-- SEO:HEAD:END -->'
            % (BASE, early, json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")))
    page = re.sub(r'\n?<!-- SEO:HEAD:START -->.*?<!-- SEO:HEAD:END -->', "", page, flags=re.S)
    page, k1 = re.subn(r'(<meta name="twitter:card" content="[^"]*">)', lambda m: m.group(1) + "\n" + head, page, count=1)
    assert k1 == 1, "stories.html 的 twitter:card 找不到"
    return page

# 故事頁上的按鈕：跟 stories.html 一樣是 <button>，點了換到對應的網址
STORY_NAV_JS = ('<script>document.addEventListener("click",function(e){var b=e.target.closest("[data-href]");'
                'if(b&&!b.disabled)location.href=new URL(b.dataset.href,document.baseURI).href});</script>')

def story_page(shell, chars, vk, v, cid, name, i, st):
    """一篇故事一頁：stories.html 的外框（樣式、頁首、頁尾）＋預先寫好的故事內容（跟 stories.html 的 render() 同一套標記）。"""
    sts = chars[cid][2]
    path = story_path(cid, i)
    url = BASE + path
    title = "%s｜%s｜角色故事｜岔頁 OFF PAGE" % (st["title"], name)
    body_text = re.sub(r"\s+", "", st.get("content", ""))   # 中文段落之間不需要空格
    lead = "〈%s〉是%s的角色短篇，收錄於岔頁角色故事館《%s》。" % (st["title"], name, v["name"])
    if st.get("prompt"):
        lead += "故事提示語：" + st["prompt"] + ("" if st["prompt"].endswith(("。", "？", "?", "！", "!")) else "。")
    desc = lead + body_text[:max(0, 150 - len(lead))] + ("…" if len(lead) + len(body_text) > 150 else "")
    cover = safe_image(st.get("cover"))
    raw = html.unescape(cover)
    cover_abs = (raw if raw.lower().startswith("https://") else BASE + re.sub(r"^\./", "", raw)) if raw else BASE + "images/og.jpg"
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "ShortStory", "@id": url + "#story", "url": url, "name": st["title"], "headline": st["title"],
         "description": desc, "abstract": st.get("prompt", ""), "genre": "角色短篇", "inLanguage": "zh-Hant",
         "character": {"@type": "Person", "name": name}, "datePublished": st.get("date"),
         "author": {"@id": BASE + "#margin-protocol"}, "publisher": {"@id": BASE + "#margin-protocol"},
         "image": cover_abs,
         "isPartOf": {"@type": "CollectionPage", "@id": BASE + "stories.html#page", "name": "角色故事", "url": BASE + "stories.html"}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "岔頁 OFF PAGE", "item": BASE},
            {"@type": "ListItem", "position": 2, "name": "角色故事", "item": BASE + "stories.html"},
            {"@type": "ListItem", "position": 3, "name": st["title"], "item": url}]}]}
    page = set_meta(shell, title, desc, url, "article")
    page = set_story_head(page, ld)
    page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<base href="../">', 1)
    # 圖片與另一個視角
    gallery = ""
    for k, item in enumerate(st.get("images") or []):
        img = {"src": item} if isinstance(item, str) else (item or {})
        src = safe_image(img.get("src"))
        if src:
            gallery += '<figure class="story-figure"><img src="%s" alt="%s" loading="lazy">%s</figure>' % (
                src, jsesc(img.get("alt") or "%s 插圖 %d" % (st["title"], k + 1)),
                '<figcaption>%s</figcaption>' % jsesc(img["caption"]) if img.get("caption") else "")
    pair = ""
    if st.get("pair"):
        pid, _, pi = str(st["pair"]).partition("/")
        if pid in chars and pi.isdigit() and int(pi) < len(chars[pid][2]):
            pair = '<a class="pair" href="%s"><span>另一個人的視角 →</span>%s〈%s〉</a>' % (
                story_path(pid, int(pi)), jsesc(chars[pid][0]), jsesc(chars[pid][2][int(pi)]["title"]))
    vol_hash = "stories.html#/volume/" + vk
    content = (
        '<div class="crumb"><button id="all" data-href="stories.html#/">角色故事</button> / '
        '<button id="volume" data-href="%s">%s</button> / %s / %s</div>' % (jsesc(vol_hash), jsesc(v["name"]), jsesc(name), jsesc(st["title"]))
        + '<article class="paper"><div class="eyebrow">%s / STORY %02d</div><h1>%s</h1><p class="eyebrow">%s</p>' % (jsesc(name), i + 1, jsesc(st["title"]), jsesc(st.get("date") or ""))
        + ('<p class="prompt"><span>故事提示語</span>%s</p>' % jsesc(st["prompt"]) if st.get("prompt") else "")
        + ('<img class="story-cover" src="%s" alt="%s 封面" loading="lazy">' % (cover, jsesc(st["title"])) if cover else "")
        + '<div class="prose">%s</div>' % jsesc(st.get("content", ""))
        + gallery + pair
        + '<a class="story-note" href="%s" target="_blank" rel="noopener">看完了嗎？有什麼想對%s說的，或想對我說的，都可以留下來。<br><span>留一張紙條 ✉</span></a></article>' % (STORY_FORM, jsesc(name))
        + '<div class="controls"><button id="prev"%s>← 上一篇</button><button id="catalog" data-href="%s">返回故事目錄</button><button id="next"%s>下一篇 →</button></div>' % (
            ' disabled' if i == 0 else ' data-href="%s"' % story_path(cid, i - 1),
            jsesc(vol_hash + "/" + cid),
            ' disabled' if i == len(sts) - 1 else ' data-href="%s"' % story_path(cid, i + 1)))
    head, rest = page.split("<body>", 1)
    header = re.search(r'<header>.*?</header>', rest, re.S).group(0)
    footer = re.search(r'<footer>.*?</footer>', rest, re.S).group(0)
    return (head + '<body%s>\n<!-- 這個檔案是 scripts/build_seo.py 從 stories.html 自動產生的：請改 stories.html，不要改這裡。 -->\n' % (' class="null-volume"' if vk == "null" else "")
            + header + '<main class="wrap" id="app">' + content + '</main>' + footer + STORY_NAV_JS + '</body></html>\n')

stories_shell, story_chars, story_vols = stories_seo()
tdir = ROOT / "stories"
if tdir.exists():
    shutil.rmtree(tdir)      # 刪掉或改順序的故事，舊頁面會一起清掉
STORY_PAGES = []
for vk, v, cid, name, desc, i, st in all_stories(story_chars, story_vols):
    write(story_path(cid, i), story_page(stories_shell, story_chars, vk, v, cid, name, i, st))
    STORY_PAGES.append((vk, v, cid, name, i, st))

# ---------- frame.html（偶然成像）：獨立的一頁，只更新樣式／程式的版本號 ----------
def frame_seo(page):
    """偶然成像的 title、描述、分享卡、結構化資料、noscript 說明：從 assets/frame/meta.json 自動產生"""
    meta = json.loads((ROOT / "assets/frame/meta.json").read_text(encoding="utf-8"))
    decks = [d for d in meta["decks"] if d.get("count") and d["code"] not in ("FREE",)]
    themes = [d for d in decks if d["code"] != "ORIGIN"]
    origin = next((d for d in decks if d["code"] == "ORIGIN"), None)
    total = sum(d["count"] for d in decks) + int(meta.get("shared") or 0)
    url, img = BASE + "frame.html", BASE + "images/og-frame.jpg"
    title = "FRAME / SHUFFLE｜偶然成像：視覺敘事抽卡、生圖指令產生器｜岔頁 OFF PAGE"
    desc = ("偶然成像 FRAME / SHUFFLE 是免費的視覺敘事抽卡工具：從 %d 套主題牌組、超過 %d 張卡裡抽出情境、關係、姿態、場景、鏡頭與光影，"
            "組成可以直接複製到生圖平台的中英文指令。支援獨幕、雙幕、群像與種族 AU，可以先指定關係和種族、鎖定卡片、單張重抽。不用註冊。"
            % (len(themes), total // 100 * 100))
    og_desc = "讓偶然決定下一個畫面，讓你決定它的故事。視覺敘事抽卡，抽出一個值得被拍下來的瞬間，一鍵複製生圖指令。"
    org = {"@type": "Organization", "@id": BASE + "#margin-protocol", "name": "MARGIN PROTOCOL", "alternateName": "頁邊協定",
           "url": "https://margin-protocol.github.io/studio/"}
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebApplication", "@id": url + "#app", "name": "FRAME / SHUFFLE｜偶然成像", "alternateName": ["偶然成像", "FRAME / SHUFFLE"],
         "url": url, "image": img, "screenshot": img, "applicationCategory": "DesignApplication", "operatingSystem": "Web",
         "browserRequirements": "需要開啟 JavaScript", "inLanguage": ["zh-Hant", "en"], "isAccessibleForFree": True,
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "TWD"}, "description": desc,
         "featureList": ["%d 套主題牌組與共用卡池" % len(themes), "獨幕、雙幕、群像三種模式（最多 6 人）",
                         "情境卡固定場景與姿態，故事不會散掉", "鎖定卡片、單張重抽、約 3%% 機率出現隱藏卡",
                         "種族 AU 附加卡，可以抽也可以先指定", "人物檔案與禁止事項只存在自己的瀏覽器", "中英文生圖指令一鍵複製"],
         "keywords": "抽卡, 生圖指令, AI 繪圖提示詞, prompt 產生器, 視覺敘事, 角色構圖, CP 圖, 種族 AU",
         "author": org, "publisher": org, "isPartOf": {"@id": BASE + "#website"}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "岔頁 OFF PAGE", "item": BASE},
            {"@type": "ListItem", "position": 2, "name": "小工具", "item": BASE + "tools.html"},
            {"@type": "ListItem", "position": 3, "name": "偶然成像", "item": url}]}]}
    head = "\n".join([
        "<!-- SEO:HEAD:START -->",
        "<title>%s</title>" % esc(title),
        '<meta name="description" content="%s">' % esc(desc),
        '<meta name="author" content="MARGIN PROTOCOL">',
        '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">',
        '<link rel="canonical" href="%s">' % url,
        '<link rel="alternate" type="text/plain" href="%sllms.txt" title="llms.txt">' % BASE,
        '<link rel="icon" href="images/favicon.svg" type="image/svg+xml">',
        '<link rel="apple-touch-icon" href="images/apple-touch-icon.png">',
        '<meta name="theme-color" content="#F7F3EC">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="岔頁 OFF PAGE">',
        '<meta property="og:locale" content="zh_TW">',
        '<meta property="og:url" content="%s">' % url,
        '<meta property="og:title" content="FRAME / SHUFFLE｜偶然成像｜岔頁 OFF PAGE">',
        '<meta property="og:description" content="%s">' % esc(og_desc),
        '<meta property="og:image" content="%s">' % img,
        '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
        '<meta property="og:image:alt" content="FRAME / SHUFFLE 偶然成像：視覺敘事抽卡，MARGIN PROTOCOL 出品">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="twitter:title" content="FRAME / SHUFFLE｜偶然成像｜岔頁 OFF PAGE">',
        '<meta name="twitter:description" content="%s">' % esc(og_desc),
        '<meta name="twitter:image" content="%s">' % img,
        '<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"),
        "<!-- SEO:HEAD:END -->"])
    lis = "".join("<li><b>%s %s</b>：%s（%d 張）</li>" % (esc(d["name"]), esc(d["en"]), esc(d["line"]), d["count"]) for d in themes)
    nos = ('<!-- SEO:NOSCRIPT:START --><noscript><div class="wrap fs-sec"><h2>偶然成像需要開啟 JavaScript 才能抽卡</h2>'
           '<p>FRAME / SHUFFLE｜偶然成像是岔頁的視覺敘事抽卡工具，MARGIN PROTOCOL 出品。抽的不是形容詞，而是一個值得被拍下來的瞬間。</p>'
           '<ol><li>在人物檔案填入角色的名字、身高、外貌與禁止事項：一位是獨幕、兩位是雙幕、三位以上是群像。</li>'
           '<li>選一套主題牌組，簡易模式抽 6 張、進階模式抽 12 張；想要的話可以先指定關係和種族。</li>'
           '<li>按「抽取我的下一幕」翻牌，喜歡的卡鎖定，其他的單張重抽。</li>'
           '<li>複製生成的中文或英文指令，貼到你習慣的生圖平台。</li></ol>'
           '<p>目前的主題牌組：</p><ul>%s</ul>%s<p>共用卡池 %s 張，另有少量隱藏卡。人物檔案只存在你自己的瀏覽器，不會上傳。'
           '<a href="tools.html">回到小工具架</a>・<a href="./">岔頁首頁</a></p></div></noscript><!-- SEO:NOSCRIPT:END -->'
           % (lis, ("<p>附加牌組〈%s〉：%s（%d 張種族卡）。</p>" % (esc(origin["name"]), esc(origin["line"]), origin["count"])) if origin else "",
              meta.get("shared")))
    page, k1 = re.subn(r"<!-- SEO:HEAD:START -->.*?<!-- SEO:HEAD:END -->", lambda m: head, page, count=1, flags=re.S)
    page, k2 = re.subn(r"<!-- SEO:NOSCRIPT:START -->.*?<!-- SEO:NOSCRIPT:END -->", lambda m: nos, page, count=1, flags=re.S)
    assert k1 == 1 and k2 == 1, "frame.html 的 SEO:HEAD／SEO:NOSCRIPT 標記不見了"
    return page

def frame_page():
    page = frame_seo((ROOT / "frame.html").read_text(encoding="utf-8"))
    for name, attr in (("site.css", "href"), ("frame.css", "href"), ("frame.js", "src")):
        page, n = re.subn(r'%s="assets/%s(?:\?v=[^"]*)?"' % (attr, re.escape(name)),
                          lambda m, name=name, attr=attr: '%s="assets/%s?v=%s"' % (attr, name, asset_version(name)), page)
        assert n == 1, "frame.html 裡要有一個連到 assets/%s 的標籤" % name
    write("frame.html", page)
frame_page()

# ---------- 字型：新的字補進字型檔 ----------
try:
    import build_fonts
    build_fonts.main()
except Exception as e:   # 字型檔晚一點補也沒關係：沒收到的字由 /font-fallback.js 去 Google Fonts 補，頁面先上線
    print("字型檔這次沒有更新（%s: %s）" % (type(e).__name__, e))

# ---------- sitemap.xml ----------
urls = [(BASE + PAGES[k][0], LASTMOD.get(PAGES[k][0] or "index.html", TODAY)) for k in PAGES] + \
       [(BASE + "stories.html", LASTMOD["stories.html"]), (BASE + "frame.html", LASTMOD["frame.html"])] + \
       [(BASE + story_path(cid, i), LASTMOD[story_path(cid, i)]) for vk, v, cid, name, i, st in STORY_PAGES] + \
       [(spell_url(s), s.get("updated") or s.get("created") or TODAY) for s in spells]
SITE_UPDATED = max(d for u, d in urls)
(ROOT / "sitemap.xml").write_text(
    '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    + "".join('  <url><loc>%s</loc><lastmod>%s</lastmod></url>\n' % (esc(u), d) for u, d in urls)
    + '</urlset>\n', encoding="utf-8")

# ---------- llms.txt ----------
L = ["# 岔頁 OFF PAGE", "",
     "> 岔頁 OFF PAGE 是 MARGIN PROTOCOL 的創作入口網站（繁體中文）：收錄原創互動敘事世界觀、角色故事、可直接複製的 AI 角色扮演「小咒語」，以及 iPhone Scriptable 角色主畫面小工具的教學與客製委託服務「戀人入住申請所」。",
     "", "- 網址：" + BASE, "- 出品：[MARGIN PROTOCOL 頁邊協定](https://margin-protocol.github.io/studio/)（Threads：@xiaxia_7575，GitHub：margin-protocol）",
     "- 語言：繁體中文（台灣）", "- 最後更新：" + SITE_UPDATED, "",
     "## 世界觀", "", "總覽：[世界觀收藏](%sworlds.html)" % BASE, ""]
for w in worlds:
    L.append("- [%s（%s）](%s)：%s" % (w["title"], w["en"], w["url"], WORLD_DESC[w["id"]]))
L += ["", "## 角色故事", "", "- [角色故事館](%sstories.html)：《棲川市》與《NULL》兩本刊物，點開角色閱讀各自的短篇故事。" % BASE,
      ""] + ["- [%s〈%s〉](%s%s)：%s" % (name, st["title"], BASE, story_path(cid, i), st.get("prompt") or v["name"]) for vk, v, cid, name, i, st in STORY_PAGES] + [
      "", "## 小咒語收藏室", "",
      "小咒語是寫給 AI 角色扮演用的情境提示，複製後貼進和角色的對話即可使用。[收藏室總覽](%sspells.html)，目前公開 %d 則，每則都有自己的頁面：" % (BASE, len(spells)), ""]
for s in spells:
    L.append("- [%s](%s)：%s（%s）" % (s["title"], spell_url(s), s["intro"], "、".join(s["tags"])))
L += ["", "## 角色主畫面小工具", "",
      "- [小工具介紹與自製教學](%stools.html)：用 Scriptable 讓角色住進 iPhone 主畫面，範例角色為聞止水。附可直接複製給 Claude、ChatGPT 或 Gemini 的指令；只支援 iPhone。" % BASE,
      "- [上次什麼時候？](%stools.html#little-days)：免費的生活提醒手帳 APP（PWA），記錄上次完成某件事的日期並自動算出下一次；可上傳自己的角色當陪伴者、收到便條紙、有小房間與月度回顧；資料只存在使用者的手機。直接使用：https://little-days-793.pages.dev/" % BASE,
      "- [FRAME / SHUFFLE｜偶然成像](%sframe.html)：免費的視覺敘事抽卡工具。選一套主題牌組（戀人絮語、權力美學、未寄出的信、異世旅人、荒謬日常、生活切片等），抽出情境、關係、姿態、場景、鏡頭與光影，組成可直接複製到生圖平台的中英文指令；支援獨幕、雙幕、群像與種族 AU，可鎖定卡片、單張重抽，角色檔案只存在使用者的瀏覽器。" % BASE,
      "- [戀人入住申請所（客製委託）](%sorder.html)：基本入住費 NT$300，可加購台詞包、進階互動與 Q 版素材；LINE Pay 或銀行轉帳；每月限 10 位；只接角色、不接真人。" % BASE,
      "", "## 常見問題", ""]
for _, q, a in FAQ:
    L += ["### " + q, plain(a), ""]
(ROOT / "llms.txt").write_text("\n".join(L), encoding="utf-8")
print("pages %d, spells %d, sitemap %d urls" % (len(PAGES), len(spells), len(urls)))
