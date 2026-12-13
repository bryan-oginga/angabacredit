from django.db.models import F, Q
from django.utils import timezone
from django.views.generic import DetailView, ListView

from home.faqs import faq_schema_json

from .models import Category, Post
from .utils import extract_faqs


class PublishedPostsMixin:
    def published_queryset(self):
        return Post.objects.filter(
            status=Post.STATUS_PUBLISHED, published_at__lte=timezone.now()
        ).select_related("category", "author")


class BlogListView(PublishedPostsMixin, ListView):
    """GET /blog/ — public blog index, server-rendered for SEO."""

    template_name = "public/blog_list.html"
    context_object_name = "posts"
    paginate_by = 6

    def get_queryset(self):
        qs = self.published_queryset()
        category = self.request.GET.get("category")
        tag = self.request.GET.get("tag")
        search = self.request.GET.get("q")
        if category:
            qs = qs.filter(category__slug=category)
        if tag:
            qs = qs.filter(tags__slug=tag)
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(excerpt__icontains=search))
        return qs.distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.all()
        context["active_category"] = self.request.GET.get("category", "")
        context["active_tag"] = self.request.GET.get("tag", "")
        context["search_query"] = self.request.GET.get("q", "")
        return context


class BlogDetailView(PublishedPostsMixin, DetailView):
    """GET /blog/<slug>/ — single post, server-rendered with full SEO metadata."""

    template_name = "public/blog_detail.html"
    context_object_name = "post"

    def get_queryset(self):
        return self.published_queryset()

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        Post.objects.filter(pk=self.object.pk).update(view_count=F("view_count") + 1)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        post = self.object
        related = self.published_queryset().exclude(pk=post.pk)
        related = related.filter(category=post.category) if post.category else related.none()
        context["related_posts"] = related[:3]
        context["categories"] = Category.objects.all()

        faqs = extract_faqs(post.body_html)
        context["faq_schema"] = faq_schema_json(faqs) if faqs else ""
        # Only show "Updated" for real revisions, not same-day edits after publishing.
        context["show_updated"] = (
            post.published_at and post.updated_at.date() > post.published_at.date()
        )
        return context
