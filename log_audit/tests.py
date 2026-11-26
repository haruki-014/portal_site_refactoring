from user_management.tests import PortalPermissionTestBase


class AuditLogPermissionTests(PortalPermissionTestBase):
    url = "/api/logs/"

    def test_viewer_gets_403(self):
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_admin_gets_200(self):
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)