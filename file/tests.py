# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import FILES, PortalAPITestCase, TenantIsolationContract, make_user

from django.db import connection
from django.test.utils import CaptureQueriesContext


class FileTenantIsolationTests(TenantIsolationContract, PortalAPITestCase):
    resource = FILES


class FilePublicationScopeTests(PortalAPITestCase):
    def test_viewer_list_excludes_admin_scope(self):
        admin_only = self.create(FILES, self.as_admin_a, scope="admin")
        public = self.create(FILES, self.as_admin_a, scope="private")

        items = self.list_of(self.as_viewer_a, FILES.path)

        self.assertNotIn(str(admin_only["id"]), self.ids(items), "viewer の一覧に公開範囲 admin のファイルが含まれている")
        self.assertIn(str(public["id"]), self.ids(items), "viewer の一覧に公開範囲 private のファイルが出ていない")
        leaked = [i["id"] for i in items if i.get("publication_scope") != "private"]
        self.assertEqual(leaked, [], "viewer の一覧に private 以外のファイルが含まれている")

    def test_admin_list_includes_admin_scope(self):
        admin_only = self.create(FILES, self.as_admin_a, scope="admin")

        items = self.list_of(self.as_admin_a, FILES.path)

        self.assertIn(str(admin_only["id"]), self.ids(items), "自校の admin の一覧に公開範囲 admin のファイルが出ていない")


# ---- ファイル：一覧の SQL の回数（作成者が複数・公開範囲が混在） ----
class FileListQueryCountTests(PortalAPITestCase):
    """
    作成者が複数いて、公開範囲（private / admin）が混ざった状態で、GET /api/files/ の SQL の回数が件数で増えないこと。

    admin と viewer では一覧の絞り込みが違う（viewer は private だけ）ので、両方で測る。
    どちらも「見える件数」を 2 件 → 6 件、その作成者を 2 人 → 3 人に増やして比べる。
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # ファイルを作れるのは admin だけなので、スクールAの admin を 2 人足して作成者を 3 人にする
        cls.admin_a2 = make_user("admin", cls.school_a)
        cls.admin_a3 = make_user("admin", cls.school_a)

    def setUp(self):
        super().setUp()
        self.as_admin_a2 = self.api(self.admin_a2)
        self.as_admin_a3 = self.api(self.admin_a3)
        # ロールごとに、一覧に出るはずのファイルの id
        self.visible_to = {"admin": set(), "viewer": set()}

    def add_file(self, author, scope: str):
        file_id = str(self.create(FILES, author, scope=scope)["id"])
        self.visible_to["admin"].add(file_id)
        if scope == "private":
            self.visible_to["viewer"].add(file_id)

    def list_queries(self, client, role: str) -> list:
        with CaptureQueriesContext(connection) as ctx:
            r = client.get(FILES.path)
        self.assertEqual(r.status_code, 200, f"GET /api/files/ が {r.status_code}")
        self.assertEqual(self.ids(r.json()), self.visible_to[role], "[前提] 一覧の中身（件数）が想定と違う")
        return ctx.captured_queries

    def assert_same_count(self, with_2: list, with_6: list):
        self.assertEqual(
            len(with_2),
            len(with_6),
            f"2 件のとき {len(with_2)} 回、6 件のとき {len(with_6)} 回。6 件のときの SQL:\n"
            + "\n".join(q["sql"] for q in with_6),
        )

    def test_query_count_for_admin_is_same_for_2_and_6_files(self):
        a1, a2, a3 = self.as_admin_a, self.as_admin_a2, self.as_admin_a3

        # admin に見えるのは 2 件（作成者 a1・a2）
        self.add_file(a1, "private")
        self.add_file(a2, "admin")
        # 最初の 1 回だけ走る問い合わせ（キャッシュの読み込みなど）を比較から外すための空打ち
        self.as_admin_a.get(FILES.path)
        with_2 = self.list_queries(self.as_admin_a, "admin")

        # admin に見えるのは 6 件（作成者 a1・a2・a3）
        self.add_file(a3, "private")
        self.add_file(a1, "admin")
        self.add_file(a2, "private")
        self.add_file(a3, "admin")
        with_6 = self.list_queries(self.as_admin_a, "admin")

        self.assert_same_count(with_2, with_6)

    def test_query_count_for_viewer_is_same_for_2_and_6_files(self):
        a1, a2, a3 = self.as_admin_a, self.as_admin_a2, self.as_admin_a3

        # viewer に見えるのは private の 2 件（作成者 a1・a2）。公開範囲 admin の 1 件は見えない
        self.add_file(a1, "private")
        self.add_file(a2, "private")
        self.add_file(a3, "admin")
        self.as_viewer_a.get(FILES.path)  # 空打ち
        with_2 = self.list_queries(self.as_viewer_a, "viewer")

        # viewer に見えるのは private の 6 件（作成者 a1・a2・a3）。公開範囲 admin は 2 件に増える
        self.add_file(a3, "private")
        self.add_file(a1, "private")
        self.add_file(a2, "admin")
        self.add_file(a2, "private")
        self.add_file(a3, "private")
        with_6 = self.list_queries(self.as_viewer_a, "viewer")

        self.assert_same_count(with_2, with_6)