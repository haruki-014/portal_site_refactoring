from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.filters import SearchFilter
from django.http import FileResponse, Http404
import os
from .models import TimeSchedule
from .serializers import TimeScheduleSerializer
from permissions import IsAdminOrAuthenticatedReadOnly
from user_management.tenancy import SchoolScopedQuerysetMixin


class TimeScheduleViewSet(SchoolScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = (
        TimeSchedule.objects
        .select_related("school")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    serializer_class = TimeScheduleSerializer
    permission_classes = [IsAdminOrAuthenticatedReadOnly]

    parser_classes = [MultiPartParser, FormParser]
    filter_backends = [SearchFilter]
    search_fields = ["title"]

    def get_queryset(self):
        qs = super().get_queryset()
        grade = self.request.query_params.get("grade")

        if grade and grade.lower() != "all":
            if not grade.isdigit():
                return qs.none()
            qs = qs.filter(grade=int(grade))
        return qs

    def perform_create(self, serializer):
        serializer.save(
            user=self.request.user,
            school=self.request.user.school
        )

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()

        if request.query_params.get("download", "").lower() != "true":
            return Response(self.get_serializer(instance).data)

        image = instance.images.first()
        if not image:
            raise Http404("画像が存在しません")

        try:
            return FileResponse(
                image.attached_file.open(),
                as_attachment=True,
                filename=os.path.basename(image.attached_file.name),
            )
        except Exception:
            raise Http404("ファイルを開けませんでした")