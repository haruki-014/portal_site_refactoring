# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import GALLERY, PortalAPITestCase, TenantIsolationContract


class GalleryTenantIsolationTests(TenantIsolationContract, PortalAPITestCase):
    resource = GALLERY


class GalleryImageDeleteTests(PortalAPITestCase):
    @staticmethod
    def image_path(gallery_id, image_id) -> str:
        return f"/api/gallery/{gallery_id}/images/{image_id}/"

    def image_ids(self, client, gallery_id) -> list:
        r = client.get(GALLERY.detail(gallery_id))
        self.assertEqual(r.status_code, 200, f"ギャラリーの取得が {r.status_code}")
        return [img["id"] for img in r.json()["images"]]

    def test_image_of_other_school_gallery_returns_404(self):
        gallery = self.create(GALLERY, self.as_admin_b)
        image_id = gallery["images"][0]["id"]

        r = self.as_admin_a.delete(self.image_path(gallery["id"], image_id))

        self.assertEqual(r.status_code, 404, f"他校のギャラリーの画像の削除が {r.status_code}")
        self.assertIn(image_id, self.image_ids(self.as_admin_b, gallery["id"]), "404 なのに画像が消えている")

    def test_image_id_of_another_gallery_returns_404(self):
        """URL は自校のギャラリー、image_id は別のギャラリー（自校・他校の両方）の画像。"""
        for label, owner in (("自校の別ギャラリー", self.as_admin_a), ("他校のギャラリー", self.as_admin_b)):
            with self.subTest(image_owner=label):
                own_gallery = self.create(GALLERY, self.as_admin_a)
                another = self.create(GALLERY, owner)
                foreign_image_id = another["images"][0]["id"]
                own_before = self.image_ids(self.as_admin_a, own_gallery["id"])

                r = self.as_admin_a.delete(self.image_path(own_gallery["id"], foreign_image_id))

                self.assertEqual(r.status_code, 404, f"別ギャラリーの画像 ID での削除が {r.status_code}")
                self.assertIn(foreign_image_id, self.image_ids(owner, another["id"]), "別ギャラリーの画像が消えている")
                self.assertEqual(self.image_ids(self.as_admin_a, own_gallery["id"]), own_before)

    def test_own_gallery_image_returns_204(self):
        gallery = self.create(GALLERY, self.as_admin_a, n_images=2)
        target_id, kept_id = (img["id"] for img in gallery["images"])

        r = self.as_admin_a.delete(self.image_path(gallery["id"], target_id))

        self.assertEqual(r.status_code, 204, f"自分のギャラリーの画像の削除が {r.status_code}: {r.content[:300]!r}")
        remaining = self.image_ids(self.as_admin_a, gallery["id"])
        self.assertNotIn(target_id, remaining, "204 なのに画像が残っている")
        self.assertIn(kept_id, remaining, "指定していない画像まで消えた")

    def test_non_numeric_image_id_returns_404(self):
        for bad in ("abc", "1a"):
            with self.subTest(image_id=bad):
                gallery = self.create(GALLERY, self.as_admin_a)
                before = self.image_ids(self.as_admin_a, gallery["id"])

                r = self.as_admin_a.delete(self.image_path(gallery["id"], bad))

                self.assertEqual(r.status_code, 404, f"image_id={bad!r} での削除が {r.status_code}")
                self.assertEqual(self.image_ids(self.as_admin_a, gallery["id"]), before)
