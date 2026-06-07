"""数据迁移脚本：两级标签体系
1. 从 raw_json._raw_item 回填 spec_id 和 dimensions
2. 删除无 raw_json 的测试数据
3. 为现有标签推断 tag_category（L1）
4. 清除旧标签以备 LLM 重新提取
"""
import json
import sqlite3
import sys

DB_PATH = "data/autohome.db"


def migrate():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    # Ensure tag_category column exists
    c.execute("PRAGMA table_info(review_tags)")
    cols = [row[1] for row in c.fetchall()]
    if "tag_category" not in cols:
        c.execute("ALTER TABLE review_tags ADD COLUMN tag_category TEXT DEFAULT NULL")
        conn.commit()
        print("[OK] Added tag_category column")

    # 1. Backfill spec_id and dimensions from _raw_item
    c.execute("SELECT review_id, raw_json FROM owner_reviews WHERE raw_json IS NOT NULL AND (spec_id IS NULL OR dimensions IS NULL)")
    rows = c.fetchall()
    backfilled = 0
    for row in rows:
        rj = json.loads(row["raw_json"]) if isinstance(row["raw_json"], str) else row["raw_json"]
        raw_item = rj.get("_raw_item")
        if not raw_item:
            # Try to get dimensions from parsed raw_json
            dims = rj.get("dimensions")
            if dims and isinstance(dims, dict) and len(dims) > 0:
                c.execute("UPDATE owner_reviews SET dimensions = ? WHERE review_id = ? AND dimensions IS NULL",
                          (json.dumps(dims, ensure_ascii=False), row["review_id"]))
                backfilled += 1
            continue

        spec_id = str(raw_item.get("specid", "")) if raw_item.get("specid") else None
        dimensions = {}
        for s in raw_item.get("scoreList", []):
            name = s.get("name", "")
            value = s.get("value", "")
            try:
                dimensions[name] = int(value)
            except (ValueError, TypeError):
                pass

        updates = {}
        if spec_id:
            updates["spec_id"] = spec_id
        if dimensions:
            updates["dimensions"] = json.dumps(dimensions, ensure_ascii=False)

        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            c.execute(f"UPDATE owner_reviews SET {set_clause} WHERE review_id = ?",
                      list(updates.values()) + [row["review_id"]])
            backfilled += 1

    conn.commit()
    print(f"[OK] Backfilled spec_id/dimensions for {backfilled} reviews")

    # 2. Delete test records (no raw_json, review_id not starting with k_)
    c.execute("SELECT review_id FROM owner_reviews WHERE raw_json IS NULL")
    test_ids = [row[0] for row in c.fetchall()]
    if test_ids:
        c.execute("DELETE FROM review_tags WHERE review_id IN ({})".format(
            ",".join("?" * len(test_ids))), test_ids)
        print(f"[OK] Deleted {c.rowcount} tags for test records")
        c.execute("DELETE FROM owner_reviews WHERE raw_json IS NULL")
        print(f"[OK] Deleted {c.rowcount} test review records")

    # 3. Infer tag_category for existing tags
    CATEGORY_MAP = {
        "空间": ["空间大", "空间小", "空间宽敞", "空间够用", "空间足", "后排宽敞", "后排拥挤", "后备箱大", "后备箱小", "乘坐空间大", "乘坐空间小", "空间不够", "空间充裕", "储物不便", "储物空间小"],
        "外观": ["外观好看", "外观不好看", "颜值高", "颜值低", "外观漂亮", "外观大气", "外观时尚", "外观满意", "外观一般", "造型好看", "造型普通", "车漆薄", "不耐脏"],
        "内饰": ["内饰好", "内饰差", "内饰好看", "内饰精致", "内饰满意", "内饰一般", "用料好", "用料差", "做工精细", "做工粗糙", "质感好", "塑料感强", "异味重", "新车异味", "车内异味"],
        "驾驶感受": ["动力强", "动力弱", "动力足", "动力充沛", "动力不足", "加速快", "提速快", "操控好", "操控差", "操控灵活", "好开", "驾驶感受好", "起步慢", "加速慢", "提速慢"],
        "续航": ["续航长", "续航短", "续航够", "续航满意", "续航扎实", "续航虚", "续航不够", "续航打折", "掉电快", "续航足", "续航表现好", "电耗低", "电耗高", "能耗低", "能耗高", "油耗低", "油耗高"],
        "性价比": ["性价比高", "性价比低", "性价比不错", "价格实惠", "价格贵", "价格高", "值得买", "划算", "减配", "物有所值", "配置不足", "配置缺失", "配置少", "配置低", "配置差", "配置不全", "功能缺失", "优惠少", "赠品少"],
        "舒适": ["舒适性好", "舒适性差", "舒适", "座椅舒服", "座椅舒适", "悬挂软", "悬挂硬", "减震好", "隔音好", "隔音差", "噪音大", "胎噪大", "风噪大", "异响", "颠簸", "静谧性好", "乘坐舒适", "音响效果差"],
        "智能化": ["配置丰富", "配置高", "功能多", "辅助驾驶", "L2", "自适应巡航", "自动泊车", "车机卡顿", "车机流畅", "车机差", "车机体验差", "车机系统差", "车机功能少", "车机应用少", "车机反应慢", "车机软件少", "车机互联差", "车机不稳定", "车机兼容差", "车机落后", "语音识别差", "语音控制差", "智能化差", "智能化高", "智能化不足", "智能化低", "智驾体验差", "安全性高", "安全性好", "缺少哨兵模式", "缺少雷达"],
    }

    CATEGORY_KEYWORDS = {
        "空间": ["空间", "后排", "后备箱", "储物", "后备"],
        "外观": ["外观", "颜值", "造型", "车漆", "漆面"],
        "内饰": ["内饰", "用料", "做工", "异味", "质感", "塑料"],
        "驾驶感受": ["动力", "操控", "加速", "起步", "提速", "驾驶"],
        "续航": ["续航", "能耗", "电耗", "油耗", "充电", "掉电"],
        "性价比": ["性价比", "价格", "配置", "减配", "功能", "优惠", "值得"],
        "舒适": ["舒适", "座椅", "悬挂", "隔音", "噪音", "异响", "音响", "颠簸"],
        "智能化": ["智能", "车机", "语音", "辅助驾驶", "L2", "雷达", "哨兵", "安全"],
    }

    tag_to_cat = {}
    for cat, tags in CATEGORY_MAP.items():
        for t in tags:
            tag_to_cat[t] = cat

    c.execute("SELECT DISTINCT tag_name FROM review_tags WHERE tag_category IS NULL")
    uncategorized = [row[0] for row in c.fetchall()]

    matched = 0
    unmatched = []
    for tag_name in uncategorized:
        cat = tag_to_cat.get(tag_name)
        if not cat:
            for c_name, c_tags in CATEGORY_MAP.items():
                if any(t in tag_name or tag_name in t for t in c_tags):
                    cat = c_name
                    break
        if not cat:
            for c_name, keywords in CATEGORY_KEYWORDS.items():
                if any(kw in tag_name for kw in keywords):
                    cat = c_name
                    break
        if cat:
            c.execute("UPDATE review_tags SET tag_category = ? WHERE tag_name = ? AND tag_category IS NULL",
                      (cat, tag_name))
            matched += c.rowcount
        else:
            unmatched.append(tag_name)

    conn.commit()
    print(f"[OK] Categorized {matched} existing tags")
    if unmatched:
        # Assign remaining to "其他"
        for tag_name in unmatched:
            c.execute("UPDATE review_tags SET tag_category = '其他' WHERE tag_name = ? AND tag_category IS NULL",
                      (tag_name,))
        conn.commit()
        print(f"[OK] Assigned {len(unmatched)} unmatched tags to '其他'")
        print(f"[INFO] Unmatched tags: {unmatched[:20]}")

    # Stats
    c.execute("SELECT COUNT(*) FROM owner_reviews WHERE spec_id IS NOT NULL")
    print(f"\n=== Migration Summary ===")
    print(f"Reviews with spec_id: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM owner_reviews WHERE dimensions IS NOT NULL")
    print(f"Reviews with dimensions: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM review_tags WHERE tag_category IS NOT NULL")
    print(f"Tags with category: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM review_tags WHERE tag_category IS NULL")
    print(f"Tags without category: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM owner_reviews")
    print(f"Total reviews: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM review_tags")
    print(f"Total tags: {c.fetchone()[0]}")

    conn.close()
    print("\nMigration complete.")


if __name__ == "__main__":
    migrate()
