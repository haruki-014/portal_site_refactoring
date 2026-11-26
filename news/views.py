from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.response import Response
from .models import News, NewsReadStatus
from .serializers import NewsSerializer, NewsListSerializer
from permissions import IsAdminOrAuthenticatedReadOnly
from user_management.tenancy import SchoolScopedQuerysetMixin

from django.db.models import Prefetch



class NewsViewSet(SchoolScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = News.objects.select_related("school").order_by("-created_at")
    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    search_fields = ["title", "content"]

    def get_serializer_class(self):
        if self.action == "list":
            return NewsListSerializer
        return NewsSerializer

    def get_queryset(self):
        user = self.request.user
        qs = super().get_queryset()
        
        return qs.prefetch_related(
            Prefetch(
                "read_statuses",
                queryset=NewsReadStatus.objects.filter(user=user),
                to_attr="user_read_status",
            )
        )
        
    
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()

        if request.user.is_authenticated:
            NewsReadStatus.objects.update_or_create(
                news=instance,
                user=request.user,
            )

        serializer = self.get_serializer(instance)
        return Response(serializer.data)