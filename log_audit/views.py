# log_audit/views.py
from rest_framework import viewsets
from rest_framework.decorators import action
from django.http import StreamingHttpResponse
from django.utils import timezone
import csv

from .models import AuditLog
from .serializers import AuditLogSerializer
from permissions import IsPortalAdmin
from user_management.tenancy import SchoolScopedQuerysetMixin


CSV_HEADER = [
    "created_at", "action", "operator_email", "target_email",
    "school_name", "action_detail", "ip_address", "user_agent",
    ]

# Excel などで数式として解釈される先頭文字（CSV インジェクション対策）   
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class _Echo:
        """csv.writer の書き込み先。書かれた1行分の文字列をそのまま返す（メモリに溜めない）"""

        def write(self, value):
            return value


def _cell(value) -> str:
    """CSV の1セル分の文字列にする。None は空文字、数式に見える値は先頭に ' を付ける"""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        text = "'" + text
    return text


class AuditLogViewSet(SchoolScopedQuerysetMixin, viewsets.ReadOnlyModelViewSet):
    """
    UC10: AuditLog 一覧・詳細（閲覧専用）
    GET /api/logs/   → 一覧
    GET /api/logs/<id>/ → 詳細
    GET /api/logs/export/ → CSV エクスポート
    """
    
    queryset = AuditLog.objects.select_related(
        "operator_user", "target_user", "school"
    ).order_by("-created_at")
    serializer_class = AuditLogSerializer
    permission_classes = [IsPortalAdmin]

    @action(detail=False, methods=["get"], url_path="export")
    def export_csv(self, request):
        """監査ログを CSV でストリーミングダウンロードする（Excel で開けるよう UTF-8 の BOM 付き）"""
        logs = self.get_queryset()
        writer = csv.writer(_Echo())

        def rows():
            yield "\ufeff"                        # BOM: Excel に UTF-8 だと伝える
            yield writer.writerow(CSV_HEADER)
            for log in logs.iterator():           # 1件ずつ読み、全件をメモリに載せない
                yield writer.writerow([
                    _cell(timezone.localtime(log.created_at).strftime("%Y-%m-%d %H:%M:%S")),
                    _cell(log.action),
                    _cell(log.operator_user.email if log.operator_user else None),
                    _cell(log.target_user.email if log.target_user else None),
                    _cell(log.school.name if log.school else None),
                    _cell(log.action_detail),
                    _cell(log.ip_address),
                    _cell(log.user_agent),
                ])

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="audit_logs.csv"'
        return response