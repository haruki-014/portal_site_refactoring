from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.response import Response
from .models import News, NewsReadStatus
from .serializers import NewsSerializer, NewsListSerializer
from permissions import IsAdminOrAuthenticatedReadOnly
from user_management.tenancy import SchoolScopedQuerysetMixin

from django.db.models import Exists, OuterRef



class NewsViewSet(SchoolScopedQuerysetMixin, viewsets.ModelViewSet):
    """
    ニュース一覧・詳細
    GET /api/news/   → 一覧
    GET /api/news/<id>/ → 詳細
    """
    
    queryset = News.objects.select_related("school", "user").order_by("-created_at")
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
        
        read_by_me = NewsReadStatus.objects.filter(
            news=OuterRef("pk"), user=user
        )
        
        return qs.annotate(is_read=Exists(read_by_me))
        
    
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        NewsReadStatus.objects.update_or_create(news=instance, user=request.user)
        
        # 開いている状態のオブジェクトも既読に
        instance.is_read = True

        serializer = self.get_serializer(instance)
        return Response(serializer.data)