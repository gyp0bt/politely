"""Vote.subject のキーワード分類ルールと適用ロジック。

カテゴリは上から順に判定 (最初にマッチしたものを採用)。永続化先は Neo4j。
"""

from __future__ import annotations

from collections import Counter

from ppp.graph import iter_vote_subjects, set_vote_categories

# (category, keywords) — 上から優先
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("pm_designation", ("内閣総理大臣指名",)),
    ("no_confidence", ("内閣不信任", "不信任決議", "議長不信任", "副議長不信任")),
    ("dismissal", ("解任決議",)),
    ("budget", ("予算外", "補正予算", "決算", "予備費", "歳入歳出", "予算総則")),
    ("security", (
        "安全保障", "防衛", "自衛隊", "サイバー防御",
        "重要影響事態", "周辺事態", "在日米軍", "ACSA", "物品又は役務の相互の提供",
    )),
    ("political_funds", ("政治資金", "公職選挙", "政党助成")),
    ("tax", ("税法", "租税", "関税", "印紙税", "消費税", "所得税", "法人税", "歳入の確保")),
    ("energy", (
        "エネルギー", "電気事業", "脱炭素", "ＧＸ", "GX",
        "再生可能", "原子力", "省エネ", "資源", "石油",
    )),
    ("digital", (
        "ＡＩ", "AI", "人工知能", "デジタル", "個人情報", "マイナンバー",
        "電気通信", "プラットフォーム", "サイバーセキュリティ", "番号の利用",
        "電波法", "放送法",
    )),
    ("immigration", ("入管", "難民", "外国人", "入国管理", "在留")),
    ("healthcare", (
        "医療", "保険", "介護", "年金", "薬機",
        "感染症", "母子保健", "国民健康", "厚生年金", "高齢者",
        "社会保障", "健康", "公衆衛生",
    )),
    ("labor", ("労働", "働き方", "雇用", "労使", "労組")),
    ("foreign_affairs", ("条約", "協定", "議定書", "国際連合", "ＯＤＡ", "ODA")),
    ("criminal_justice", ("刑法", "刑事", "検察", "テロ", "共謀", "犯罪", "監獄", "更生保護")),
    ("agriculture", ("農業", "漁業", "畜産", "森林", "農地", "食品", "卸売市場")),
    ("education", ("教育", "学校", "学術", "大学", "研究", "教員")),
    ("disaster", ("災害", "防災", "復興", "原発事故")),
    ("transportation", ("運送", "鉄道", "船舶", "航空", "道路", "海運", "港湾")),
    ("housing_land", ("住宅", "建築", "都市", "土地", "宅地")),
    ("welfare", ("生活保護", "障害者", "児童", "母子", "貧困")),
]

PROCEDURAL = ("no_confidence", "dismissal", "budget", "pm_designation")


def classify(subject: str | None) -> str:
    if not subject:
        return "other_policy"
    for category, keywords in RULES:
        if any(kw in subject for kw in keywords):
            return category
    return "other_policy"


def categorize_all(driver) -> dict[str, int]:
    """全 Vote ノードの subject を分類し category と OF_CATEGORY 関係を更新。"""
    id_to_cat: dict[str, str] = {}
    counter: Counter[str] = Counter()
    for vid, subject in iter_vote_subjects(driver):
        cat = classify(subject)
        id_to_cat[vid] = cat
        counter[cat] += 1
    set_vote_categories(driver, id_to_cat)
    return dict(counter)
