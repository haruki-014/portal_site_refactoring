from django.db import models
from django.conf import settings
import uuid


class AuditLog(models.Model):
    """
    UC10: 監査ログモデル

    - log_id: UUID
    - operator_user: 操作したユーザー
    - target_user: 対象ユーザー（いなければ null）
    - action: 操作種別（例: user_create / user_update / user_delete / login / logout / user_status_change）
    - action_detail: 操作内容の詳細（JSON文字列や人間向け説明テキスト）
    - ip_address: 操作者のIPアドレス
    - user_agent: ブラウザなどのユーザーエージェント
    - created_at: 操作日時
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    operator_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs_as_operator',
        help_text="操作を実行したユーザー",
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs_as_target',
        help_text="操作対象ユーザー（該当しない場合はNULL）",
    )

    # School を正式に追加
    school = models.ForeignKey(
        "user_management.School",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        verbose_name="対象スクール",
    )

    action = models.CharField(max_length=100)
    action_detail = models.TextField(blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]

    @classmethod
    def create_log(
        cls,
        *,
        action,
        operator_user=None,
        target_user=None,
        request=None,
        action_detail="",
        school=None
        ):
        """
        監査ログを1件登録する。監査ログの作成はすべてこのメソッドを通す。
        - request を渡すと、接続元の IP アドレスとユーザーエージェントを記録する
        - school を省略すると、操作者 → 対象ユーザーの順にスクールを補う
        """
        ip = None
        ua = ""
        if request is not None:
            # プロキシを挟まない前提で REMOTE_ADDR を使う。
            ip = request.META.get("REMOTE_ADDR") or None
            ua_max = cls._meta.get_field("user_agent").max_length
            ua = request.META.get("HTTP_USER_AGENT", "")[:ua_max]
            
        if school is None:
            school = (
                getattr(operator_user, "school", None)
                or getattr(target_user, "school", None)
            )

        return cls.objects.create(
            operator_user=operator_user,
            target_user=target_user,
            school=school,
            action=action,
            action_detail=action_detail,
            ip_address=ip,
            user_agent=ua,
        )