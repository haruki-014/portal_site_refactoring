# Vantan Portal Site — Backend

学校向け学内ポータルの API サーバーです（Django REST Framework）。
スクールごとにデータを分けるマルチテナント構成で、ロールは `viewer`（閲覧）と `admin`（投稿・管理）の2つです。

既存のコード（[KDGT-DEVELOP-TEAM/Vantan-Portal-Site-backend](https://github.com/KDGT-DEVELOP-TEAM/Vantan-Portal-Site-backend)）をリファクタリングしたリポジトリです。
代表的な問題を選び、1コミットずつ理由を説明できる単位で直しています。何をなぜ直したかは、各コミットのメッセージに書いています。

<!-- TODO: フロントエンド（Vue 3）のリポジトリの URL -->

## 技術スタック

Python 3.12 / Django 6.0 / Django REST Framework 3.18 / SimpleJWT / django-filter / django-cors-headers / django-environ / Pillow・python-magic / PostgreSQL 17 / Docker Compose

## セットアップ

どちらの方法でも、最初に `.env` を作ります。

```bash
cp .env.example .env              # DJANGO_SECRET_KEY を設定する（生成方法は .env.example に記載）
```

### Docker Compose（推奨）

必要なもの: Docker Desktop

```bash
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

- Django（`web`）と PostgreSQL（`db`）が起動し、`http://localhost:8000` で使えます。DB の接続先は `compose.yml` で指定しているので、`.env` に `DATABASE_URL` は要りません。
- コードの変更は自動で反映されます。`requirements.txt` や `Dockerfile` を変えたときは `--build` を付けて起動し直してください。
- テスト: `docker compose exec web python manage.py test`
- 停止: `docker compose down`（DB のデータは残ります。消すときは `docker compose down -v`）

### venv（Docker を使わない場合）

必要なもの: Python 3.12、libmagic（macOS は `brew install libmagic`）

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`DATABASE_URL` を設定しなければ SQLite（`db.sqlite3`）を使います。テスト: `python manage.py test`

### ユーザーの準備

ポータルの API を使うには、スクールに所属し role を持つユーザーが必要です。
`http://localhost:8000/admin/` に superuser でログインし、School とユーザーを作成してください。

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