# Vantan Portal Site — Backend

学校向け学内ポータルの API サーバーです（Django REST Framework）。
スクールごとにデータを分けるマルチテナント構成で、ロールは `viewer`（閲覧）と `admin`（投稿・管理）の2つです。

既存のコード（[KDGT-DEVELOP-TEAM/Vantan-Portal-Site-backend](https://github.com/KDGT-DEVELOP-TEAM/Vantan-Portal-Site-backend)）をリファクタリングしたリポジトリです。
代表的な問題を選び、1コミットずつ理由を説明できる単位で直しています。何をなぜ直したかは、各コミットのメッセージに書いています。

フロントエンド側は未対応のため現在はCLIで動作します。

## 技術スタック

Python 3.12 / Django 6.0 / Django REST Framework 3.18 / SimpleJWT / django-filter / django-cors-headers / django-environ / Pillow・python-magic / SQLite（開発用）

## セットアップ

必要なもの: Python 3.12、libmagic（macOS は `brew install libmagic`）

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # SECRET_KEY を設定し、開発時は DEBUG=True にする
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

ポータルの API を使うには、スクールに所属し role を持つユーザーが必要です。
`http://localhost:8000/admin/` に superuser でログインし、School とユーザーを作成してください。

テスト: `python manage.py test`

## API

| 機能 | prefix |
|---|---|
| ログイン / トークン再発行 / ログインユーザー情報 / ログアウト | `/api/auth/` |
| ホーム（新着・重要・カレンダー） | `/api/homepage/` |
| お知らせ（添付・既読管理） | `/api/news/` |
| ギャラリー | `/api/gallery/` |
| 時間割（学年別、PDF） | `/api/timeschedule/` |
| ファイル共有 | `/api/files/` |
| ユーザー管理（一括登録、パスワード再設定メール） | `/api/users/` |
| 監査ログ（CSV 出力） | `/api/logs/` |

ログイン・トークン再発行・ログアウト・パスワード再設定以外は、認証が必要です。

## 設計のポイント

- **権限**：ポータル内の権限は `role` だけで判定します（`User.is_portal_admin`）。`is_staff` / `is_superuser` は Django 管理画面の運用者専用で、`role` とは連動させません。パスワードは API で直接設定せず、メールのリンクから本人が設定します。
- **テナント分離**：`SchoolScopedQuerysetMixin` で queryset を自校に絞り、`has_object_permission` でも1件ごとに確かめます（二重の守り）。スクールに所属していないユーザーには 403 を返します。
- **JWT**：refresh はローテーションし、古いものはブラックリストに入れます。ログアウトは access の期限が切れていても呼べます。

## 開発の進め方

- `develop` が統合ブランチです。作業ごとにブランチを切り、`develop` に `--no-ff` でマージします（作業ブランチは残します）。
- 間違いに後から気づいたときは amend せず、修正コミットを積みます（`develop` への force push と削除は GitHub の Ruleset で禁止しています）。
- コミットメッセージは `<type>: <要約>`（`chore` / `fix` / `feat` / `refactor` / `test` / `docs`）で、本文に「問題（なぜ問題か）→ 対応」を書きます。