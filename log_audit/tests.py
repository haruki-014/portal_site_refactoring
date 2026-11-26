from user_management.tests import PortalPermissionTestBase


class AuditLogPermissionTests(PortalPermissionTestBase):
    url = "/api/logs/"

    def test_viewer_gets_403(self):
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_admin_gets_200(self):
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)


# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import PortalAPITestCase, unique


class AuditLogTenantIsolationTests(PortalAPITestCase):
    def test_list_excludes_other_school(self):
        # 監査ログを直接作る API はないので、ユーザー作成（監査ログ user_create が残る）で各校のログを作る
        email_a = f"{unique('log-a')}@example.com"
        email_b = f"{unique('log-b')}@example.com"
        for client, email in ((self.as_admin_a, email_a), (self.as_admin_b, email_b)):
            r = client.post("/api/users/", {"email": email, "user_name": "受け入れテスト"}, format="json")
            self.assertEqual(r.status_code, 201, f"[前提] ユーザー作成に失敗: {r.content[:300]!r}")

        logs_b = self.list_of(self.as_admin_b, "/api/logs/")
        self.assertTrue(
            any(log.get("target_email") == email_b for log in logs_b),
            "[前提] スクールBの admin 自身の一覧に、ユーザー作成の監査ログが出ていない",
        )

        logs_a = self.list_of(self.as_admin_a, "/api/logs/")
        self.assertFalse(any(log.get("target_email") == email_b for log in logs_a), "他校の監査ログが含まれている")
        self.assertTrue(any(log.get("target_email") == email_a for log in logs_a), "自校の監査ログが出ていない")
        foreign = [log["id"] for log in logs_a if str(log.get("school")) != self.school_a_id]
        self.assertEqual(foreign, [], "自校以外（school が違う・null）の監査ログが含まれている")


class AuditLogNoSchoolAdminTests(PortalAPITestCase):
    """スクールに所属しない admin → 403（仕様書 0.1.0-draft では空配列。受け入れ条件の表に従う）"""

    def test_cannot_list_logs(self):
        r = self.as_admin_noschool.get("/api/logs/")
        self.assertEqual(r.status_code, 403, f"GET /api/logs/ が {r.status_code}")
