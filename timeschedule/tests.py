# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import TIMESCHEDULE, PortalAPITestCase, TenantIsolationContract, unique


class TimeScheduleTenantIsolationTests(TenantIsolationContract, PortalAPITestCase):
    resource = TIMESCHEDULE


class TimeScheduleGradeFilterTests(PortalAPITestCase):
    """GET /api/timeschedule/?grade=... の絞り込み。学年1と学年2の時間割が 1 件ずつある状態で確かめる。"""

    def setUp(self):
        super().setUp()
        self.grade1 = self.create_with_grade(1)
        self.grade2 = self.create_with_grade(2)

    def create_with_grade(self, grade: int) -> dict:
        data = TIMESCHEDULE.build(unique(f"grade{grade}"))
        data["grade"] = str(grade)
        r = self.as_admin_a.post(TIMESCHEDULE.path, data, format="multipart")
        self.assertEqual(r.status_code, 201, f"[前提] 学年{grade}の時間割の作成に失敗: {r.content[:500]!r}")
        return r.json()

    def list_with_grade(self, grade: str) -> list:
        return self.list_of(self.as_admin_a, f"{TIMESCHEDULE.path}?grade={grade}")

    def test_grade_1_returns_only_grade_1(self):
        items = self.list_with_grade("1")

        self.assertIn(str(self.grade1["id"]), self.ids(items), "学年1の時間割が返っていない")
        self.assertNotIn(str(self.grade2["id"]), self.ids(items), "学年2の時間割が含まれている")
        others = [i["id"] for i in items if i.get("grade") != 1]
        self.assertEqual(others, [], "学年1以外の時間割が含まれている")

    def test_grade_all_returns_both(self):
        items = self.list_with_grade("all")

        self.assertIn(str(self.grade1["id"]), self.ids(items), "学年1の時間割が返っていない")
        self.assertIn(str(self.grade2["id"]), self.ids(items), "学年2の時間割が返っていない")

    def test_non_numeric_grade_returns_empty_list(self):
        items = self.list_with_grade("abc")

        self.assertEqual(items, [], "grade=abc で空のリストが返っていない")