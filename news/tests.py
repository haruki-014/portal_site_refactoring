# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import (
    NEWS,
    PortalAPITestCase,
    TenantIsolationContract,
    pdf_file,
    png_file,
    unique,
    make_user
)

from django.db import connection
from django.test.utils import CaptureQueriesContext


class NewsTenantIsolationTests(TenantIsolationContract, PortalAPITestCase):
    resource = NEWS


class NewsNoSchoolAdminTests(PortalAPITestCase):
    """スクールに所属しない admin → 403（仕様書 0.1.0-draft では 400。受け入れ条件の表に従う）"""

    def test_cannot_create_news(self):
        r = self.as_admin_noschool.post("/api/news/", NEWS.build(unique("noschool")), format="multipart")
        self.assertEqual(r.status_code, 403, f"POST /api/news/ が {r.status_code}: {r.content[:300]!r}")


# ---- お知らせ：一覧の SQL の回数・既読・作成・添付の削除 ----
class NewsListQueryCountTests(PortalAPITestCase):
    """GET /api/news/ の SQL の回数が、お知らせの件数で増えない（N+1 になっていない）こと。"""

    def read(self, client, news):
        r = client.get(NEWS.detail(news["id"]))
        self.assertEqual(r.status_code, 200, f"[前提] お知らせの詳細の取得が {r.status_code}")

    def list_queries(self, expected_count: int) -> list:
        with CaptureQueriesContext(connection) as ctx:
            r = self.as_viewer_a.get(NEWS.path)
        self.assertEqual(r.status_code, 200, f"GET /api/news/ が {r.status_code}")
        self.assertEqual(len(r.json()), expected_count, "[前提] 一覧の件数が想定と違う")
        return ctx.captured_queries

    def test_query_count_is_same_for_2_and_6_news(self):
        # 既読・未読が混ざった状態で比べる（既読の判定を 1 件ずつ問い合わせていると回数が増える）
        first = [self.create(NEWS, self.as_admin_a) for _ in range(2)]
        self.read(self.as_viewer_a, first[0])
        # 最初の 1 回だけ走る問い合わせ（キャッシュの読み込みなど）を比較から外すための空打ち
        self.as_viewer_a.get(NEWS.path)
        with_2 = self.list_queries(2)

        more = [self.create(NEWS, self.as_admin_a) for _ in range(4)]
        self.read(self.as_viewer_a, more[0])
        with_6 = self.list_queries(6)

        self.assertEqual(
            len(with_2),
            len(with_6),
            f"2 件のとき {len(with_2)} 回、6 件のとき {len(with_6)} 回。6 件のときの SQL:\n"
            + "\n".join(q["sql"] for q in with_6),
        )


class NewsReadStatusTests(PortalAPITestCase):
    def list_by_id(self, client) -> dict:
        return {str(item["id"]): item for item in self.list_of(client, NEWS.path)}

    def test_is_read_in_list_reflects_only_requesting_user(self):
        read_by_me = self.create(NEWS, self.as_admin_a)
        unread = self.create(NEWS, self.as_admin_a)
        read_by_other = self.create(NEWS, self.as_admin_a)
        # 「自分」はスクールAの viewer、「他のユーザー」は同じスクールの admin
        self.assertEqual(self.as_viewer_a.get(NEWS.detail(read_by_me["id"])).status_code, 200, "[前提]")
        self.assertEqual(self.as_admin_a.get(NEWS.detail(read_by_other["id"])).status_code, 200, "[前提]")

        items = self.list_by_id(self.as_viewer_a)

        targets = (read_by_me, unread, read_by_other)
        for news in targets:
            self.assertIn(str(news["id"]), items, "[前提] 作成したお知らせが一覧に出ていない")
        self.assertEqual(
            [items[str(n["id"])]["is_read"] for n in targets],
            [True, False, False],
            "順に（自分が既読・未読・他のユーザーだけが既読）",
        )

    def test_opening_unread_news_returns_is_read_true(self):
        news = self.create(NEWS, self.as_admin_a)
        before = self.list_by_id(self.as_viewer_a)
        self.assertIs(before[str(news["id"])]["is_read"], False, "[前提] 開く前から既読になっている")

        r = self.as_viewer_a.get(NEWS.detail(news["id"]))

        self.assertEqual(r.status_code, 200)
        self.assertIs(r.json()["is_read"], True, "初めて開いたときのレスポンスの is_read が True でない")

    def test_create_returns_201_with_is_read_false(self):
        r = self.as_admin_a.post(NEWS.path, NEWS.build(unique("news")), format="multipart")

        self.assertEqual(r.status_code, 201, f"POST /api/news/ が {r.status_code}: {r.content[:300]!r}")
        self.assertIs(r.json()["is_read"], False)


class NewsAttachmentDeleteTests(PortalAPITestCase):
    def test_delete_attachment_by_uuid_removes_only_that_one(self):
        data = NEWS.build(unique("news"))
        data["attachment_files"] = [pdf_file("a.pdf"), png_file("b.png")]
        created = self.as_admin_a.post(NEWS.path, data, format="multipart")
        self.assertEqual(created.status_code, 201, f"[前提] 作成に失敗: {created.content[:300]!r}")
        attachments = created.json()["attachments"]
        self.assertEqual(len(attachments), 2, "[前提] 添付が 2 件で作られていない")
        target, kept = (str(a["id"]) for a in attachments)
        path = NEWS.detail(created.json()["id"])

        r = self.as_admin_a.patch(path, {"delete_file_ids": [target]}, format="multipart")

        self.assertEqual(r.status_code, 200, f"PATCH が {r.status_code}: {r.content[:300]!r}")
        remaining = [str(a["id"]) for a in self.as_admin_a.get(path).json()["attachments"]]
        self.assertEqual(remaining, [kept], "指定した添付だけが消えていない")

     
# ---- お知らせ：一覧の SQL の回数（作成者が複数・既読と未読が混在） ----
class NewsListQueryCountMixedTests(PortalAPITestCase):
    """
    作成者が複数いて、既読の記録も複数のユーザー分ある状態で、GET /api/news/ の SQL の回数が件数で増えないこと。

    2 件のとき：作成者 2 人、既読の記録を持つユーザー 2 人
    6 件のとき：作成者 3 人、既読の記録を持つユーザー 4 人
    件数だけでなく作成者・既読ユーザーの人数も増やしているので、
    「作成者ごと」「ユーザーごと」に問い合わせる実装も回数の差として出る。
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # 共通部品の 4 人（admin_a・viewer_a・admin_b・admin_noschool）に、スクールAの 3 人を足す
        cls.admin_a2 = make_user("admin", cls.school_a)
        cls.admin_a3 = make_user("admin", cls.school_a)
        cls.viewer_a2 = make_user("viewer", cls.school_a)

    def setUp(self):
        super().setUp()
        self.as_admin_a2 = self.api(self.admin_a2)
        self.as_admin_a3 = self.api(self.admin_a3)
        self.as_viewer_a2 = self.api(self.viewer_a2)
        # 一覧を取るユーザー（viewer_a）から見て、各お知らせの is_read がどうなるはずか
        self.expected_is_read = {}

    def add_news(self, author, readers=()):
        """author が作成し、readers が詳細を開いて既読にする。"""
        news = self.create(NEWS, author)
        news_id = str(news["id"])
        self.expected_is_read[news_id] = False
        for reader in readers:
            r = reader.get(NEWS.detail(news_id))
            self.assertEqual(r.status_code, 200, f"[前提] お知らせの詳細の取得が {r.status_code}")
            if reader is self.as_viewer_a:
                self.expected_is_read[news_id] = True
        return news

    def list_queries(self) -> list:
        with CaptureQueriesContext(connection) as ctx:
            r = self.as_viewer_a.get(NEWS.path)
        self.assertEqual(r.status_code, 200, f"GET /api/news/ が {r.status_code}")
        actual = {str(item["id"]): item["is_read"] for item in r.json()}
        self.assertEqual(actual, self.expected_is_read, "[前提] 一覧の中身（件数・既読）が想定と違う")
        return ctx.captured_queries

    def test_query_count_is_same_with_mixed_authors_and_reads(self):
        me = self.as_viewer_a  # 一覧を取るユーザー
        a1, a2, a3 = self.as_admin_a, self.as_admin_a2, self.as_admin_a3
        v2 = self.as_viewer_a2

        # ---- 2 件：作成者 2 人（a1・a2）----
        self.add_news(a1, readers=[me])  # 自分が既読
        self.add_news(a2, readers=[v2])  # 他のユーザーだけが既読
        # 最初の 1 回だけ走る問い合わせ（キャッシュの読み込みなど）を比較から外すための空打ち
        me.get(NEWS.path)
        with_2 = self.list_queries()

        # ---- 4 件追加して 6 件：作成者は 3 人（a3 が増える）----
        self.add_news(a3, readers=[me, v2, a1])  # 自分も他のユーザーも既読
        self.add_news(a1)  # 誰も読んでいない
        self.add_news(a2, readers=[a3, v2])  # 他のユーザー 2 人だけが既読
        self.add_news(a3, readers=[me])  # 自分だけが既読
        with_6 = self.list_queries()

        self.assertEqual(
            len(with_2),
            len(with_6),
            f"2 件のとき {len(with_2)} 回、6 件のとき {len(with_6)} 回。6 件のときの SQL:\n"
            + "\n".join(q["sql"] for q in with_6),
        )