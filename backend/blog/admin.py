from django.contrib import admin

from blog.models import Category, Post, Tag


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ["title", "status", "is_featured", "category", "published_at", "view_count"]
    list_filter = ["status", "is_featured", "category"]
    list_editable = ["is_featured"]
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ["title", "excerpt"]


admin.site.register(Category)
admin.site.register(Tag)
