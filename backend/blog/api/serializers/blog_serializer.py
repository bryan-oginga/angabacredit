from rest_framework import serializers

from blog.models import Category, Post, Tag
from blog.utils import format_plain_text_to_html


class CategorySerializer(serializers.ModelSerializer):
    post_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "post_count"]
        read_only_fields = ["slug"]

    def get_post_count(self, obj):
        count = getattr(obj, "post_count", None)
        return count if count is not None else obj.posts.count()


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name", "slug"]


class PostListSerializer(serializers.ModelSerializer):
    """Lightweight — for listing pages."""

    category = CategorySerializer(read_only=True)
    tags = TagSerializer(many=True, read_only=True)
    author_name = serializers.SerializerMethodField()
    featured_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id", "title", "slug", "excerpt", "featured_image_url",
            "featured_image_alt", "author_name", "category", "tags",
            "status", "published_at", "is_featured", "read_time_minutes", "view_count",
        ]

    def get_author_name(self, obj):
        return obj.author_name

    def get_featured_image_url(self, obj):
        return obj.featured_image.url if obj.featured_image else None


class PostDetailSerializer(serializers.ModelSerializer):
    """Full — for single post page and admin edit."""

    category = CategorySerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), source="category", write_only=True, required=False, allow_null=True,
    )
    tags = TagSerializer(many=True, read_only=True)
    tag_ids = serializers.PrimaryKeyRelatedField(
        queryset=Tag.objects.all(), source="tags", many=True, write_only=True, required=False,
    )
    author_name = serializers.SerializerMethodField()
    featured_image = serializers.ImageField(required=False, allow_null=True)
    featured_image_url = serializers.SerializerMethodField()
    og_image = serializers.ImageField(required=False, allow_null=True)
    og_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id", "title", "slug", "excerpt", "body",
            "featured_image", "featured_image_url", "featured_image_alt",
            "author_name", "category", "category_id", "tags", "tag_ids",
            "status", "published_at", "scheduled_at", "is_featured",
            "seo_title", "seo_description", "seo_keywords", "canonical_url",
            "og_title", "og_description", "og_image", "og_image_url",
            "read_time_minutes", "view_count", "created_at", "updated_at",
        ]
        read_only_fields = ["slug", "view_count", "read_time_minutes", "published_at"]

    def get_author_name(self, obj):
        return obj.author_name

    def get_featured_image_url(self, obj):
        return obj.featured_image.url if obj.featured_image else None

    def get_og_image_url(self, obj):
        return obj.og_image.url if obj.og_image else None

    def validate_is_featured(self, value):
        if not value:
            return value
        others = Post.objects.filter(is_featured=True)
        if self.instance is not None:
            others = others.exclude(pk=self.instance.pk)
        if others.count() >= Post.FEATURED_LIMIT:
            titles = "; ".join(others.order_by("-published_at").values_list("title", flat=True)[:Post.FEATURED_LIMIT])
            raise serializers.ValidationError(
                f"Only {Post.FEATURED_LIMIT} posts can be featured on the homepage. "
                f"Unfeature one first: {titles}"
            )
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Legacy posts were authored as plain text with no HTML markup, which
        # collapses to an unreadable blob when rendered. Auto-format those on
        # read; posts already containing real HTML (from the rich text editor)
        # pass through untouched.
        if data.get("body"):
            data["body"] = format_plain_text_to_html(data["body"])
        return data
