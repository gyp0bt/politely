"""政党名の正規化辞書 + ユーティリティ。

党名の表記ゆれを 1 つの canonical 名に集約する。RAN_IN.party / VOTED.party /
Bill.submitter_parties すべてに適用。

エイリアス追加は PARTY_ALIASES を編集する。長い alias から完全一致で評価し、
最後の手段として 3 文字以上の alias の部分一致で寄せる。

複数会派の連名文字列を扱うために split_parties() も提供 (";" "；" "、" "," 区切り)。
"""

from __future__ import annotations

import re

PARTY_ALIASES: dict[str, list[str]] = {
    "自由民主党": ["自由民主党", "自由民主党・無所属の会", "自民党", "自民"],
    "立憲民主党": [
        "立憲民主党・無所属", "立憲民主・社民・無所属", "立憲民主・社民",
        "立憲民主党", "立憲民主", "立憲", "立民",
    ],
    "公明党": ["公明党", "公明"],
    "日本維新の会": [
        "日本維新の会・教育無償化を実現する会", "日本維新の会", "維教", "維新",
    ],
    "国民民主党": [
        "国民民主党・無所属クラブ", "国民民主党・新緑風会",
        "国民民主党", "国民", "民主",
    ],
    "日本共産党": ["日本共産党", "共産党", "共産"],
    "れいわ新選組": ["れいわ新選組", "れいわ", "れ新"],
    "社民党": ["社会民主党", "社民党", "社民"],
    "参政党": ["参政党", "参政"],
    "日本保守党": ["日本保守党", "保守"],
    "チームみらい": ["チームみらい", "みらい", "みら"],
    "減税日本": ["減税日本"],
    "減税保守こども": ["減税保守こども"],
    "教育無償化を実現する会": ["教育無償化を実現する会"],
    "有志の会": ["有志の会"],
    "中道改革連合": ["中道改革連合・無所属", "中道改革連合", "中道"],
    "沖縄の風": ["沖縄の風", "沖縄"],
    "ＮＨＫ党": ["ＮＨＫから国民を守る党", "NHKから国民を守る党", "ＮＨＫ党", "NHK党"],
    "無所属": ["無所属", "無", "無所属の会", "各派に属しない議員"],
}

_ALIAS_INDEX: list[tuple[str, str]] = sorted(
    [(alias, canonical) for canonical, aliases in PARTY_ALIASES.items() for alias in aliases],
    key=lambda x: -len(x[0]),
)

_SPLIT_RE = re.compile(r"[;；,、]\s*")
_WS_RE = re.compile(r"[\s　]+")


def normalize_party(raw: str | None) -> str | None:
    """党名を canonical 名に変換する。

    完全一致のみ (PARTY_ALIASES に列挙した alias とのみ照合)。
    部分一致は誤ヒット ("ＮＨＫから国民を守る党"→"国民民主党" 等) が起きるため不採用。
    マッチしなければ整形後の文字列をそのまま返す。

    入力が ";" / "；" を含む連名文字列の場合は normalize 不能のため素通し
    (呼び出し側は split_parties() を先に通すこと)。
    """
    if not raw:
        return raw
    s = _WS_RE.sub("", raw)
    if ";" in s or "；" in s:
        return s
    for alias, canonical in _ALIAS_INDEX:
        if s == alias:
            return canonical
    return s


def split_parties(field: str | None) -> list[str]:
    """『立憲民主党・無所属; れいわ新選組; 日本共産党』を [立憲民主党, れいわ新選組, 日本共産党] に分割。"""
    if not field:
        return []
    parts = _SPLIT_RE.split(field)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        n = normalize_party(p)
        if n and n not in seen:
            out.append(n)
            seen.add(n)
    return out
