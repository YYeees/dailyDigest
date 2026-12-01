"""
导出「常读的人」(docs/albums.html)的数据：docs/data/albums.json。

2026-11-14加。用户最在意的几个人，每人一张卡片：封面图 + 一段介绍 + 最新一篇。
页面版式参考tetragrammaton.com/playlists(单栏、大方封面、衬线标题、专辑之间一条细线)。

- 曲目来自digest.db里这个人的条目(不看tier，这些人用户本来就要全看)，被排序阶段标了
  excluded_reason的不算(比如转发别人的产品宣传语)。
- Thorsten Ball不在digest.db里，他的曲目是docs/data/letters/index.json里的每周来信
  (scripts/fetch_letters.py照常每天抓)。卷轴页letter.html 2026-11-14撤掉了，点卡片直接去Substack原文。
- 名单、介绍、封面都写在下面ALBUMS里，改人就改这里。封面image是公开网络上能代表这个人的图
  (本人网站头图/头像/插画)，默认直接引用原网址；用户自己挑来的图(链接会过期、或原图太大)
  裁成正方形存进docs/img/，image写相对路径。原色显示(不做黑白处理——
  2026-11-14用户提过黑白处理后的人像照不吉利；本身是黑白的图由用户挑过，可以)。
  图加载失败时退回cover字段对应的线稿。
"""

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import DB_PATH  # noqa: E402

OUT = ROOT / "docs" / "data" / "albums.json"
LETTERS_INDEX = ROOT / "docs" / "data" / "letters" / "index.json"
TRACKS_PER_ALBUM = 10

ALBUMS = [
    # 页面上就按这个顺序排(用户定的，2026-11-14)，不按更新时间
    {
        "person": "Thorsten Ball", "pub": "Joy & Curiosity", "cover": "rays", "verb": "Read",
        "image": "https://thorstenball.com/images/avatar_2026_final_quadratic.jpg",
        "home": "https://registerspill.thorstenball.com", "source": "letters", "letters_slug": "jc",
        "bio": "软件工程师，在 Amp 做编程智能体，写过《Writing An Interpreter In Go》。"
               "每周日寄出一封 Joy & Curiosity，把一周里让他快乐、让他好奇的东西装进去。",
    },
    {
        "person": "Craig Mod", "pub": "Ridgeline & Roden", "cover": "ridge", "verb": "Read",
        "image": "img/craig-mod.jpg",   # 用户挑的照片，裁成900px正方形存在docs/img/
        "home": "https://craigmod.com",
        "bio": "住在日本的作家、摄影师。常年徒步穿越日本的乡间小路，把一路遇到的人和店写进 "
               "Ridgeline 和 Roden 两份 newsletter，出过《Kissa by Kissa》《Things Become Other Things》。"
               "慢、长、专注，是他对抗速度的方式。",
    },
    {
        "person": "Dan Koe", "pub": "future/proof", "cover": "spiral", "verb": "Read",
        "image": "https://substackcdn.com/image/fetch/$s_!OZ7Z!,w_800,h_800,c_fill,f_auto,q_auto:good,fl_progressive:steep,g_auto/https%3A%2F%2Fsubstack-post-media.s3.amazonaws.com%2Fpublic%2Fimages%2Fc5ee5bed-1760-427e-9744-f5ad89baf5a9_886x886.png",
        "home": "https://thedankoe.com",
        "bio": "写「一人企业」和自我教育的作者。他的看法是：AI 能生成一切听起来不错的句子，"
               "最后剩下的护城河，是只有你能看见的那个视角。",
    },
    {
        "person": "Teo Crawford", "pub": "YouTube", "cover": "aperture", "verb": "Watch",
        "image": "img/teo-crawford.jpg",   # 用户挑的海边照片(他的Instagram)，裁成900px正方形
        "home": "https://www.youtube.com/@TeoCrawford",
        "bio": "拍胶片和街头摄影的 YouTuber，镜头里多是日本的日常与慢下来的生活。"
               "从 2013 年开始做视频，十年如一日地拍。",
    },
    {
        "person": "Maggie Appleton", "pub": "Digital Garden", "cover": "nodes", "verb": "Read",
        "home": "https://maggieappleton.com",
        # 她About页上的照片(条纹毛衣那张)，裁成正方形存在docs/img/(原图地址带构建哈希，会变)
        "image": "img/maggie-appleton.jpg",
        "bio": "设计师、人类学者，自称「平庸的开发者」。她的「数字花园」里种着视觉随笔、笔记和设计模式，"
               "一边画一边写。现在在 GitHub Next 研究 AI 怎样改变写软件这件事。",
    },
    {
        "person": "Andy Matuschak", "pub": "Notes & Posts", "cover": "nodes", "verb": "Read",
        # GitHub公开头像(粉墙前的笑脸)。试过他网站的名字字标(cover改成"wordmark"、配bg/ink即可)，用户更喜欢这张
        "image": "https://github.com/andymatuschak.png?size=800",
        "home": "https://andymatuschak.org",
        "bio": "研究「思维工具」的独立研究者，和 Michael Nielsen 一起做过 Quantum Country。"
               "他公开的常青笔记本身就是一个不断生长、彼此链接的网站。",
    },
    {
        "person": "Andrew Ng", "pub": "The Batch · Letters", "cover": "nodes", "verb": "Read",
        "home": "https://www.deeplearning.ai/the-batch/tag/letters/",
        # 他个人网站 About 页的照片，裁成正方形存在 docs/img/(2026-11-14 加，用户要"两边都放")
        "image": "img/andrew-ng.jpg",
        "bio": "吴恩达。Coursera 联合创始人，DeepLearning.AI 和 AI Fund 的创办人，曾带领 Google Brain、"
               "做过百度首席科学家。每周在 The Batch 写一封「Dear friends」，讲 AI 工程、产品和职业。",
    },
    {
        # 2026-11-25加。曲目是每周二的免费版周报(fetch_letters.py，slug "be") + digest.db里他的Essays
        "person": "Benedict Evans", "pub": "Benedict's Newsletter", "cover": "nodes", "verb": "Read",
        "home": "https://www.ben-evans.com/newsletter", "source": "letters+db", "letters_slug": "be",
        # 他网站About & Contact页的照片，原图竖幅，页面上object-fit裁成方形
        "image": "https://images.squarespace-cdn.com/content/v1/50363cf324ac8e905e7df861/"
                 "7697741e-0a89-4bb3-b69c-a9e62753e1f9/BEvans_BenedictEvans_170_Final%2Bsmall.jpg?format=1000w",
        "bio": "独立科技分析师，做过 a16z 合伙人，之前多年在做移动和媒体行业的研究分析。每周给近二十万人写一封周报，"
               "挑出一周里真正要紧的科技新闻，放进更长的历史和产业背景里讲。不追次日热点，看长期。",
    },
    {
        # 2026-12-01加。照片是他About页上那张(雾里抬头的黑白竖幅，原图就是黑白，用户点名要的)，
        # 页面object-fit居中裁方形，头部正好在中间。最初用的是刊物标志图(蒙克风格的林间红土路)，用户换掉了
        "person": "Henrik Karlsson", "pub": "Escaping Flatland", "cover": "spiral", "verb": "Read",
        "home": "https://www.henrikkarlsson.xyz",
        # 原图3.9MB，走Substack CDN缩到900宽(约140KB)
        "image": "https://substackcdn.com/image/fetch/$s_!RJBe!,w_900,c_limit,f_auto,q_auto:good,"
                 "fl_progressive:steep/https%3A%2F%2Fsubstack-post-media.s3.amazonaws.com%2Fpublic%2Fimages%2F"
                 "4ed5811f-d68f-43dd-bdf5-9ad3431d172f_2000x3000.jpeg",
        "bio": "瑞典的随笔作者，写 Escaping Flatland。"
               "写怎么写作、怎么注意、怎么养孩子、怎么过一种有意思的生活——慢慢读，常常会改变你看事情的角度。",
    },
    {
        # 同天加。曲目是Aboard博客里他本人写的(sources.py里按作者筛过)。
        # 封面是用户自己找来的黑底白线头像插画(跟Dan Koe那张一个路子)，裁成900px正方形存在docs/img/。之前试过官网照片、水彩肖像、
        # Aboard配色字标、手画头像，都没留。注意cover别写"wordmark"，页面上它优先于image
        "person": "Paul Ford", "pub": "Aboard", "cover": "nodes", "image": "img/paul-ford.jpg",
        "verb": "Read", "home": "https://aboard.com",
        "bio": "写软件和互联网的作家，写过那篇四万字的长文《What Is Code?》。和 Rich Ziade 先后合办了 Postlight 和 Aboard，"
               "每周在公司博客上写一篇：AI 怎么改变做软件这件事、网络还能是什么样，幽默又有人味。",
    },
]


def tracks_from_db(conn, person):
    rows = conn.execute(
        """SELECT title, link, published, source_type, digest_summary
           FROM items WHERE person = ? AND (excluded_reason IS NULL OR excluded_reason = '')
           ORDER BY published DESC LIMIT ?""",
        (person, TRACKS_PER_ALBUM),
    ).fetchall()
    return [{"title": t, "link": l, "date": (p or "")[:10], "kind": k, "note": s or ""}
            for t, l, p, k, s in rows]


def tracks_from_letters(slug):
    """只取这个人那封来信(按id前缀)——index.json里不止一封，不筛的话会全挂到同一张卡片上。"""
    if not LETTERS_INDEX.exists():
        return []
    letters = json.loads(LETTERS_INDEX.read_text(encoding="utf-8")).get("letters", [])
    return [{"title": x["title"], "link": x["link"], "date": x["date"], "kind": "letter",
             "note": f"{x.get('links_count', 0)} 处去向"}
            for x in letters if x["id"].startswith(slug + "-")][:TRACKS_PER_ALBUM]


def tracks_for(conn, a, home):
    src = a.get("source")
    if src == "letters":
        tracks = tracks_from_letters(a["letters_slug"])
    elif src == "letters+db":
        # 周报和digest.db里的条目(Benedict的Essays)合在一起按日期排
        tracks = tracks_from_letters(a["letters_slug"]) + tracks_from_db(conn, a["person"])
        tracks.sort(key=lambda t: t["date"], reverse=True)
        tracks = tracks[:TRACKS_PER_ALBUM]
    else:
        tracks = tracks_from_db(conn, a["person"])
    for t in tracks:
        t["link"] = t["link"] or home   # 周报没找到网页版时退回主页
    return tracks


def main():
    conn = sqlite3.connect(DB_PATH)
    albums = []
    for a in ALBUMS:
        tracks = tracks_for(conn, a, a["home"])
        entry = {k: v for k, v in a.items() if k not in ("source", "letters_slug")}
        entry["tracks"] = tracks
        entry["latest"] = tracks[0]["date"] if tracks else None
        entry["latest_title"] = tracks[0]["title"] if tracks else None
        # 页面上的按钮直接打开最新一篇原文
        entry["latest_link"] = tracks[0]["link"] if tracks else a["home"]
        albums.append(entry)
        print(f"[OK] {a['person']} — {len(tracks)}首, 最新 {entry['latest']}")
    conn.close()
    OUT.write_text(json.dumps({
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "albums": albums,
    }, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
