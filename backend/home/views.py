import json
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from blog.models import AUTHOR_BIOS, AUTHOR_PHOTOS, Post

from .faqs import FAQ_PAGE_FAQS, HOME_FAQS, SECURITY_FAQS, faq_schema_json
from .solution_pages import PAGES_AUTHOR, PAGES_UPDATED, SOLUTION_PAGES

logger = logging.getLogger(__name__)


# Nationality words not derivable from the country name ("Kenya" → "kenyan"
# is, "Côte d'Ivoire" → "ivorian" isn't). Country-specific posts stay on the
# blog and the country pages; the homepage speaks to every market.
_DEMONYMS = {"ivorian", "malagasy", "basotho", "motswana", "batswana", "congolese", "beninese",
             "burkinabe", "cameroonian", "egyptian", "ethiopian", "ghanaian", "nigerian", "senegalese",
             "somali", "sudanese", "togolese", "zambian", "zimbabwean", "rwandan", "ugandan", "kenyan",
             "tanzanian", "malawian", "mozambican", "namibian", "south african", "moroccan", "tunisian"}


def _country_words():
    from settings.models.localization_settings import COUNTRIES
    words = set(_DEMONYMS)
    for country in COUNTRIES.values():
        name = (country.get("name") if isinstance(country, dict) else getattr(country, "name", None)) or ""
        if name:
            words.add(name.lower())
    words.update({"drc", "dr congo", "east africa", "west africa"})
    return words


def is_country_specific(post) -> bool:
    """Does this post target one country/region (by title or slug)?"""
    import re
    text = f"{post.title} {post.slug.replace('-', ' ')}".lower()
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in _country_words())


def homepage_posts():
    """The homepage's blog cards: featured posts first (newest first), then the
    newest other posts to fill any empty slots, up to Post.FEATURED_LIMIT.
    Country-specific posts (e.g. "…Every Kenyan Lender Should Know") are left
    out, so visitors from other countries don't read the product as Kenyan only."""
    live = Post.objects.filter(
        status=Post.STATUS_PUBLISHED, published_at__lte=timezone.now()
    ).select_related("category").order_by("-published_at")
    general = lambda qs: [p for p in qs if not is_country_specific(p)]
    posts = general(live.filter(is_featured=True))[:Post.FEATURED_LIMIT]
    if len(posts) < Post.FEATURED_LIMIT:
        posts += general(live.filter(is_featured=False))[:Post.FEATURED_LIMIT - len(posts)]
    return posts


class HomePageView(TemplateView):
    template_name = 'public/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["latest_posts"] = homepage_posts()
        context["home_faqs"] = HOME_FAQS
        context["home_faq_schema"] = faq_schema_json(HOME_FAQS)
        return context

class SolutionPageView(TemplateView):
    """Keyword landing page; content comes from home.solution_pages."""

    template_name = 'public/solution.html'
    page_key = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        page = SOLUTION_PAGES[self.page_key]
        url = f"https://www.lendpoint.africa{self.request.path}"

        related = []
        for target, label in page["related"]:
            if target.startswith("post:"):
                href = reverse("blog:detail", kwargs={"slug": target[len("post:"):]})
            else:
                href = reverse(target)
            related.append({"href": href, "label": label})

        breadcrumbs = {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://www.lendpoint.africa/"},
                {"@type": "ListItem", "position": 2, "name": page["breadcrumb"], "item": url},
            ],
        }

        context.update({
            "page": page,
            "body_template": f"public/solutions/{self.page_key}.html",
            "related_links": related,
            "structured_data": [
                faq_schema_json(page["faqs"]),
                # "</" escaped so text can never close the <script> tag early.
                json.dumps(breadcrumbs).replace("</", "<\\/"),
                json.dumps({
                    "@context": "https://schema.org",
                    "@type": "WebPage",
                    "name": page["title"],
                    "url": url,
                    "dateModified": page.get("updated", PAGES_UPDATED).isoformat(),
                    "author": {"@type": "Person", "name": PAGES_AUTHOR,
                               "description": (AUTHOR_BIOS.get(PAGES_AUTHOR) or {}).get("bio", "")},
                    "publisher": {"@type": "Organization", "name": "LendPoint",
                                  "url": "https://www.lendpoint.africa"},
                }).replace("</", "<\\/"),
            ],
            "updated": page.get("updated", PAGES_UPDATED),
            # Shaped like a blog post so includes/author-avatar.html can render it.
            "page_author": {"author_name": PAGES_AUTHOR, "author_photo": AUTHOR_PHOTOS.get(PAGES_AUTHOR)},
        })
        return context


class ResourcesPageView(TemplateView):
    """GET /resources/: every lending guide, grouped by topic and country."""

    template_name = 'public/resources.html'

    def get_context_data(self, **kwargs):
        from .resources import COUNTRIES, SECTIONS

        context = super().get_context_data(**kwargs)
        posts = {
            p.slug: p for p in Post.objects.filter(
                status=Post.STATUS_PUBLISHED, published_at__lte=timezone.now()
            ).only("slug", "title", "excerpt", "published_at")
        }
        used = set()

        def item(entry):
            if isinstance(entry, str) and entry.startswith("post:"):
                post = posts.get(entry[len("post:"):])
                if post is None:
                    return None
                used.add(post.slug)
                return {"href": reverse("blog:detail", kwargs={"slug": post.slug}), "label": post.title,
                        "summary": post.excerpt}
            name, label = entry
            return {"href": reverse(name), "label": label, "summary": ""}

        countries = []
        for country, slug, page in COUNTRIES:
            guide = posts.get(slug) if slug else None
            if guide:
                used.add(guide.slug)
            countries.append({
                "name": country,
                "guide": {"href": reverse("blog:detail", kwargs={"slug": guide.slug}), "label": guide.title} if guide else None,
                "page": reverse(page) if page else None,
            })

        sections = []
        for section in SECTIONS:
            items = [i for i in (item(e) for e in section["items"]) if i]
            if items:
                sections.append({**section, "items": items})
        more = [
            {"href": reverse("blog:detail", kwargs={"slug": p.slug}), "label": p.title, "summary": p.excerpt}
            for p in sorted(posts.values(), key=lambda p: p.published_at, reverse=True) if p.slug not in used
        ]

        links = [c["guide"]["href"] for c in countries if c["guide"]] + [i["href"] for s in sections for i in s["items"]]
        context.update({
            "countries": countries,
            "sections": sections,
            "more": more,
            "collection_schema": json.dumps({
                "@context": "https://schema.org",
                "@type": "CollectionPage",
                "name": "Lending guides for microfinance lenders, SACCOs and money lenders",
                "url": "https://www.lendpoint.africa/resources/",
                "publisher": {"@type": "Organization", "name": "LendPoint", "url": "https://www.lendpoint.africa"},
                "hasPart": [{"@type": "WebPage", "url": f"https://www.lendpoint.africa{h}"} for h in links],
            }).replace("</", "<\\/"),
        })
        return context


class SecurityPageView(TemplateView):
    template_name = 'public/security.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["faqs"] = SECURITY_FAQS
        context["faq_schema"] = faq_schema_json(SECURITY_FAQS)
        return context


class AboutPageView(TemplateView):
    template_name = 'public/about.html'

class ServicesPageView(TemplateView):
    template_name = 'public/services.html'

class ContactPageView(TemplateView):
    template_name = 'public/contact.html'

class SupportPageView(TemplateView):
    template_name = 'public/support.html'

class LegalPageView(TemplateView):
    """Privacy Policy, Terms of Service and the account-deletion page Google
    Play requires. Content: home/legal_content.py (also the source of the
    mobile app's in-app copy — see scripts/sync_mobile_legal.py)."""
    template_name = 'public/legal_page.html'
    page_key = None

    def get_context_data(self, **kwargs):
        from home import legal_content as legal
        context = super().get_context_data(**kwargs)
        page = legal.PAGES[self.page_key]
        context.update({
            "page": page,
            "blocks": legal.as_template_blocks(page["blocks"]),
            "effective_date": legal.EFFECTIVE_DATE,
            "company": legal.COMPANY,
        })
        return context



class FeaturesPageView(TemplateView):
    template_name = 'public/features.html'

class FaqPageView(TemplateView):
    template_name = 'public/faq.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["faqs"] = FAQ_PAGE_FAQS
        context["faq_schema"] = faq_schema_json(FAQ_PAGE_FAQS)
        return context

class Page404View(TemplateView):
    template_name = 'public/404.html'

class PricingPageView(TemplateView):
    template_name = 'public/pricing.html'


class TrialRegistrationView(TemplateView):
    template_name = 'public/trial-registration.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        plan_slug = self.request.GET.get('plan', 'microfinance')
        if plan_slug not in ('microfinance', 'professional', 'enterprise'):
            plan_slug = 'microfinance'
        context['plan_slug'] = plan_slug
        context['ref'] = self.request.GET.get('ref', '')
        # Country picker: the workspace starts in this market (currency,
        # timezone, phone format), and local 07… numbers are read in it.
        from settings.models.localization_settings import countries_payload
        context['countries'] = countries_payload()
        return context


class ContactSubmitView(View):
    """
    POST /contact/submit/

    Plain (non-DRF) endpoint for the public contact form — this page is
    served from the public schema with no tenant context, so it doesn't
    belong behind the tenant-aware /api/v1/ router. Emails the message to
    SUPPORT_EMAIL and returns JSON for the form's fetch() handler.
    """

    def post(self, request):
        try:
            data = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            data = request.POST

        name = str(data.get('form_name', '')).strip()
        email = str(data.get('form_email', '')).strip()
        message = str(data.get('form_message', '')).strip()

        missing = [f for f, v in (('name', name), ('email', email), ('message', message)) if not v]
        if missing:
            return JsonResponse(
                {'error': f"Missing required fields: {', '.join(missing)}"}, status=400
            )

        try:
            send_mail(
                subject=f'New contact form message from {name}',
                message=f'From: {name} <{email}>\n\n{message}',
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.SUPPORT_EMAIL],
                fail_silently=False,
            )
        except Exception as exc:
            logger.error(f'[Contact] Failed to send message from {email}: {exc}', exc_info=True)
            return JsonResponse(
                {'error': 'Could not send your message right now. Please try again shortly.'},
                status=500,
            )

        return JsonResponse({'message': "Thanks — we'll get back to you within 24 hours."})


def hello(request):
    return JsonResponse({"message": "Hello from Django 👋"})
