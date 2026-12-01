"""
导出"最近N天"视图，供"7日内关注"页面(docs/index.html)用：
- docs/data/recent.json   —— 去重后的单一列表，每条带`tracks`字段(命中了AI/锚点里的哪个/哪些，
  以及各自的tier)，最近RECENT_WINDOW_DAYS天
- docs/data/x_recent.json —— X来源，扁平列表，不限tier，最近RECENT_WINDOW_DAYS天

2026-08-15定案的统一规则(替代之前的flow/feature分类)：
- 不管来源是谁，high/medium都能进recent.json——不再有"这个人算不算flow"的判断。
- 例外：config.HIGH_ONLY_PERSONS里的人(目前只有Simon Willison)，medium档不展示(更新太勤，
  量太大)，且他们在每个track的high档也设了数量上限(HIGH_ONLY_PERSON_LIMIT)，避免一个人
  占满整个板块。
- X单独一份扁平列表，不限tier——用户要的是"知道更新了、大概聊了什么"，不是被优先级过滤掉
  的精选，所以X每条都要有digest_summary(哪怕low)。
  例外(2026-10-23)：config.X_HIGH_ONLY_PERSONS里的人量太大，X只展示三个track任一判high的。

2026-08-16追加两条：
- HIGH_ONLY_PERSONS里的人，发布在HIGH_ONLY_RECENT_DAYS天以内的内容不分tier全部展示(哪怕
  low)，超过这个窗口才收紧回"只看high档"——用户想第一时间看到他们的动态，不想被判断结果挡住。
- `excluded_reason`不为空的条目，不管来源/tier，一律不展示——给内容主题层面的排除用(比如
  Ray Dalio重复的principles语录、跟工作无关的个人生活动态)，判断标准见RANKING_CRITERIA.md，
  由排序时的Claude Code现场判断，不是关键词硬匹配。

2026-08-15追加：同一条内容如果AI/锚点两个track都命中，只出现一次，`tracks`字段里带两条
(而不是像之前那样在两个独立的track区块里各出现一次)——前端用这个字段在卡片右上角画track徽章。

跟export_json.py(月度归档)是互补关系：recent.json里的high档内容，同一条也会出现在月度归档里
(那边是永久归档，这里是"最近发生了什么"的快速脉冲，两者用途不同，不冲突)。
"""

import argparse
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sources import SOURCES, X_SOURCES
from config import (
    ALWAYS_ARCHIVE_PERSONS, COMPANY_PERSONS, DB_PATH, HIGH_ONLY_PERSON_LIMIT, HIGH_ONLY_PERSONS,
    HIGH_ONLY_RECENT_DAYS, RECENT_WINDOW_DAYS, X_HIGH_ONLY_PERSONS,
)
from new_flags import load_prev_items, mark_new


OUT_DIR = Path("docs/data")
X_HANDLES = {s["person"]: s["x_username"] for s in X_SOURCES}
TRACKS = (("ai", "ai_tier", "ai_reason"), ("anchor", "anchor_tier", "anchor_reason"),
          ("eval", "eval_tier", "eval_reason"))


PAYWALL_SOURCES = {s["name"] for s in SOURCES if s.get("paywall_teaser_re")}


def best_tier(ai_tier, anchor_tier):
    order = {"high": 0, "medium": 1, "low": 2}
    tiers = [t for t in (ai_tier, anchor_tier) if t]
    return min(tiers, key=lambda t: order.get(t, 9)) if tiers else "low"


def export(pipeline_run=False):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    cutoff = (datetime.now(timezone.utc) - timedelta(days=RECENT_WINDOW_DAYS)).isoformat()
    high_only_recent_cutoff = (datetime.now(timezone.utc) - timedelta(days=HIGH_ONLY_RECENT_DAYS)).isoformat()

    recent_items = []
    high_only_counts = defaultdict(int)  # (track_name, person) -> 已经放了几条

    for row in conn.execute("""
        SELECT * FROM items
        WHERE published >= ? AND ranked_at IS NOT NULL AND source_type != 'x'
          AND excluded_reason IS NULL
        ORDER BY published DESC
    """, (cutoff,)):
        person = row["person"]
        high_only = person in HIGH_ONLY_PERSONS
        high_only_recent = high_only and row["published"] >= high_only_recent_cutoff

        tracks = []
        for track_name, tier_field, reason_field in TRACKS:
            tier = row[tier_field]
            if high_only_recent and track_name != "eval":
                # HIGH_ONLY_RECENT_DAYS天以内：不分tier全部展示，low档保底显示成medium
                # (不覆盖数据库里真实的判断结果，只是展示层的下限)。
                #
                # **eval不参加这个保底**(2026-09-12)：eval命中与否决定这条进不进公开站
                # (见export_public.py)，把low抬成medium等于凭空给他编一个"这是测试内容"的
                # 判断，结果是HIGH_ONLY_PERSONS的当日内容会被整批挡在公开站外——实测过，
                # 公开站当场少掉一半。展示层的下限只能动展示，不能动外传的闸门。
                tracks.append({
                    "track": track_name, "tier": tier if tier in ("high", "medium") else "medium",
                    "reason": row[reason_field] or "",
                })
                continue
            if tier not in ("high", "medium"):
                continue
            if high_only and tier == "medium":
                continue
            if high_only and tier == "high":
                key = (track_name, person)
                if high_only_counts[key] >= HIGH_ONLY_PERSON_LIMIT:
                    continue
                high_only_counts[key] += 1
            tracks.append({"track": track_name, "tier": tier, "reason": row[reason_field] or ""})

        if row["person"] in ALWAYS_ARCHIVE_PERSONS:
            # 用户要求这些人的内容默认高优先级(2026-10-23)：不管判成什么，锚点track一律展示成high，
            # 排在ai后面(前端按tracks顺序画标签)。只动展示层，不覆盖数据库里的真实判断结果。
            tracks = [t for t in tracks if t["track"] != "anchor"]
            tracks.insert(1 if tracks and tracks[0]["track"] == "ai" else 0, {
                "track": "anchor", "tier": "high",
                "reason": row["anchor_reason"] or f"{row['person']}，用户要求默认高优先级",
            })

        if not tracks:
            continue

        recent_items.append({
            "person": row["person"],
            "title": row["title"],
            "link": row["link"],
            "date": row["published"][:10] if row["published"] else None,
            "first_seen": row["first_seen_at"],
            "source_type": row["source_type"],
            "summary": row["digest_summary"],
            "tracks": tracks,
            # 三条轨道的原始等级(含low)，页面标签和用户标注用(2026-11-14)。
            # tracks里只留了medium/high、而且ALWAYS_ARCHIVE_PERSONS的锚点被抬成了high；
            # 这里是数据库里的真实判断。公开站按PUBLIC_ITEM_FIELDS白名单导出，不会带出这个字段。
            "tiers": {"ai": row["ai_tier"], "anchor": row["anchor_tier"], "eval": row["eval_tier"]},
            # 大公司的条目：私有站 Recent 页不显示(只在「大公司」页)；公开站照常(白名单不带这个字段)
            "is_company": row["person"] in COMPANY_PERSONS,
            # 付费文(feed里只有开头)，页面上标Paid。只对配了paywall_teaser_re的源算数——别的源
            # has_full_text=0只是feed本来不给正文(比如OpenAI)，不代表要付费(2026-12-01)。
            "paywalled": row["source_name"] in PAYWALL_SOURCES and not row["has_full_text"],
        })

    recent_items.sort(key=lambda i: i["date"], reverse=True)

    x_items = []
    for row in conn.execute("""
        SELECT * FROM items
        WHERE published >= ? AND ranked_at IS NOT NULL AND source_type = 'x'
          AND excluded_reason IS NULL
        ORDER BY published DESC
    """, (cutoff,)):
        if row["person"] in X_HIGH_ONLY_PERSONS and "high" not in (
                row["ai_tier"], row["anchor_tier"], row["eval_tier"]):
            continue
        x_items.append({
            "person": row["person"],
            "title": row["title"],
            "link": row["link"],
            "date": row["published"][:10] if row["published"] else None,
            "first_seen": row["first_seen_at"],
            "source_type": row["source_type"],
            "summary": row["digest_summary"],
            "tier": best_tier(row["ai_tier"], row["anchor_tier"]),
            # 推文原话(去掉末尾的 t.co 短链)和账号名，页面上做成"引语"、显示头像用(2026-11-14)
            "text": re.sub(r"\s*https://t\.co/\S+", "", row["summary"] or "").strip(),
            "handle": X_HANDLES.get(row["person"]),
        })

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    recent_path = OUT_DIR / "recent.json"
    x_path = OUT_DIR / "x_recent.json"
    # 高亮=跟上一份导出比这次才新出现的(见new_flags.py)，所以要赶在覆盖之前先读旧文件
    # pipeline_run=True(完整跑批)时，这次没新增就把上一批的高亮灭掉；手动重跑export则保留
    preserve = not pipeline_run
    mark_new(recent_items, load_prev_items(recent_path), preserve_when_empty=preserve)
    mark_new(x_items, load_prev_items(x_path), preserve_when_empty=preserve)

    recent_path.write_text(json.dumps({"items": recent_items}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {recent_path} — {len(recent_items)}条 (最近{RECENT_WINDOW_DAYS}天)")

    x_path.write_text(json.dumps({"items": x_items}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {x_path} — {len(x_items)}条 (最近{RECENT_WINDOW_DAYS}天)")

    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pipeline-run", action="store_true",
        help="这次是完整跑了一遍digest管线(抓取+排序)，不是手动重跑导出。"
             "带上它，这次没抓到新内容时会把上一批的'刚更新'高亮灭掉。",
    )
    export(pipeline_run=parser.parse_args().pipeline_run)
