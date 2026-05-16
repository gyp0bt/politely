"""衆議院議案DB スクレイパ。

- 一覧ページ: shugiin.go.jp/internet/itdb_gian.nsf/html/gian/kaiji{session}.htm
- 詳細ページ: 同 /keika/{ID}.htm
- 文字コード: Shift_JIS
- 議案種類: 閣法 (内閣提出) / 衆法 (衆議院議員提出) / 参法 (参議院議員提出)
- 主管省は keika ページに無いので、付託委員会名から推定する (COMMITTEE_TO_MINISTRY)。

参議院議案DBは独自構造のため v2 でカバー予定 (現状 shugiin DB が参法も含めて掲載しているのでカバー範囲は広い)。
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
from typing import Iterable

from ppp.parties import split_parties
from ppp.shugiin import polite_sleep
from ppp.graph import bill_id

BASE_LIST = "https://www.shugiin.go.jp/internet/itdb_gian.nsf/html/gian/kaiji{session}.htm"
USER_AGENT = "ppp-research-bot/0.1 (gian collector)"

# 付託委員会名 → 主管省 マッピング (best-effort)
COMMITTEE_TO_MINISTRY: dict[str, str] = {
    "内閣": "内閣府",
    "総務": "総務省",
    "法務": "法務省",
    "外務": "外務省",
    "財務金融": "財務省",
    "文部科学": "文部科学省",
    "厚生労働": "厚生労働省",
    "農林水産": "農林水産省",
    "経済産業": "経済産業省",
    "国土交通": "国土交通省",
    "環境": "環境省",
    "安全保障": "防衛省",
    "国家基本政策": "内閣官房",
    "予算": "財務省",
    "決算行政監視": "財務省",
    "議院運営": "衆議院事務局",
    "懲罰": "衆議院事務局",
    "地域活性化・こども政策・デジタル社会形成": "デジタル庁",
    "地方創生": "内閣府",
    "原子力問題": "経済産業省",
    "東日本大震災復興": "復興庁",
    "沖縄及び北方": "内閣府",
    "拉致問題": "内閣官房",
    "消費者問題": "消費者庁",
    "科学技術": "内閣府",
    "災害対策": "内閣府",
    "倫理": "衆議院事務局",
    "政治倫理": "衆議院事務局",
    "政治改革": "衆議院事務局",
    "憲法審査会": "衆議院事務局",
}


def _fetch(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("shift_jis", errors="replace")


_KEIKA_LINK_RE = re.compile(r"keika/([0-9A-Za-z]+)\.htm")
_TAG_RE = re.compile(r"<[^>]+>")
_ROW_RE = re.compile(r"<TR[^>]*>(.*?)</TR>", re.S | re.I)
_CELL_RE = re.compile(r"<TD[^>]*>(.*?)</TD>", re.S | re.I)


def _strip(html: str) -> str:
    s = _TAG_RE.sub("", html)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&")
    s = re.sub(r"[\r\n\t]+", "\n", s)
    return s.strip()


def list_bill_ids(session: int, sleep: bool = True) -> list[str]:
    """セッション議案一覧から keika ページの ID リストを取り出す (重複除去)。"""
    text = _fetch(BASE_LIST.format(session=session))
    if sleep:
        polite_sleep(0.5, 1.5)
    ids: list[str] = []
    seen: set[str] = set()
    for m in _KEIKA_LINK_RE.finditer(text):
        kid = m.group(1)
        if kid not in seen:
            seen.add(kid)
            ids.append(kid)
    return ids


_DATE_ERA_RE = re.compile(r"(令和|平成|昭和|大正|明治)\s*(\d{1,3})年\s*(\d{1,2})月\s*(\d{1,2})日")
_ERA_OFFSET = {"令和": 2018, "平成": 1988, "昭和": 1925, "大正": 1911, "明治": 1867}


def _parse_japanese_date(s: str) -> str | None:
    """『令和7年1月24日』→ '2025-01-24' に変換 (見つからなければ None)。"""
    m = _DATE_ERA_RE.search(s.replace("　", " "))
    if not m:
        return None
    era, y, mo, d = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
    year = _ERA_OFFSET[era] + y
    return f"{year:04d}-{mo:02d}-{d:02d}"


_SUBMITTER_NAME_RE = re.compile(r"[一-龥々ぁ-んァ-ヶー]{2,12}　[一-龥々ぁ-んァ-ヶー]{1,10}")


def _parse_submitter(field: str) -> list[dict]:
    """『森田　俊和君外十二名』→ [{name:'森田俊和', role:'代表提出者'}]
    『内閣』→ [] (内閣提出は議員提出者なし)
    『○○委員長』→ [{name:'○○委員長', role:'委員長提出'}]
    """
    f = field.strip()
    if not f:
        return []
    if f == "内閣":
        return []
    if "委員長" in f:
        name_m = re.search(r"([一-龥々ぁ-んァ-ヶー]{2,12}[　 ][一-龥々ぁ-んァ-ヶー]{1,10})", f)
        nm = name_m.group(1).replace("　", "").replace(" ", "") if name_m else f
        return [{"name": nm, "role": "委員長提出"}]
    out: list[dict] = []
    # 「君外…名」のような部分を切り出してから名前抽出
    f2 = re.sub(r"君外[^、,。]*名", " ", f)
    for i, m in enumerate(_SUBMITTER_NAME_RE.finditer(f2)):
        name = m.group(0).replace("　", "")
        # 末尾の「君」(敬称) を除去 — regex の最長一致で「耕平君」まで取られた場合の救済
        if name.endswith("君"):
            name = name[:-1]
        role = "代表提出者" if i == 0 else "共同提出者"
        out.append({"name": name, "role": role})
    return out


def _committee_to_ministry(committee_name: str | None) -> str | None:
    if not committee_name:
        return None
    name = committee_name.strip()
    name = name.replace("委員会", "").replace("特別", "").strip()
    for key, ministry in COMMITTEE_TO_MINISTRY.items():
        if key in name or name in key:
            return ministry
    return None


def parse_keika(keika_id: str, session_no: int, sleep: bool = True) -> dict | None:
    """keika/{ID}.htm を取得し、法案 1 件分の dict を返す。"""
    url = f"https://www.shugiin.go.jp/internet/itdb_gian.nsf/html/gian/keika/{keika_id}.htm"
    text = _fetch(url)
    if sleep:
        polite_sleep(0.5, 1.5)
    # 縦長 2 列表をパースし {項目: 内容} の dict を作る
    fields: dict[str, str] = {}
    for tr in _ROW_RE.findall(text):
        cells = _CELL_RE.findall(tr)
        if len(cells) < 2:
            continue
        key = _strip(cells[0]).strip()
        val = _strip(cells[1]).strip()
        if key and val and key not in fields:
            fields[key] = val
    if not fields:
        return None
    kind = fields.get("議案種類")
    submit_round = fields.get("議案提出回次") or str(session_no)
    bnum = fields.get("議案番号")
    title = fields.get("議案件名")
    if not (kind and bnum and title):
        return None
    bid = bill_id(submit_round, kind, bnum)

    # 提出日: 衆議院議案受理年月日 か 衆議院予備審査議案受理年月日
    submitted_raw = (
        fields.get("衆議院議案受理年月日")
        or fields.get("衆議院予備審査議案受理年月日")
        or ""
    )
    submitted = _parse_japanese_date(submitted_raw)

    # 採決日 / 結果: 衆議院審議終了年月日／衆議院審議結果
    voted_raw = fields.get("衆議院審議終了年月日／衆議院審議結果") or ""
    voted_date = _parse_japanese_date(voted_raw)
    # スラッシュ後ろの結果ワード (改行/全角空白を含む可能性)
    parts = re.split(r"／", voted_raw)
    result = parts[-1].strip() if len(parts) >= 2 else None
    if result == "":
        result = None
    if not result:
        # 審査終了 (本会議に上がらず委員会で完結) の場合のフォールバック
        review_raw = fields.get("衆議院審査終了年月日／衆議院審査結果") or ""
        review_date = _parse_japanese_date(review_raw)
        rparts = re.split(r"／", review_raw)
        if len(rparts) >= 2 and rparts[-1].strip():
            result = rparts[-1].strip()
            voted_date = voted_date or review_date

    # 付託委員会 → 主管省 (閣法のみ意味あり)
    committee = None
    com_field = fields.get("衆議院付託年月日／衆議院付託委員会") or ""
    com_m = re.search(r"／\s*(.+)$", com_field, re.M)
    if com_m:
        committee = com_m.group(1).strip()
    ministries: list[str] = []
    if kind == "閣法":
        mn = _committee_to_ministry(committee)
        if mn:
            ministries = [mn]

    # 提出者
    submitters = _parse_submitter(fields.get("議案提出者", ""))

    # 状態 (status)
    status = fields.get("審議状況") or None

    return {
        "id": bid,
        "kind": kind,
        "title": title,
        "session_no": int(submit_round),
        "bill_no": int(bnum) if bnum.isdigit() else bnum,
        "status": status,
        "submitted_date": submitted,
        "voted_date": voted_date,
        "result": result,
        "source_url": url,
        "submitters": submitters,
        "ministries": ministries,
        "committee": committee,
        "submitter_party": fields.get("議案提出会派"),
        "submitter_parties": split_parties(fields.get("議案提出会派")),
    }


def collect_session(session: int) -> Iterable[dict]:
    """指定会期の全議案を keika 経由でフェッチして yield。"""
    ids = list_bill_ids(session)
    for kid in ids:
        try:
            d = parse_keika(kid, session)
            if d:
                yield d
        except Exception as e:  # noqa: BLE001
            yield {"_error": str(e), "_keika_id": kid, "session": session}
