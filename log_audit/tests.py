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
        

# ---- 監査ログ：IP・UA の記録（H1）と CSV 出力（H3） ----
import csv
import io
import smtplib
from datetime import datetime, timezone
from unittest import mock

from django.apps import apps
from rest_framework.test import APIClient

from config.testing import PortalAPITestCase, make_user, unique

# Django のテストクライアントが送る REMOTE_ADDR
TEST_CLIENT_IP = "127.0.0.1"


# ======================================================================
# 実装に依存する部分（CSV 出力のテストだけで使う）
# ======================================================================
def audit_log_model():
    """log_audit アプリの監査ログのモデル。クラス名に依存しないよう、action_detail を持つモデルを探す。"""
    for model in apps.get_app_config("log_audit").get_models():
        if "action_detail" in {f.name for f in model._meta.concrete_fields}:
            return model
    raise LookupError("log_audit に action_detail を持つモデルが見つからない")


def make_audit_log(*, school, operator, target, action_detail, user_agent="", ip_address=TEST_CLIENT_IP,
                   created_at=None, action="user_create"):
    """
    CSV 出力のテスト用に、中身を指定した監査ログを ORM で作る。
    （action_detail や作成日時は API からは自由に決められないため、ここだけは ORM で作る。）
    モデルに無い項目は渡さない。メールアドレスやスクール名をモデルに持たせている場合はそれも埋める。
    """
    model = audit_log_model()
    names = {f.name for f in model._meta.concrete_fields}
    values = {
        "school": school,
        "operator_user": operator,
        "target_user": target,
        "action": action,
        "action_detail": action_detail,
        "ip_address": ip_address,
        "user_agent": user_agent,
        "operator_email": operator.email if operator else None,
        "target_email": target.email if target else None,
        "school_name": school.name if school else None,
    }
    log = model.objects.create(**{k: v for k, v in values.items() if k in names})
    if created_at is not None:
        # created_at は auto_now_add なので、作成後に update で書き換える
        model.objects.filter(pk=log.pk).update(created_at=created_at)
    return log


# ======================================================================
# 5-1（H1）：操作ごとの監査ログに IP・UA が記録される
# ======================================================================
class AuditLogRequestInfoTests(PortalAPITestCase):
    """記録された内容は GET /api/logs/（スクールAの admin）で確かめる。"""

    def find_logs(self, action: str, target_email: str) -> list:
        logs = self.list_of(self.as_admin_a, "/api/logs/")
        return [log for log in logs if log.get("action") == action and log.get("target_email") == target_email]

    def find_one_log(self, action: str, target_email: str) -> dict:
        found = self.find_logs(action, target_email)
        self.assertEqual(len(found), 1, f"{action}（対象 {target_email}）のログが 1 件でない: {found}")
        return found[0]

    def create_user(self, email: str, user_agent: str):
        return self.as_admin_a.post(
            "/api/users/", {"email": email, "user_name": "監査ログテスト"}, format="json",
            HTTP_USER_AGENT=user_agent,
        )

    def test_user_create_records_ip_and_user_agent(self):
        email = f"{unique('ua')}@example.com"

        r = self.create_user(email, "TestAgent/1.0")

        self.assertEqual(r.status_code, 201, f"[前提] ユーザー作成が {r.status_code}: {r.content[:300]!r}")
        log = self.find_one_log("user_create", email)
        self.assertEqual(log["ip_address"], TEST_CLIENT_IP)
        self.assertEqual(log["user_agent"], "TestAgent/1.0")

    def test_long_user_agent_is_truncated_to_255(self):
        email = f"{unique('long-ua')}@example.com"
        long_ua = "LongAgent/" + "x" * 290
        self.assertEqual(len(long_ua), 300)

        r = self.create_user(email, long_ua)

        self.assertEqual(r.status_code, 201, f"300 文字の UA でユーザー作成が {r.status_code}: {r.content[:300]!r}")
        log = self.find_one_log("user_create", email)
        self.assertEqual(log["user_agent"], long_ua[:255], "UA が先頭 255 文字になっていない")

    def test_set_active_status_records_ip(self):
        target = make_user("viewer", self.school_a)

        r = self.as_admin_a.patch(f"/api/users/{target.pk}/set_active_status/", {"is_active": False}, format="json")

        self.assertEqual(r.status_code, 200, f"[前提] 状態の変更が {r.status_code}: {r.content[:300]!r}")
        log = self.find_one_log("user_status_change", target.email)
        self.assertEqual(log["ip_address"], TEST_CLIENT_IP)

    def test_bulk_generate_records_ip_on_every_log(self):
        r = self.as_admin_a.post(
            "/api/users/bulk_generate/",
            {"count": 2, "base_email": unique("bulk"), "domain": "example.com", "role": "viewer"},
            format="json",
        )

        self.assertEqual(r.status_code, 200, f"[前提] 一括作成が {r.status_code}: {r.content[:300]!r}")
        created = [u["email"] for u in r.json()["created"]]
        self.assertEqual(len(created), 2, f"[前提] 2 件作られていない: {r.json()}")
        for email in created:
            with self.subTest(email=email):
                log = self.find_one_log("user_create", email)
                self.assertEqual(log["ip_address"], TEST_CLIENT_IP)

    def test_mail_failure_on_password_reset_is_logged(self):
        target = make_user("viewer", self.school_a)
        anonymous = APIClient()  # パスワード再設定は認証なしで呼ぶ
        anonymous.raise_request_exception = False
        # send_mail や EmailMessage がどこで import されていても必ず通る、メール送信の最下層（バックエンド）を失敗させる。
        # テスト中のメール送信は Django のテストランナーが locmem バックエンドに差し替えている。
        failing_backend = mock.patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            side_effect=smtplib.SMTPException("テスト用の送信失敗"),
        )

        with failing_backend:
            r = anonymous.post("/api/users/password/reset/", {"email": target.email}, format="json")

        self.assertEqual(r.status_code, 200, f"送信に失敗してもレスポンスは 200 のはずが {r.status_code}")
        found = self.find_logs("mail_send_failed", target.email)
        self.assertEqual(
            len(found), 1,
            "mail_send_failed のログがスクールAの admin の一覧に 1 件出ていない（ログが作られていないか、school が対象ユーザーの学校になっていない）",
        )
        log = found[0]
        self.assertIsNone(log["operator_user"], "未ログインの操作なのに operator_user が入っている")
        self.assertEqual(str(log["school"]), self.school_a_id)
        self.assertEqual(log["ip_address"], TEST_CLIENT_IP)


# ======================================================================
# 5-2（H3）：CSV 出力
# ======================================================================
EXPORT_HEADER = [
    "created_at", "action", "operator_email", "target_email",
    "school_name", "action_detail", "ip_address", "user_agent",
]


class AuditLogExportTests(PortalAPITestCase):
    def export(self):
        r = self.as_admin_a.get("/api/logs/export/")
        self.assertEqual(r.status_code, 200, f"GET /api/logs/export/ が {r.status_code}")
        content = b"".join(r.streaming_content) if getattr(r, "streaming", False) else r.content
        return r, content

    def export_rows(self) -> list[list[str]]:
        """CSV を csv.reader で読み戻す。1 行目（ヘッダー）を確かめてから、データ行を返す。"""
        _, content = self.export()
        text = content.decode("utf-8-sig")  # 先頭の BOM があれば外す
        rows = list(csv.reader(io.StringIO(text, newline="")))
        self.assertTrue(rows, "CSV が空")
        self.assertEqual(rows[0], EXPORT_HEADER, "ヘッダーが仕様と違う")
        return rows[1:]

    def row_of(self, action_detail: str) -> dict:
        """action_detail で行を探す。テストごとに action_detail を一意にしてあるので 1 行に決まる。"""
        matches = [dict(zip(EXPORT_HEADER, row)) for row in self.export_rows()
                   if len(row) == len(EXPORT_HEADER) and row[EXPORT_HEADER.index("action_detail")] == action_detail]
        self.assertEqual(len(matches), 1, f"action_detail={action_detail!r} の行が 1 行でない")
        return matches[0]

    def log(self, **kwargs):
        defaults = {"school": self.school_a, "operator": self.admin_a, "target": self.viewer_a}
        return make_audit_log(**{**defaults, **kwargs})

    def test_starts_with_bom_and_declares_utf8(self):
        self.log(action_detail=unique("bom"))

        r, content = self.export()

        self.assertTrue(content.startswith(b"\xef\xbb\xbf"), f"先頭が BOM でない: {content[:10]!r}")
        self.assertIn("charset=utf-8", r["Content-Type"].lower().replace(" ", ""))

    def test_comma_newline_and_quote_round_trip(self):
        detail = f'{unique("csv")}, "引用" を含む\n2 行目, 終わり'
        self.log(action_detail=detail)

        rows = self.export_rows()

        broken = [row for row in rows if len(row) != len(EXPORT_HEADER)]
        self.assertEqual(broken, [], "8 列でない行がある（列が崩れている）")
        details = [row[EXPORT_HEADER.index("action_detail")] for row in rows]
        self.assertIn(detail, details, "action_detail が元どおりに読み戻せない")

    def test_formula_like_user_agent_is_escaped(self):
        marker = unique("formula")
        ua = '=HYPERLINK("http://example.com","click")'
        self.log(action_detail=marker, user_agent=ua)

        row = self.row_of(marker)

        self.assertEqual(row["user_agent"], "'" + ua, "= で始まる値の先頭に ' が付いていない")

    def test_empty_ip_address_is_empty_string(self):
        marker = unique("no-ip")
        self.log(action_detail=marker, ip_address=None)

        row = self.row_of(marker)

        self.assertEqual(row["ip_address"], "", f"ip_address が空文字でない: {row['ip_address']!r}")

    def test_created_at_is_in_japan_time(self):
        marker = unique("tz")
        self.log(action_detail=marker, created_at=datetime(2026, 1, 15, 0, 0, 0, tzinfo=timezone.utc))

        row = self.row_of(marker)

        self.assertIn("09:00:00", row["created_at"], f"UTC 00:00 が日本時間の 09:00:00 になっていない: {row['created_at']!r}")
        self.assertIn("15", row["created_at"], f"日付が違う: {row['created_at']!r}")

    def test_other_school_logs_are_excluded(self):
        own, other = unique("own"), unique("other")
        self.log(action_detail=own)
        self.log(action_detail=other, school=self.school_b, operator=self.admin_b, target=self.admin_b)

        details = [row[EXPORT_HEADER.index("action_detail")] for row in self.export_rows()]

        self.assertIn(own, details, "自校のログが出力されていない")
        self.assertNotIn(other, details, "他校のログが出力されている")
