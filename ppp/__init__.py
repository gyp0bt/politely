"""ppp: 国会記名投票・議員活動解析パッケージ。

バックエンドは Neo4j 一本。

サブモジュール:
  - graph: Neo4j 接続・スキーマ・取り込み・クエリ補助
  - shugiin: 衆議院 国会会議録API + 記名投票パーサ
  - sangiin: 参議院 押しボタン投票HTMLスクレイパ
  - bills: 衆議院議案DB (kaiji/keika) スクレイパ
  - elections: 国会議員一覧 (現職) → 選挙データ生成
  - categorize: subject/title キーワード分類ルール
  - parties: 党名正規化辞書 (PARTY_ALIASES) + normalize_party / split_parties
  - queries: 議員ベース集計クエリ (Cypher)
"""
