from django.utils import timezone
from rest_framework import generics, permissions, filters
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from blog.api.serializers import (
    CategorySerializer,
    PostDetailSerializer,
    PostListSerializer,
    TagSerializer,
)
from blog.models import Category, Post, Tag


class PublicPostListView(generics.ListAPIView):
    """GET /api/v1/blog/posts/ — published posts for the landing page."""

    serializer_class = PostListSerializer
    permission_classes = [permissions.AllowAny]
    filter_backends = [filters.SearchFilter]
    search_fields = ["title", "excerpt", "tags__name", "category__name"]

    def get_queryset(self):
        qs = Post.objects.filter(status=Post.STATUS_PUBLISHED, published_at__lte=timezone.now())
        category = self.request.query_params.get("category")
        tag = self.request.query_params.get("tag")
        if category:
            qs = qs.filter(category__slug=category)
        if tag:
            qs = qs.filter(tags__slug=tag)
        return qs.distinct()


class PublicPostDetailView(generics.RetrieveAPIView):
    """GET /api/v1/blog/posts/<slug>/ — single post for readers."""

    serializer_class = PostDetailSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "slug"

    def get_queryset(self):
        return Post.objects.filter(status=Post.STATUS_PUBLISHED)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.view_count += 1
        instance.save(update_fields=["view_count"])
        return super().retrieve(request, *args, **kwargs)


class PublicCategoryListView(generics.ListAPIView):
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]
    queryset = Category.objects.all()


class PublicTagListView(generics.ListAPIView):
    serializer_class = TagSerializer
    permission_classes = [permissions.AllowAny]
    queryset = Tag.objects.all()


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def blog_stats(request):
    """GET /api/v1/blog/stats/ — for the admin dashboard widget."""
    return Response({
        "total_posts": Post.objects.count(),
        "published": Post.objects.filter(status=Post.STATUS_PUBLISHED).count(),
        "drafts": Post.objects.filter(status=Post.STATUS_DRAFT).count(),
        "scheduled": Post.objects.filter(status=Post.STATUS_SCHEDULED).count(),
        "total_views": sum(Post.objects.values_list("view_count", flat=True)),
    })
