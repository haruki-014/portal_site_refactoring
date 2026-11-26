# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import NEWS, PortalAPITestCase, TenantIsolationContract, unique


class NewsTenantIsolationTests(TenantIsolationContract, PortalAPITestCase):
    resource = NEWS


class NewsNoSchoolAdminTests(PortalAPITestCase):
    """スクールに所属しない admin → 403（仕様書 0.1.0-draft では 400。受け入れ条件の表に従う）"""

    def test_cannot_create_news(self):
        r = self.as_admin_noschool.post("/api/news/", NEWS.build(unique("noschool")), format="multipart")
        self.assertEqual(r.status_code, 403, f"POST /api/news/ が {r.status_code}: {r.content[:300]!r}")
