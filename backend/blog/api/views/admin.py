import cloudinary.exceptions
import cloudinary.uploader
from django.db.models import Count
from rest_framework import generics, permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from blog.api.serializers import CategorySerializer, PostDetailSerializer, TagSerializer
from blog.models import Category, Post, Tag


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)


class AdminPostListView(generics.ListCreateAPIView):
    """GET/POST /api/v1/blog/admin/posts/ — all posts for the blog manager."""

    serializer_class = PostDetailSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = Post.objects.all()

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


class AdminPostDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PUT/PATCH/DELETE /api/v1/blog/admin/posts/<id>/"""

    serializer_class = PostDetailSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = Post.objects.all()


class CategoryListView(generics.ListCreateAPIView):
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    queryset = Category.objects.annotate(post_count=Count("posts")).order_by("name")


class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """PATCH to rename, DELETE to remove — posts in it become uncategorised (FK is SET_NULL)."""

    serializer_class = CategorySerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = Category.objects.annotate(post_count=Count("posts"))


class TagListView(generics.ListCreateAPIView):
    serializer_class = TagSerializer
    permission_classes = [IsAdminOrReadOnly]
    queryset = Tag.objects.all()


@api_view(["POST"])
@permission_classes([permissions.IsAdminUser])
@parser_classes([MultiPartParser])
def upload_body_image(request):
    """POST /api/v1/blog/admin/upload-image/ — uploads an inline post-body
    image to Cloudinary and returns its URL for insertion into the editor."""
    file = request.FILES.get("image")
    if not file:
        return Response({"detail": "No image file provided."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        result = cloudinary.uploader.upload(file, folder="blog_body_images")
    except cloudinary.exceptions.Error as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    return Response({"url": result["secure_url"]}, status=status.HTTP_201_CREATED)
