"""議員の採決賛否履歴を Neo4j から取得する CLI。

例:
  python tools/member_votes.py                                # 高市早苗の全件
  python tools/member_votes.py --member 岸田文雄
  python tools/member_votes.py --house 参議院 --category energy --summary
  python tools/member_votes.py --list-members --exclude-procedural --limit 20
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ppp.graph import DEFAULT_PASSWORD, DEFAULT_URI, DEFAULT_USER
from ppp.queries import (
    get_member_bills,
    get_member_elections,
    get_member_votes,
    get_members_active_on,
    list_top_members,
    summarize,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="議員の採決賛否履歴を取得")
    parser.add_argument("--member", default="高市早苗")
    parser.add_argument(
        "--kind",
        choices=["bill_or_resolution", "pm_designation", "sangiin_button"],
    )
    parser.add_argument("--category", help="カテゴリでフィルタ")
    parser.add_argument("--exclude-procedural", action="store_true")
    parser.add_argument("--house", choices=["衆議院", "参議院"])
    parser.add_argument("--session", type=int)
    parser.add_argument("--position", choices=["for", "against", "absent"])
    parser.add_argument("--date-from")
    parser.add_argument("--date-until")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--list-members", action="store_true")
    parser.add_argument("--bills", action="store_true",
                        help="議員の提出法案を取得 (--member で指定した議員)")
    parser.add_argument("--elections", action="store_true",
                        help="議員の当落履歴を取得")
    parser.add_argument("--role",
                        choices=["代表提出者", "共同提出者", "委員長提出"])
    parser.add_argument("--active-in", type=int, metavar="YYYY",
                        help="指定年に在任していた議員一覧 (--house / --party 併用可)")
    parser.add_argument("--active-on", metavar="YYYY-MM-DD",
                        help="指定日に在任していた議員一覧")
    parser.add_argument("--party", help="--active-in/on で党フィルタ (canonical 名)")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    args = parser.parse_args()

    conn = {"uri": args.uri, "user": args.user, "password": args.password}

    if args.bills:
        rows = get_member_bills(
            member_name=args.member,
            category=args.category,
            role=args.role,
            **conn,
        )
        json.dump(
            {"member": args.member, "count": len(rows), "bills": rows},
            sys.stdout, ensure_ascii=False, indent=2,
        )
        sys.stdout.write("\n")
        return 0

    if args.elections:
        rows = get_member_elections(member_name=args.member, **conn)
        json.dump(
            {"member": args.member, "count": len(rows), "elections": rows},
            sys.stdout, ensure_ascii=False, indent=2,
        )
        sys.stdout.write("\n")
        return 0

    if args.active_in is not None or args.active_on:
        rows = get_members_active_on(
            year=args.active_in,
            date_iso=args.active_on,
            house=args.house,
            party=args.party,
            **conn,
        )
        json.dump(
            {
                "active_in": args.active_in,
                "active_on": args.active_on,
                "house": args.house,
                "party": args.party,
                "count": len(rows),
                "members": rows,
            },
            sys.stdout, ensure_ascii=False, indent=2,
        )
        sys.stdout.write("\n")
        return 0

    if args.list_members:
        rows = list_top_members(
            house=args.house,
            category=args.category,
            exclude_procedural=args.exclude_procedural,
            limit=args.limit or 30,
            **conn,
        )
        json.dump(
            {
                "house": args.house,
                "category": args.category,
                "exclude_procedural": args.exclude_procedural,
                "count": len(rows),
                "members": rows,
            },
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
        sys.stdout.write("\n")
        return 0

    votes = get_member_votes(
        member_name=args.member,
        vote_kind=args.kind,
        category=args.category,
        exclude_procedural=args.exclude_procedural,
        house=args.house,
        session_no=args.session,
        position=args.position,
        date_from=args.date_from,
        date_until=args.date_until,
        limit=args.limit,
        **conn,
    )

    if args.summary:
        json.dump(summarize(votes, args.member), sys.stdout, ensure_ascii=False, indent=2)
    else:
        json.dump(
            {"member": args.member, "count": len(votes), "votes": votes},
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
