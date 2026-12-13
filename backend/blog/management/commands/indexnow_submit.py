from django.core.management.base import BaseCommand
from django.urls import set_urlconf

from blog.indexnow import submit_urls


class Command(BaseCommand):
    help = "Submit every sitemap URL (static pages, landing pages and published posts) to IndexNow."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the URLs without submitting.")

    def handle(self, *args, **options):
        from django.conf import settings
        from django_tenants.utils import schema_context

        from blog.sitemaps import BlogPostSitemap
        from home.sitemaps import StaticViewSitemap

        set_urlconf("lendpoint.public_urls")
        base = f"https://{settings.INDEXNOW_HOST}"
        with schema_context("public"):
            urls = []
            for sitemap in (StaticViewSitemap(), BlogPostSitemap()):
                urls += [base + sitemap.location(item) for item in sitemap.items()]

        self.stdout.write(f"{len(urls)} URLs")
        if options["dry_run"]:
            self.stdout.write("\n".join(urls))
            return
        if not settings.INDEXNOW_ENABLED:
            self.stdout.write("INDEXNOW_ENABLED is off (non-prod); nothing submitted. Use --dry-run to list.")
            return
        self.stdout.write(f"IndexNow response: HTTP {submit_urls(urls)}")
