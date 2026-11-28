# ---- テナント分離（ステップ3）の受け入れテスト。共通部品は config/testing.py ----
from config.testing import GALLERY, PortalAPITestCase, TenantIsolationContract, png_file, unique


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


# ---- ギャラリー：PATCH の delete_file_ids と枚数の上限、作成時の delete_file_ids ----
class GalleryUpdateImagesTests(PortalAPITestCase):
    def image_ids(self, gallery_id) -> list:
        r = self.as_admin_a.get(GALLERY.detail(gallery_id))
        self.assertEqual(r.status_code, 200, f"ギャラリーの取得が {r.status_code}")
        return [img["id"] for img in r.json()["images"]]

    def patch(self, gallery_id, data: dict):
        return self.as_admin_a.patch(GALLERY.detail(gallery_id), data, format="multipart")

    def test_delete_two_images_including_two_digit_id(self):
        # 画像の ID は連番なので、2 桁の ID を含むギャラリーができるまで作り直す
        for _ in range(5):
            gallery = self.create(GALLERY, self.as_admin_a, n_images=5)
            ids = [img["id"] for img in gallery["images"]]
            if max(ids) >= 10:
                break
        else:
            self.fail("[前提] 2 桁の画像 ID を含むギャラリーを作れなかった")
        targets = [min(ids), max(ids)]  # max は 2 桁
        expected = [i for i in ids if i not in targets]

        r = self.patch(gallery["id"], {"delete_file_ids": [str(t) for t in targets]})

        self.assertEqual(r.status_code, 200, f"PATCH が {r.status_code}: {r.content[:300]!r}")
        self.assertCountEqual(self.image_ids(gallery["id"]), expected, f"{targets} の 2 枚だけが消えていない")

    def test_full_gallery_delete_one_and_add_one_returns_200(self):
        gallery = self.create(GALLERY, self.as_admin_a, n_images=5)
        target = gallery["images"][0]["id"]

        r = self.patch(gallery["id"], {"delete_file_ids": [str(target)], "image_files": [png_file("new.png")]})

        self.assertEqual(r.status_code, 200, f"PATCH が {r.status_code}: {r.content[:300]!r}")
        after = self.image_ids(gallery["id"])
        self.assertEqual(len(after), 5, "更新後の枚数が 5 枚でない")
        self.assertNotIn(target, after, "削除を指定した画像が残っている")

    def test_full_gallery_delete_foreign_image_and_add_one_returns_400(self):
        gallery = self.create(GALLERY, self.as_admin_a, n_images=5)
        other = self.create(GALLERY, self.as_admin_a, n_images=1)
        foreign = other["images"][0]["id"]
        before = self.image_ids(gallery["id"])

        r = self.patch(gallery["id"], {"delete_file_ids": [str(foreign)], "image_files": [png_file("new.png")]})

        self.assertEqual(r.status_code, 400, f"上限を超えるのに {r.status_code}: {r.content[:300]!r}")
        self.assertEqual(self.image_ids(gallery["id"]), before, "400 なのに画像が変わった")
        self.assertIn(foreign, self.image_ids(other["id"]), "他のギャラリーの画像が消えている")

    def test_non_numeric_delete_file_ids_returns_400(self):
        gallery = self.create(GALLERY, self.as_admin_a, n_images=2)
        before = self.image_ids(gallery["id"])

        r = self.patch(gallery["id"], {"delete_file_ids": ["abc"]})

        self.assertEqual(r.status_code, 400, f"delete_file_ids=abc で {r.status_code}")
        self.assertEqual(self.image_ids(gallery["id"]), before, "画像が変わった")


class GalleryCreateWithDeleteFileIdsTests(PortalAPITestCase):
    def test_create_with_delete_file_ids_returns_201(self):
        existing = self.create(GALLERY, self.as_admin_a, n_images=1)
        existing_image = existing["images"][0]["id"]
        data = GALLERY.build(unique("gallery"), n_images=1)
        data["delete_file_ids"] = [str(existing_image)]

        r = self.as_admin_a.post(GALLERY.path, data, format="multipart")

        self.assertEqual(r.status_code, 201, f"POST /api/gallery/ が {r.status_code}: {r.content[:300]!r}")
        self.assertEqual(len(r.json()["images"]), 1, "作成したギャラリーの画像が 1 枚でない")
        # 作成時の delete_file_ids は無視される（既存のギャラリーの画像は消えない）
        remaining = [img["id"] for img in self.as_admin_a.get(GALLERY.detail(existing["id"])).json()["images"]]
        self.assertIn(existing_image, remaining, "作成時の delete_file_ids で既存の画像が消えた")