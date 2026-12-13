from django.urls import path

from blog.api.views import admin as admin_views
from blog.api.views import public as public_views

urlpatterns = [
    # Public
    path("posts/", public_views.PublicPostListView.as_view()),
    path("posts/<slug:slug>/", public_views.PublicPostDetailView.as_view()),
    path("categories/", public_views.PublicCategoryListView.as_view()),
    path("tags/", public_views.PublicTagListView.as_view()),
    path("stats/", public_views.blog_stats),

    # Admin (blog manager)
    path("admin/posts/", admin_views.AdminPostListView.as_view()),
    path("admin/posts/<int:pk>/", admin_views.AdminPostDetailView.as_view()),
    path("admin/categories/", admin_views.CategoryListView.as_view()),
    path("admin/categories/<int:pk>/", admin_views.CategoryDetailView.as_view()),
    path("admin/tags/", admin_views.TagListView.as_view()),
    path("admin/upload-image/", admin_views.upload_body_image),
]
