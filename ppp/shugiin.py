"""衆議院 国会会議録API + 記名投票パーサ。

API: https://kokkai.ndl.go.jp/api/meeting （仕様: https://kokkai.ndl.go.jp/api.html）

記名投票の結果は本会議議事録の speech 本文中に以下の形で埋め込まれている:
  - 「○議長 … 投票総数N 可とする者（白票）N 否とする者（青票）N」（票数）
  - 「右の結果、SUBJECT は 可決/否決 …」
  - 「SUBJECT を可とする議員の氏名 [名簿]」
  - 「否とする議員の氏名 [名簿]」
"""

from __future__ import annotations

import json
import random
import re
import time
import urllib.parse
import urllib.request

API_ENDPOINT = "https://kokkai.ndl.go.jp/api/meeting"
USER_AGENT = "ppp-research-bot/0.1 (kokkai roll-call collector)"


def polite_sleep(min_s: float = 1.0, max_s: float = 3.0) -> None:
    time.sleep(random.uniform(min_s, max_s))


def fetch_json(url: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_meetings(
    keyword: str = "記名投票",
    house: str = "衆議院",
    meeting: str = "本会議",
    maximum_records: int = 10,
    start_record: int = 1,
    date_from: str | None = None,
    date_until: str | None = None,
) -> dict:
    params: dict[str, str | int] = {
        "nameOfHouse": house,
        "nameOfMeeting": meeting,
        "any": keyword,
        "maximumRecords": maximum_records,
        "startRecord": start_record,
        "recordPacking": "json",
    }
    if date_from:
        params["from"] = date_from
    if date_until:
        params["until"] = date_until
    url = f"{API_ENDPOINT}?{urllib.parse.urlencode(params)}"
    return fetch_json(url)


# --- 漢数字パース ---

_KANJI_DIGIT = {ch: i + 1 for i, ch in enumerate("一二三四五六七八九")}
_KANJI_DIGIT["〇"] = 0
_KANJI_DIGIT["零"] = 0


def kanji_to_int(s: str) -> int | None:
    if not s:
        return None
    digits = s.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if digits.isdigit():
        return int(digits)
    total = 0
    section = 0
    digit = 0
    for ch in s:
        if ch in _KANJI_DIGIT:
            digit = _KANJI_DIGIT[ch]
        elif ch == "十":
            section += digit * 10 if digit else 10
            digit = 0
        elif ch == "百":
            section += digit * 100 if digit else 100
            digit = 0
        elif ch == "千":
            section += digit * 1000 if digit else 1000
            digit = 0
        elif ch == "万":
            total += (section + digit) * 10000
            section = 0
            digit = 0
    result = total + section + digit
    return result if result > 0 else None


# --- 氏名パーサ ---
# 衆議院議事録の氏名一覧は固定幅で整形され、
#   - 名前内のパディング: 全角空白1〜3個
#   - 名前間の区切り: "君" + 全角空白3個 or 改行
# となっている。「君」で分割し、各ピースから余分な前置きとパディングを除けば氏名が得られる。

_NAME_TOKEN_RE = re.compile(r"^[一-龥々ぁ-んァ-ヶー]{2,12}$")
_NAME_EXCLUDE_KEYWORDS = (
    "氏名", "結果", "議長", "議員", "投票", "○", "右の", "に投票",
    "決議", "決定", "報告", "可決", "否決",
)


def parse_names(block: str) -> list[str]:
    """テキストブロックから「〜君」で終わる氏名を抽出して返す。"""
    names: list[str] = []
    pieces = block.split("君")
    for piece in pieces[:-1]:
        cleaned = re.sub(r"^[\s　]+", "", piece)
        if any(k in cleaned for k in _NAME_EXCLUDE_KEYWORDS):
            continue
        cleaned = cleaned.replace("　", "").strip()
        if not _NAME_TOKEN_RE.fullmatch(cleaned):
            continue
        names.append(cleaned)
    return names


# --- 投票抽出 ---

_RESULT_RE = re.compile(r"右の結果、(.+?)は(可決|否決|成立)")
_FOR_HEADER_RE = re.compile(r"(.+?)を可とする(?:議員|諸君)の氏名", re.DOTALL)
_AGAINST_HEADER_RE = re.compile(r"否とする(?:議員|諸君)の氏名")
_PM_SPLIT_RE = re.compile(r"([^\n　○\s（）]+?)君に投票した者の氏名[　\s]*")

_COUNT_NUM = r"([〇零一二三四五六七八九十百千万０-９0-9]+)"
_TOTAL_RE = re.compile(r"投票総数[\s　]*" + _COUNT_NUM)
_FOR_COUNT_RE = re.compile(r"可とする者[（(]白票[）)][\s　]*" + _COUNT_NUM)
_AGAINST_COUNT_RE = re.compile(r"否とする者[（(]青票[）)][\s　]*" + _COUNT_NUM)


def _split_pm_candidates(text: str) -> list[tuple[str, list[str]]]:
    """PM指名本文を候補ごとに分割し、(候補名, 投票者氏名リスト) を返す。"""
    parts = _PM_SPLIT_RE.split(text)
    out: list[tuple[str, list[str]]] = []
    end_markers = ("\n○", "○議長", "○副議長", "\n――", "\n　　　　――")
    for i in range(1, len(parts), 2):
        cand = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        cut = len(body)
        for em in end_markers:
            idx = body.find(em)
            if idx >= 0:
                cut = min(cut, idx)
        out.append((cand, parse_names(body[:cut])))
    return out


def extract_votes(meeting: dict) -> list[dict]:
    """会議JSONから記名投票を抽出。

    各投票は {subject, result, vote_kind, vote_total, for/against_count,
    for/against_members[], speech_order} の dict。
    """
    speeches = sorted(meeting.get("speechRecord", []), key=lambda s: s.get("speechOrder", 0))
    votes: list[dict] = []

    for i, sp in enumerate(speeches):
        text = sp.get("speech", "")
        is_bill_vote = "を可とする議員の氏名" in text or "を可とする諸君の氏名" in text
        is_pm_vote = "に投票した者の氏名" in text
        if not (is_bill_vote or is_pm_vote):
            continue

        prev_text = speeches[i - 1].get("speech", "") if i > 0 else ""
        total_m = _TOTAL_RE.search(prev_text)
        for_m = _FOR_COUNT_RE.search(prev_text)
        against_m = _AGAINST_COUNT_RE.search(prev_text)
        total = kanji_to_int(total_m.group(1)) if total_m else None
        speech_order = sp.get("speechOrder")

        if is_pm_vote:
            for cand, voters in _split_pm_candidates(text):
                votes.append(
                    {
                        "subject": f"内閣総理大臣指名: {cand}",
                        "result": "指名",
                        "vote_kind": "pm_designation",
                        "vote_total": total,
                        "for_count": len(voters),
                        "against_count": None,
                        "for_members": voters,
                        "against_members": [],
                        "for_members_n": len(voters),
                        "against_members_n": 0,
                        "speech_order": speech_order,
                    }
                )
            continue

        for_match = _FOR_HEADER_RE.search(text)
        if not for_match:
            continue
        rm = _RESULT_RE.search(text)
        if rm:
            subject = rm.group(1).strip()
            result: str | None = rm.group(2)
        else:
            subject = for_match.group(1).strip().splitlines()[-1].strip()
            result = None
        after_for = text[for_match.end():]
        ag_match = _AGAINST_HEADER_RE.search(after_for)
        for_block = after_for[: ag_match.start()] if ag_match else after_for
        for_names = parse_names(for_block)
        against_names = parse_names(after_for[ag_match.end():]) if ag_match else []

        votes.append(
            {
                "subject": subject,
                "result": result,
                "vote_kind": "bill_or_resolution",
                "vote_total": total,
                "for_count": kanji_to_int(for_m.group(1)) if for_m else None,
                "against_count": kanji_to_int(against_m.group(1)) if against_m else None,
                "for_members": for_names,
                "against_members": against_names,
                "for_members_n": len(for_names),
                "against_members_n": len(against_names),
                "speech_order": speech_order,
            }
        )

    return votes


def collect_latest(
    max_meetings: int = 5,
    house: str = "衆議院",
    meeting: str = "本会議",
) -> dict | None:
    """直近の本会議から記名投票を含むものを探し、最新の1件を返す (試行用)。"""
    start = 1
    fetched = 0
    while fetched < max_meetings:
        page_size = min(max_meetings - fetched, 10)
        data = fetch_meetings(
            house=house,
            meeting=meeting,
            maximum_records=page_size,
            start_record=start,
        )
        records = data.get("meetingRecord", [])
        if not records:
            break
        for rec in records:
            votes = extract_votes(rec)
            if votes:
                return {
                    "meeting": {
                        "issueID": rec.get("issueID"),
                        "session": rec.get("session"),
                        "nameOfHouse": rec.get("nameOfHouse"),
                        "nameOfMeeting": rec.get("nameOfMeeting"),
                        "issue": rec.get("issue"),
                        "date": rec.get("date"),
                        "meetingURL": rec.get("meetingURL"),
                    },
                    "votes": votes,
                }
            fetched += 1
            if fetched >= max_meetings:
                break
        next_pos = data.get("nextRecordPosition")
        if not next_pos:
            break
        start = int(next_pos)
        polite_sleep()
    return None
