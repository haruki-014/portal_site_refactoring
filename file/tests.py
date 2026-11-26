# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import FILES, PortalAPITestCase, TenantIsolationContract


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
