"""
テナント分離（ステップ3）の受け入れテストで使う共通部品。各アプリの tests.py から import する。

方針
- 確かめるのは API の契約（URL・ステータスコード・レスポンスの中身・操作後にデータが残っているか）だけ。
  ビュー・Serializer・QuerySet の書き方には依存しない。
- 実装に依存するのは、テスト用のスクールとユーザーを作る make_school / make_user の 2 関数だけ。
  （API にはスクールを作る口がなく、API で作るユーザーはパスワード未設定のため、ここだけは ORM で作る。）
  モデルの必須項目が変わったら、この 2 関数だけを直す。
- 認証は force_authenticate で済ませる（JWT の発行・検証はこのテストの対象外）。
- アップロードしたファイルはクラスごとの一時ディレクトリ（MEDIA_ROOT）に置き、終わったら消す。
- メールは Django のテストランナーが locmem に差し替えるので、実際には送られない。

ファイル名を test で始めていないのは、Django のテスト探索（test*.py）の対象にしないため。
"""

import shutil
import struct
import tempfile
import uuid
import zlib
import sys
import traceback
from dataclasses import dataclass
from typing import Callable

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

User = get_user_model()
# School のモデルクラスは import パスに依存しないよう、User.school の参照先から取る
School = User._meta.get_field("school").related_model


# ======================================================================
# 実装に依存する部分（ここだけ）
# ======================================================================
def make_school(label: str):
    """テスト用のスクールを作る。School の必須項目が name だけでなければ、ここを直す。"""
    return School.objects.create(name=f"{label}-{uuid.uuid4().hex[:8]}")


def make_user(role: str, school):
    """テスト用のユーザーを作る。User の作り方が変わったら、ここを直す。"""
    return User.objects.create_user(
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.com",
        password="tenant-test-password-1234",
        user_name=f"テスト{role}",
        role=role,
        school=school,
    )


# ======================================================================
# アップロード用のファイル（中身の MIME 判定に通る最小限のもの）
# ======================================================================
def _make_png() -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)  # 1x1, 8bit, RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff"))
        + chunk(b"IEND", b"")
    )


def _make_pdf() -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


PNG_BYTES = _make_png()
PDF_BYTES = _make_pdf()


def png_file(name: str = "image.png") -> SimpleUploadedFile:
    # SimpleUploadedFile は 1 回送ると読み終わってしまうので、毎回新しく作る
    return SimpleUploadedFile(name, PNG_BYTES, content_type="image/png")


def pdf_file(name: str = "document.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, PDF_BYTES, content_type="application/pdf")


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# ======================================================================
# リソースの定義（URL と、作成時に送る multipart の中身）
# ======================================================================
@dataclass(frozen=True)
class Resource:
    name: str
    path: str  # 一覧の URL（末尾スラッシュ付き）
    build: Callable[..., dict]  # build(title, **kwargs) -> multipart の data

    def detail(self, id_) -> str:
        return f"{self.path}{id_}/"


NEWS = Resource(
    "news",
    "/api/news/",
    lambda title: {"title": title, "content": "受け入れテスト", "importance": "false"},
)
FILES = Resource(
    "files",
    "/api/files/",
    lambda title, scope="private": {"title": title, "publication_scope": scope, "attached_file": pdf_file()},
)
GALLERY = Resource(
    "gallery",
    "/api/gallery/",
    lambda title, n_images=1: {
        "title": title,
        "content": "受け入れテスト",
        # 同じ項目名で複数回送られる
        "image_files": [png_file(f"image{i}.png") for i in range(n_images)],
    },
)
TIMESCHEDULE = Resource(
    "timeschedule",
    "/api/timeschedule/",
    lambda title: {"grade": "1", "title": title, "image_file": pdf_file("schedule.pdf")},
)


# ======================================================================
# 共通の土台
# ======================================================================

class ContractAPIClient(APIClient):
    """ビューの例外でテストを止めず 500 として返す。そのとき例外のトレースバックを標準エラーに出す。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.raise_request_exception = False

    def request(self, **kwargs):
        response = super().request(**kwargs)
        exc_info = getattr(response, "exc_info", None)  # テストクライアントが残したビューの例外
        if exc_info:
            print(f"\n----- {kwargs.get('REQUEST_METHOD')} {kwargs.get('PATH_INFO')} でビューが例外を出した -----",
                  file=sys.stderr)
            traceback.print_exception(*exc_info, file=sys.stderr)
        return response


class PortalAPITestCase(APITestCase):
    """スクール A・B と 4 人のユーザーを用意し、ユーザーごとの APIClient を持つ。"""

    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp(prefix="portal-test-media-")
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_root)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media_root, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.school_a = make_school("スクールA")
        cls.school_b = make_school("スクールB")
        cls.admin_a = make_user("admin", cls.school_a)
        cls.viewer_a = make_user("viewer", cls.school_a)
        cls.admin_b = make_user("admin", cls.school_b)
        cls.admin_noschool = make_user("admin", None)

    def setUp(self):
        self.as_admin_a = self.api(self.admin_a)
        self.as_viewer_a = self.api(self.viewer_a)
        self.as_admin_b = self.api(self.admin_b)
        self.as_admin_noschool = self.api(self.admin_noschool)

    @staticmethod
    def api(user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        # ビューで例外が起きたとき、テストを例外で止めずに 500 として受け取る（「404 のはずが 500」を失敗として見せる）
        client.raise_request_exception = False
        return client

    # ---- 便利メソッド ----
    def create(self, resource: Resource, client: APIClient, title: str | None = None, **kwargs) -> dict:
        data = resource.build(title or unique(resource.name), **kwargs)
        r = client.post(resource.path, data, format="multipart")
        self.assertEqual(r.status_code, 201, f"[前提] {resource.name} の作成に失敗: {r.content[:500]!r}")
        return r.json()

    def list_of(self, client: APIClient, path: str) -> list:
        r = client.get(path)
        self.assertEqual(r.status_code, 200, f"GET {path} が {r.status_code}: {r.content[:300]!r}")
        body = r.json()
        self.assertIsInstance(body, list, f"GET {path} が配列を返していない")
        return body

    @staticmethod
    def ids(items) -> set:
        return {str(item["id"]) for item in items}

    @property
    def school_a_id(self) -> str:
        return str(self.school_a.pk)


# ======================================================================
# お知らせ・ファイル・ギャラリー・時間割：一覧と詳細の分離
# ======================================================================
class TenantIsolationContract:
    """
    4 種類のリソースに共通するテスト。TestCase を継承しないので、これ単体では実行されない。
    下の具象クラスで resource を指定し、PortalAPITestCase と組み合わせて使う。
    """

    resource: Resource

    # ---- 一覧：自校の admin が取得 → 他校のデータが含まれない ----
    def test_list_excludes_other_school(self):
        own = self.create(self.resource, self.as_admin_a)
        other = self.create(self.resource, self.as_admin_b)

        items = self.list_of(self.as_admin_a, self.resource.path)

        self.assertNotIn(str(other["id"]), self.ids(items), "他校のデータが一覧に含まれている")
        # 一覧が空でも上は通ってしまうので、自校のデータが出ていることも確かめる
        self.assertIn(str(own["id"]), self.ids(items), "自校のデータが一覧に出ていない")
        foreign = [i["id"] for i in items if str(i.get("school")) != self.school_a_id]
        self.assertEqual(foreign, [], "自校以外（school が違う・null）のデータが含まれている")

    # ---- 詳細：他校の admin が GET / PATCH / DELETE → 404（データは変わらない） ----
    def test_other_school_admin_get_returns_404(self):
        self._assert_other_school_admin_gets_404("GET")

    def test_other_school_admin_patch_returns_404(self):
        self._assert_other_school_admin_gets_404("PATCH")

    def test_other_school_admin_delete_returns_404(self):
        self._assert_other_school_admin_gets_404("DELETE")

    def _assert_other_school_admin_gets_404(self, method: str):
        original_title = unique("original")
        target = self.create(self.resource, self.as_admin_b, title=original_title)
        path = self.resource.detail(target["id"])

        if method == "GET":
            r = self.as_admin_a.get(path)
        elif method == "PATCH":
            r = self.as_admin_a.patch(path, {"title": unique("changed")}, format="multipart")
        else:
            r = self.as_admin_a.delete(path)

        self.assertEqual(r.status_code, 404, f"{method} {path}（他校の admin）が {r.status_code}")

        # 404 を返しつつ実際には更新・削除していた、を見逃さないよう持ち主から確かめる
        after = self.as_admin_b.get(path)
        self.assertEqual(after.status_code, 200, f"他校の admin の {method} のあと、持ち主から見えなくなった")
        self.assertEqual(after.json()["title"], original_title, "他校の admin の操作でタイトルが変わった")

    # ---- 詳細：自校の admin が PATCH / DELETE → 200 / 204 ----
    def test_own_school_admin_can_patch(self):
        target = self.create(self.resource, self.as_admin_a)
        path = self.resource.detail(target["id"])
        new_title = unique("patched")

        r = self.as_admin_a.patch(path, {"title": new_title}, format="multipart")

        self.assertEqual(r.status_code, 200, f"PATCH {path} が {r.status_code}: {r.content[:300]!r}")
        self.assertEqual(r.json()["title"], new_title)
        self.assertEqual(self.as_admin_a.get(path).json()["title"], new_title, "PATCH の結果が保存されていない")

    def test_own_school_admin_can_delete(self):
        target = self.create(self.resource, self.as_admin_a)
        path = self.resource.detail(target["id"])

        r = self.as_admin_a.delete(path)

        self.assertEqual(r.status_code, 204, f"DELETE {path} が {r.status_code}: {r.content[:300]!r}")
        self.assertEqual(self.as_admin_a.get(path).status_code, 404, "DELETE のあとも取得できる")
