# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import (
    TIMESCHEDULE,
    PortalAPITestCase,
    TenantIsolationContract,
    unique,
    make_user
)
from django.db import connection
from django.test.utils import CaptureQueriesContext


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
        
        
# ---- 時間割：一覧の SQL の回数（作成者が複数・学年が混在） ----
class TimeScheduleListQueryCountTests(PortalAPITestCase):
    """
    作成者が複数いて、学年が混ざった状態で、GET /api/timeschedule/ の SQL の回数が件数で増えないこと。

    各時間割には PDF（レスポンスの image）が 1 件ずつ付く。件数を 2 件 → 6 件、作成者を 2 人 → 3 人に増やして比べるので、
    PDF や作成者を 1 件ずつ問い合わせる実装は回数の差として出る。
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # 時間割を作れるのは admin だけなので、スクールAの admin を 2 人足して作成者を 3 人にする
        cls.admin_a2 = make_user("admin", cls.school_a)
        cls.admin_a3 = make_user("admin", cls.school_a)

    def setUp(self):
        super().setUp()
        self.as_admin_a2 = self.api(self.admin_a2)
        self.as_admin_a3 = self.api(self.admin_a3)
        self.expected_ids = set()

    def add_schedule(self, author, grade: int):
        data = TIMESCHEDULE.build(unique(f"grade{grade}"))
        data["grade"] = str(grade)
        r = author.post(TIMESCHEDULE.path, data, format="multipart")
        self.assertEqual(r.status_code, 201, f"[前提] 学年{grade}の時間割の作成に失敗: {r.content[:500]!r}")
        self.expected_ids.add(str(r.json()["id"]))

    def list_queries(self) -> list:
        with CaptureQueriesContext(connection) as ctx:
            r = self.as_viewer_a.get(TIMESCHEDULE.path)
        self.assertEqual(r.status_code, 200, f"GET /api/timeschedule/ が {r.status_code}")
        items = r.json()
        self.assertEqual(self.ids(items), self.expected_ids, "[前提] 一覧の中身（件数）が想定と違う")
        # PDF が一覧に載っていないと、PDF を 1 件ずつ問い合わせる N+1 を測れない
        without_pdf = [i["id"] for i in items if len(i.get("image") or []) != 1]
        self.assertEqual(without_pdf, [], "[前提] PDF（image）が 1 件ずつ載っていない時間割がある")
        return ctx.captured_queries

    def test_query_count_is_same_for_2_and_6_schedules(self):
        a1, a2, a3 = self.as_admin_a, self.as_admin_a2, self.as_admin_a3

        # 2 件：作成者 a1・a2、学年 1・2
        self.add_schedule(a1, grade=1)
        self.add_schedule(a2, grade=2)
        # 最初の 1 回だけ走る問い合わせ（キャッシュの読み込みなど）を比較から外すための空打ち
        self.as_viewer_a.get(TIMESCHEDULE.path)
        with_2 = self.list_queries()

        # 6 件：作成者 a1・a2・a3、学年 1・2・3・5
        self.add_schedule(a3, grade=3)
        self.add_schedule(a1, grade=1)
        self.add_schedule(a2, grade=5)
        self.add_schedule(a3, grade=2)
        with_6 = self.list_queries()

        self.assertEqual(
            len(with_2),
            len(with_6),
            f"2 件のとき {len(with_2)} 回、6 件のとき {len(with_6)} 回。6 件のときの SQL:\n"
            + "\n".join(q["sql"] for q in with_6),
        )