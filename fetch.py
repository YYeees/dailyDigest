"""
拉取sources.py里的feed,存入本地SQLite做去重。
不做排序、不做全文抓取、不做X —— 只负责"抓到新条目就记下来"这一步。
"""

import calendar
import re
import sqlite3
import sys
from datetime import datetime, timezone

import feedparser
import requests

from config import DB_PATH, DIGEST_START_DATE
from content_extract import extract_body
from listing_scraper import ListingError, scrape_listing
from sources import SOURCES


# 存量digest.db是2026-08-13建的，那时还没有content列——CREATE TABLE IF NOT EXISTS对已存在的
# 表不会补列，所以新增列必须同时在这里补一次(2026-08-15代码审计踩过同类问题，见tests/test_schema.py)。
ADDED_COLUMNS = (("content", "TEXT"),
                 ("eval_tier", "TEXT"), ("eval_reason", "TEXT"))


def migrate(conn):
    existing = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
    for name, decl in ADDED_COLUMNS:
        if name not in existing:
            conn.execute(f"ALTER TABLE items ADD COLUMN {name} {decl}")
    conn.commit()


def init_db(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            guid TEXT PRIMARY KEY,
            person TEXT,
            source_name TEXT,
            source_type TEXT,
            title TEXT,
            link TEXT,
            published TEXT,
            summary TEXT,
            has_full_text INTEGER,
            first_seen_at TEXT,
            ai_tier TEXT,
            ai_reason TEXT,
            anchor_tier TEXT,
            anchor_reason TEXT,
            digest_summary TEXT,
            ranked_at TEXT,
            excluded_reason TEXT,
            content TEXT,
            eval_tier TEXT,
            eval_reason TEXT
        )
    """)
    conn.commit()
    migrate(conn)


def parsed_time_to_iso(struct_time):
    if struct_time is None:
        return None
    # feedparser的published_parsed/updated_parsed已经是UTC struct_time，要用timegm(按UTC解释)
    # 而不是mktime(按本地时区解释)——本机是CST(UTC+8)，用mktime会让存入的时间系统性偏早8小时。
    return datetime.fromtimestamp(calendar.timegm(struct_time), tz=timezone.utc).isoformat()


def normalize_entry(source, entry):
    guid = entry.get("id") or entry.get("link")
    published_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    has_full_text = 1 if entry.get("content") else 0
    teaser_re = source.get("paywall_teaser_re")
    if has_full_text and teaser_re and re.search(teaser_re, entry["content"][0].get("value", "")):
        # 付费文：feed里只有开头(Substack结尾一个"Read more")，不算全文。export_recent.py据此打Paid标记
        has_full_text = 0
    summary = entry.get("summary", "")
    title = entry.get("title", "(无标题)")
    published = parsed_time_to_iso(published_struct)
    # 正文只在"排序那一次"用得上，排完由rank_items.py write清空——所以这一列不会让库无限膨胀，
    # 稳态下库里最多只有"这次抓到还没排"的那点正文。详见content_extract.py文件头。
    # DIGEST_START_DATE之前的历史存量永远进不了排序(见rank_items.py的pending查询)，正文存了
    # 没人读、也永远等不到write来清空，所以干脆不存——否则会慢慢漏成一堆清不掉的死数据。
    rankable = bool(published) and published >= DIGEST_START_DATE
    return {
        "guid": f"{source['name']}::{guid}",
        "person": source["person"],
        "source_name": source["name"],
        "source_type": source["type"],
        "title": title,
        "link": entry.get("link", ""),
        "published": published,
        "summary": summary,
        "has_full_text": has_full_text,
        "first_seen_at": datetime.now(timezone.utc).isoformat(),
        "content": extract_body(title, entry) if rankable else None,
    }


def wanted_categories(source, entry):
    """配了include_categories的源，只收带白名单分类标签的条目(OpenAI的feed靠这个滤掉客户案例)；
    配了include_authors的源，只收这几位作者的。"""
    authors = source.get("include_authors")
    if authors and entry.get("author") not in authors:
        return False   # 多人合写的博客只收这个人的(Aboard的feed里还有Rich Ziade)
    allowed = source.get("include_categories")
    if not allowed:
        return True
    return any(tag.get("term") in allowed for tag in entry.get("tags", []))


def parse_feed(url):
    """feedparser直连抓取；它内置的urllib抛异常时(而不是返回bozo)，改用requests取回再交给它解析。

    2026-11-25 接Benedict Evans时踩到：他的Squarespace feed有430KB，feedparser走urllib
    每次都在中途IncompleteRead，curl和requests却能完整拿到。而且feedparser.parse对这种网络
    异常是直接抛出、不包进bozo——没有这层兜底，一个源断线就让整个fetch_all崩掉、所有源都没抓成。
    """
    try:
        return feedparser.parse(url)
    except Exception:
        resp = requests.get(url, timeout=60, headers={"User-Agent": "dailyDigest-fetch/1.0"})
        resp.raise_for_status()
        return feedparser.parse(resp.content)


def fetch_all():
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    total_new = 0
    failed = []
    for source in SOURCES:
        if "listing_urls" in source:
            # 没有RSS的源，见listing_scraper.py文件头
            def is_known(url, name=source["name"]):
                return conn.execute("SELECT 1 FROM items WHERE guid = ?", (f"{name}::{url}",)).fetchone() is not None
            try:
                entries = scrape_listing(source, is_known)
            except ListingError as e:
                print(f"[FAIL] {source['name']} — {e}")
                failed.append(source["name"])
                continue
        else:
            try:
                parsed = parse_feed(source["url"])
            except Exception as e:
                print(f"[FAIL] {source['name']} ({source['url']}) — {type(e).__name__}: {e}")
                failed.append(source["name"])
                continue
            if parsed.bozo and not parsed.entries:
                print(f"[FAIL] {source['name']} ({source['url']}) — {parsed.bozo_exception}")
                failed.append(source["name"])
                continue
            entries = parsed.entries

        new_count = 0
        for entry in entries:
            if not wanted_categories(source, entry):
                continue
            record = normalize_entry(source, entry)
            cur = conn.execute(
                "SELECT 1 FROM items WHERE guid = ?", (record["guid"],)
            )
            if cur.fetchone() is not None:
                continue  # 已经见过,跳过
            conn.execute(
                """INSERT INTO items
                   (guid, person, source_name, source_type, title, link, published, summary, has_full_text, first_seen_at, content)
                   VALUES (:guid, :person, :source_name, :source_type, :title, :link, :published, :summary, :has_full_text, :first_seen_at, :content)""",
                record,
            )
            new_count += 1
        conn.commit()
        total_new += new_count
        print(f"[OK] {source['name']}: {len(entries)}条 in feed, {new_count}条新增")

    conn.close()
    print(f"\n共新增 {total_new} 条")
    if failed:
        print(f"共{len(failed)}个源抓取失败: {failed}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    fetch_all()
