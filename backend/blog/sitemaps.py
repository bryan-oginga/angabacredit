from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils import timezone

from .models import Post


class BlogPostSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7
    protocol = "https"

    def get_domain(self, site=None):
        return "www.lendpoint.africa"

    def items(self):
        posts = Post.objects.filter(
            status=Post.STATUS_PUBLISHED, published_at__lte=timezone.now()
        ).order_by("-published_at")
        # A post whose canonical_url points at another page has asked search
        # engines to index that page instead — listing it here would send a
        # conflicting signal (Search Console flags it as "Alternate page").
        return [p for p in posts if not p.canonical_url or p.canonical_url.rstrip("/").endswith(f"/blog/{p.slug}")]

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return reverse("blog:detail", kwargs={"slug": obj.slug})
