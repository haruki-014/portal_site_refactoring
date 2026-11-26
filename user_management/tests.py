from django.core import mail
from rest_framework.test import APITestCase

from user_management.models import Role, School, User

# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import PortalAPITestCase, unique


class UserNoSchoolAdminTests(PortalAPITestCase):
    """スクールに所属しない admin → 403（N4。受け入れ条件の表に従う）"""

    def test_cannot_create_user(self):
        r = self.as_admin_noschool.post(
            "/api/users/", {"email": f"{unique('noschool')}@example.com"}, format="json"
        )
        self.assertEqual(r.status_code, 403, f"POST /api/users/ が {r.status_code}: {r.content[:300]!r}")



class PortalPermissionTestBase(APITestCase):
    """権限テスト共通のデータ。setUpTestData はクラスごとに1回だけ実行される"""

    @classmethod
    def setUpTestData(cls):
        cls.school_a = School.objects.create(name="A校")
        cls.school_b = School.objects.create(name="B校")
        cls.admin = User.objects.create_user(
            email="admin@a.test", password="pass", role=Role.ADMIN, school=cls.school_a
        )
        cls.viewer = User.objects.create_user(
            email="viewer@a.test", password="pass", role=Role.VIEWER, school=cls.school_a
        )
        cls.other_school_user = User.objects.create_user(
            email="user@b.test", password="pass", school=cls.school_b
        )
        # role は既定の viewer のまま（運用者は role と独立）
        cls.superuser = User.objects.create_superuser(
            email="root@a.test", password="pass", school=cls.school_a
        )


class UserListPermissionTests(PortalPermissionTestBase):
    url = "/api/users/"

    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_viewer_gets_403(self):
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_admin_sees_only_own_school_without_superuser(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 200)
        emails = {u["email"] for u in res.json()}
        self.assertEqual(emails, {"admin@a.test", "viewer@a.test"})

    def test_admin_cannot_update_superuser(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(
            f"{self.url}{self.superuser.id}/", {"role": "admin"}, format="json"
        )
        self.assertEqual(res.status_code, 404)


class UserCreateTests(PortalPermissionTestBase):
    def test_password_is_ignored_and_setup_mail_is_sent(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/api/users/",
            {"email": "new@a.test", "role": "admin", "password": "secret123"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)

        new_user = User.objects.get(email="new@a.test")
        self.assertFalse(new_user.has_usable_password())
        self.assertFalse(new_user.is_staff)
        self.assertEqual(new_user.school, self.school_a)
        self.assertEqual(len(mail.outbox), 1)


class AuthUserPermissionsTests(PortalPermissionTestBase):
    def _permissions_of(self, user):
        self.client.force_authenticate(user=user)
        return self.client.get("/api/auth/user/").json()["permissions"]

    def test_admin_has_all_portal_permissions(self):
        self.assertEqual(
            self._permissions_of(self.admin),
            ["user_manage", "timeschedule_manage", "news_manage"],
        )

    def test_viewer_has_no_permissions(self):
        self.assertEqual(self._permissions_of(self.viewer), [])

    def test_superuser_without_admin_role_has_no_portal_permissions(self):
        self.assertEqual(self._permissions_of(self.superuser), [])
    
        
# user_obejectがupdateされてもis_staffはつけたくない
class UserUpdateTests(PortalPermissionTestBase):
    def test_promoting_to_admin_does_not_grant_is_staff(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(
            f"/api/users/{self.viewer.id}/", {"role": "admin"}, format="json"
        )
        self.assertEqual(res.status_code, 200)

        self.viewer.refresh_from_db()
        self.assertTrue(self.viewer.is_portal_admin)
        self.assertFalse(self.viewer.is_staff)