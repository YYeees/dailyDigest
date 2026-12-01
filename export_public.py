"""
生成公开站的产物到`public/`。产物推到 github.com/YYeees/AIDailyNews，由 Cloudflare Worker
(静态资源)接那个仓发布到 aidailynews.yyeees.workers.dev;同仓的 GitHub Pages
(yyeees.github.io/AIDailyNews/)没关,留作备份线路。

跟私有站的关系:**公开站是私有站的严格子集**。这个脚本不碰digest.db,只读docs/下已经导出好
的产物做过滤——这样tier规则、HIGH_ONLY_PERSONS、ALWAYS_ARCHIVE_PERSONS那套判断逻辑只有一份
(在export_recent.py/export_json.py里),不会因为两个脚本各自实现一遍而慢慢判出两种结果。

公开的边界(2026-09-02跟用户定的):
- 只放命中AI track的条目;`tracks`里只留ai那条。**锚点track整条不外传**——anchor_reason
  会直接引用RANKING_CRITERIA.md里的正向母题原话,那是用户的思想坐标,不是内容信息。
  同一条内容两个track都命中时,条目照常公开,只是把anchor那条从tracks里摘掉。
- **eval track命中的条目整条不公开**(2026-09-12定案),比锚点那条更严:锚点是"条目照常
  公开、只摘掉徽章",eval是"整条扣下"。这是用户的本职(软件测试)内容,他暂时不想对外展示。
  注意**不看ai_tier判成什么**——evals和测试工具的内容本来就常常同时是正经的AI实操内容,
  只按ai track过滤必然漏,所以这里以"有没有命中eval"为准。
- X动态不放:X是不限tier全展示的(见config.ALWAYS_DISPLAY_TYPES),里面混着跟AI无关的
  个人动态,展示规则跟"只公开AI"直接冲突。
- GitHub Trending照常放:那份导出本来就只有ai_related=1的仓库。
- 运行日志(费用/token)照常放:run_log.json里只有花费和用量,没有任何内容或prompt。
- **月度归档不公开**(2026-10-25定):digest.html、digest_*.json、months.json都不导出,首页
  的入口链接也在导出时摘掉。不靠前端藏:文件根本不在公开仓里,直接敲URL也只会404。

字段走**白名单**不走黑名单(见PUBLIC_ITEM_FIELDS):以后往items表/导出里加新字段,默认是
不出去的,不会因为忘了在这里补一条排除规则就漏出去。

前端HTML不复制第二份,直接用docs/下的文件(见HTML_PAGES),把`<!--SITE-CONFIG-->`那行换成一个开关
脚本(见SITE_CONFIG_MARKER)。index.html、trending.html里所有`IS_PUBLIC`的分支就是靠这个开关生效的。
"""

import json
import re
import shutil
from pathlib import Path

DOCS = Path("docs")
DOCS_DATA = DOCS / "data"
OUT = Path("public")
OUT_DATA = OUT / "data"

SITE_CONFIG_MARKER = "<!--SITE-CONFIG-->"
SITE_CONFIG_SCRIPT = "<script>window.PUBLIC_SITE = true;</script>"

# 公开条目只搬这些字段。私有导出里的`first_seen`(第一次抓到的时间)不在列——前端不用它,
# 那就没有理由发出去。
PUBLIC_ITEM_FIELDS = ("person", "title", "link", "date", "source_type", "summary", "is_new", "paywalled")

# 原样搬运的数据文件:内容本身已经满足公开边界,不需要过滤。
COPY_AS_IS = ("trending.json", "run_log.json")

# trending.html 2026-11-15 从首页底部拆成独立页(私有站在 Recent 下拉菜单里),公开站跟着一起导出。
# x.html 不导出,理由见文件头"X动态不放"。
HTML_PAGES = ("index.html", "trending.html")

# 顶部横栏:私有站是 Recent(下拉 Digest/X/Trending) · Companies · People · Archive。公开站只有
# 首页和 Trending 两页,整块 <nav> 换成这两个链接——X、大公司、常读的人、月度归档都不公开,
# 配合下面"产物里不许再出现这几个页面名"的断言,换漏了跑批会当场炸。
NAV_BLOCK = re.compile(r"    <nav>\n.*?</nav>\n", re.S)


def public_nav(page: str) -> str:
    on = lambda name: ' class="on"' if name == page else ""
    return (
        "    <nav>\n"
        f'      <a href="index.html"{on("index.html")}>Recent</a>\n'
        f'      <a href="trending.html"{on("trending.html")}>Trending</a>\n'
        "    </nav>\n"
    )


# 光靠JS在运行时删掉锚点筛选器是不够的:HTML源码里还留着"锚点"两个字,查看源代码就能看见
# 有这么个隐藏分类。这里在导出时就从文本里摘干净。每条都是精确匹配、命中即换,配合下面
# 那句"产物里不许再出现锚点"的断言——哪天前端改了措辞导致这里匹配不上,跑批会当场炸,
# 而不是悄悄把字眼发出去。
HTML_STRIPS = (
    ('        <option value="anchor">锚点</option>\n', ""),
    ('        <option value="eval">Eval</option>\n', ""),
    # eval track的样式也摘掉:CSS本身泄露不了内容,但留着等于告诉读源码的人"还有第三条track"
    ("    --tag-eval-bg: #d8c6a8;\n", ""),
    ("  .category-eval { background: var(--tag-eval-bg); }\n", ""),
    # 前端里锚点轨道的显示名：锚点 → Anchor → Core(2026-11-14 用户要更短的英文)。改名时这里和下面的残留检查一起改
    ("const TRACK_LABEL = { ai: 'AI', anchor: 'Core', eval: 'Eval' };",
     "const TRACK_LABEL = { ai: 'AI' };"),
    # 开发注释也算:它们泄露不了判断内容,但会告诉读源码的人"这里还有第二条track"
    ("AI/锚点/tier标签", "AI/tier标签"),
    ("// ---- 最近更新板块：AI实操+关注锚点合并。右上角两类独立标签：",
     "// ---- 最近更新板块。右上角两类独立标签："),
)

README = """# AI Daily News

每天自动抓取一批AI领域的信息源(博客/播客/YouTube/GitHub Trending),由Claude Code逐条判断
"这条对成为AI高手有多大帮助",筛出值得看的,附上一句话理由和摘要。

网站: https://aidailynews.yyeees.workers.dev
备份地址: https://yyeees.github.io/AIDailyNews/

- **最近更新** — 最近7天筛出来的内容,标了推荐度(High/Medium)和判断理由
- **GitHub Trending** — 每周抓一次趋势榜,按"这一期涨了多少"排序,标了难度和推荐理由
- **运行日志** — 每次定时任务实际花了多少token和钱

这个仓库只存网站产物,由上游的抓取/排序管线自动推送,不接受直接改动。
"""


def public_item(item):
    """按白名单挑字段 + 只留AI track;没命中AI track、或命中了eval track时返回None(整条不公开)。"""
    tracks = item.get("tracks", [])
    # eval(用户本职:软件测试/评测)命中就整条扣下,不管ai判成什么——这类内容常常同时是
    # 正经的AI实操内容,只按"有没有ai track"过滤是漏的。顺序上先于下面的ai筛选。
    if any(t.get("track") == "eval" for t in tracks):
        return None
    ai_tracks = [
        {"track": t["track"], "tier": t["tier"], "reason": t.get("reason", "")}
        for t in tracks if t.get("track") == "ai"
    ]
    if not ai_tracks:
        return None
    out = {k: item[k] for k in PUBLIC_ITEM_FIELDS if k in item}
    out["tracks"] = ai_tracks
    return out


def public_items(items):
    return [p for p in (public_item(i) for i in items) if p is not None]


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def audit(paths):
    """产物自检:锚点和eval的任何痕迹都不该出现在公开数据里。

    这不是"以防万一"——上面的过滤只要哪天被改错(比如白名单里手滑加回tracks原样透传),
    静默漏出去的就是用户的母题清单。宁可让跑批在这里炸掉,也不要悄悄发出去。
    """
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for needle in ('"anchor"', "anchor_tier", "anchor_reason", "锚点",
                       '"eval"', "eval_tier", "eval_reason"):
            if needle in text:
                raise SystemExit(f"[中止] {path} 里出现了`{needle}`,不该外传的内容可能正在外泄,不导出。")


def export():
    if OUT.exists():
        shutil.rmtree(OUT)   # 全量重建:上一次导出的残留(比如下线了的月度归档)不该留在公开站
    OUT_DATA.mkdir(parents=True)

    written = []

    recent = json.loads((DOCS_DATA / "recent.json").read_text(encoding="utf-8"))
    items = public_items(recent["items"])
    write_json(OUT_DATA / "recent.json", {"items": items})
    written.append(OUT_DATA / "recent.json")
    print(f"[OK] recent.json — {len(items)}条 (私有站{len(recent['items'])}条)")

    for name in COPY_AS_IS:
        shutil.copy2(DOCS_DATA / name, OUT_DATA / name)
        written.append(OUT_DATA / name)
        print(f"[OK] {name} — 原样搬运")

    audit(written)
    print("[OK] 自检通过:公开数据里没有锚点/eval痕迹")

    for name in HTML_PAGES:
        html = (DOCS / name).read_text(encoding="utf-8")
        # 必须恰好一处:marker字面量如果在别处(比如某句注释里)也出现过,replace会一并换掉,
        # 把一个</script>塞进脚本块中间——HTML解析器在那里提前收尾,后面的JS全部失效。
        # 2026-09-02真踩过,公开站当时只渲染出2张卡。
        if html.count(SITE_CONFIG_MARKER) != 1:
            raise SystemExit(
                f"[中止] docs/{name} 里{SITE_CONFIG_MARKER}出现了{html.count(SITE_CONFIG_MARKER)}次,应该恰好1次。"
            )
        html = html.replace(SITE_CONFIG_MARKER, SITE_CONFIG_SCRIPT)
        html, n_nav = NAV_BLOCK.subn(lambda _: public_nav(name), html)
        if n_nav != 1:
            raise SystemExit(f"[中止] docs/{name} 里<nav>块有{n_nav}个,应该恰好1个,不导出。")
        for old_text, new_text in HTML_STRIPS:
            html = html.replace(old_text, new_text)
        # x.html 单独按整词查:直接查子串会误伤 index.html
        if re.search(r"(?<![\w-])x\.html", html):
            raise SystemExit(f"[中止] docs/{name} 剥离后仍残留`x.html`字样,不导出。")
        for residue in ("锚点", "Anchor", "'Core'", "eval", "digest.html", "albums.html", "companies.html"):
            if residue in html:
                raise SystemExit(
                    f"[中止] docs/{name} 剥离后仍残留`{residue}`字样,HTML_STRIPS该更新了,不导出。"
                )
        (OUT / name).write_text(html, encoding="utf-8")
        print(f"[OK] {name} — 已注入公开站开关、剥掉锚点/eval字样和月度入口")

    # Jekyll会吃掉下划线开头的文件;这个站是纯静态产物,不需要它插手
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    (OUT / "README.md").write_text(README, encoding="utf-8")
    print(f"[OK] public/ 生成完毕")


if __name__ == "__main__":
    export()
