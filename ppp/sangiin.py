"""参議院 押しボタン式投票結果ページをスクレイピング。

データソース:
  - 回次別議案一覧: https://www.sangiin.go.jp/japanese/touhyoulist/{session}/vote_ind.htm
  - 個別投票ページ: https://www.sangiin.go.jp/japanese/touhyoulist/{session}/{session}-{MMDD}-v{NNN}.htm

HTML 構造:
  <h2 class="kaiji_nichiji">第217回国会<br>2025年 6月 20日<br>投票結果</h2>
  <h3 class="tohyosousu">投票総数　233<br><span>賛成票　196　　　反対票　37</span></h3>
  <h4 class="party">自由民主党(113名)</h4>
  <li class="giin"><span class="pros">賛成</span><span class="cons"></span><span class="names">阿達 　 雅志</span></li>
  <li class="giin"><span class="pros"></span><span class="cons">反対</span><span class="names">山田　　太郎</span></li>
  <li class="giin"><span class="novote">...</span><span class="names">生稲　　晃子</span></li>
"""

from __future__ import annotations

import random
import re
import time
import urllib.request

BASE = "https://www.sangiin.go.jp/japanese/touhyoulist"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0"


def polite_sleep(min_s: float = 1.0, max_s: float = 3.0) -> None:
    time.sleep(random.uniform(min_s, max_s))


def fetch_html(url: str, referer: str | None = None, timeout: int = 60) -> str:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ja,en-US;q=0.7,en;q=0.3",
    }
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


# --- 議案一覧 ---

_TR_SPLIT_RE = re.compile(r"<TR[^>]*>", re.IGNORECASE)
_INDEX_DATE_RE = re.compile(r'class="touhyo_date">([^<]+)</TH>', re.IGNORECASE)
_INDEX_LINK_RE = re.compile(
    r'<A HREF="(\d+-\d{4}-v\d+\.htm)"[^>]*>([^<]+)</A>', re.IGNORECASE
)
_KAIJI_YEAR_RE = re.compile(r"令和\s*(\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日")


def _wareki_to_iso(date_str: str) -> str | None:
    """'令和07年6月20日' → '2025-06-20'。"""
    m = _KAIJI_YEAR_RE.search(date_str)
    if not m:
        return None
    reiwa_y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{2018 + reiwa_y:04d}-{mo:02d}-{d:02d}"


def parse_vote_index(html: str) -> list[dict]:
    """vote_ind.htm をパースし [{date, url_path, title}] を返す。"""
    rows: list[dict] = []
    current_date: str | None = None
    for chunk in _TR_SPLIT_RE.split(html)[1:]:
        date_m = _INDEX_DATE_RE.search(chunk)
        if date_m:
            current_date = date_m.group(1).strip()
        link_m = _INDEX_LINK_RE.search(chunk)
        if not link_m:
            continue
        url_path = link_m.group(1)
        title = re.sub(r"\s+", "", link_m.group(2))
        rows.append(
            {
                "date_wareki": current_date,
                "date": _wareki_to_iso(current_date) if current_date else None,
                "url_path": url_path,
                "title": title,
            }
        )
    return rows


# --- 個別投票ページ ---

_TITLE_RE = re.compile(r"<title>([^<]+)：本会議投票結果：参議院</title>")
_KAIJI_RE = re.compile(
    r'<h2 class="kaiji_nichiji">第(\d+)回国会<br>\s*(\d{4})年\s*(\d+)月\s*(\d+)日'
)
_TOTAL_RE = re.compile(
    r'<h3 class="tohyosousu">投票総数[\s　]*(\d+)<br>\s*<span>賛成票[\s　]*(\d+)[\s　]*反対票[\s　]*(\d+)'
)
_PARTY_HEADER_RE = re.compile(r'<h4 class="party">([^<\(（]+)')
_GIIN_LI_RE = re.compile(r'<li class="giin">(.*?)</li>', re.DOTALL)
_PROS_RE = re.compile(r'<span class="pros">賛成</span>')
_CONS_RE = re.compile(r'<span class="cons">反対</span>')
_NOVOTE_RE = re.compile(r'<span class="novote">')
_NAME_RE = re.compile(r'<span class="names">([^<]+)</span>')


def _normalize_name(raw: str) -> str:
    return re.sub(r"[\s　]+", "", raw)


def parse_vote_page(html: str, url: str | None = None) -> dict:
    """個別投票ページをパースして dict を返す。"""
    title_m = _TITLE_RE.search(html)
    subject = title_m.group(1).strip() if title_m else ""

    kaiji_m = _KAIJI_RE.search(html)
    session_no = int(kaiji_m.group(1)) if kaiji_m else None
    iso_date = (
        f"{kaiji_m.group(2)}-{int(kaiji_m.group(3)):02d}-{int(kaiji_m.group(4)):02d}"
        if kaiji_m
        else None
    )

    total_m = _TOTAL_RE.search(html)
    if total_m:
        vote_total = int(total_m.group(1))
        for_count = int(total_m.group(2))
        against_count = int(total_m.group(3))
    else:
        vote_total = for_count = against_count = None

    parts = re.split(r'<h4 class="party">', html)
    for_members: list[dict] = []
    against_members: list[dict] = []
    no_vote_members: list[dict] = []
    for block in parts[1:]:
        ph = _PARTY_HEADER_RE.search('<h4 class="party">' + block)
        party_name = ph.group(1).strip() if ph else None
        for li_m in _GIIN_LI_RE.finditer(block):
            li = li_m.group(1)
            name_m = _NAME_RE.search(li)
            if not name_m:
                continue
            name = _normalize_name(name_m.group(1))
            if not name:
                continue
            row = {"name": name, "party": party_name}
            if _PROS_RE.search(li):
                for_members.append(row)
            elif _CONS_RE.search(li):
                against_members.append(row)
            elif _NOVOTE_RE.search(li):
                no_vote_members.append(row)

    return {
        "subject": subject,
        "session_no": session_no,
        "date": iso_date,
        "url": url,
        "vote_total": vote_total,
        "for_count": for_count,
        "against_count": against_count,
        "for_members": for_members,
        "against_members": against_members,
        "no_vote_members": no_vote_members,
    }


# --- 高レベルAPI ---


def fetch_session_index(session_no: int) -> list[dict]:
    url = f"{BASE}/{session_no}/vote_ind.htm"
    html = fetch_html(url, referer=f"{BASE}/")
    rows = parse_vote_index(html)
    for r in rows:
        r["url"] = f"{BASE}/{session_no}/{r['url_path']}"
        r["session_no"] = session_no
    return rows


def fetch_vote(session_no: int, url_path: str) -> dict:
    url = f"{BASE}/{session_no}/{url_path}"
    html = fetch_html(url, referer=f"{BASE}/{session_no}/vote_ind.htm")
    return parse_vote_page(html, url=url)
