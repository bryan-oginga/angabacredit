from cloudinary.models import CloudinaryField
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

# Author headshots, keyed by display name. Each stem has a 192x192 .webp and a
# .jpg fallback under staticfiles/. Authors without an entry show their initial.
AUTHOR_PHOTOS = {
    "Brian Oginga": "lassets/images/authors/brian-oginga",
}

# Author bios for the "About the author" box and the Person JSON-LD.
AUTHOR_BIOS = {
    "Brian Oginga": {
        "bio": (
            "Brian Oginga builds LendPoint at Brilio Technologies. He has a background in software "
            "engineering and in digital banking and fintech ecosystems, and writes LendPoint's guides "
            "on lending, M-Pesa and Kenyan lending regulation."
        ),
        "knows_about": [
            "Software engineering", "Digital banking", "Fintech", "Loan management systems",
            "M-Pesa integration", "Kenyan lending regulation",
        ],
    },
}


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(unique=True, max_length=120)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(unique=True, max_length=70)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Post(models.Model):
    # How many posts the homepage "From the blog" section shows (and can be featured).
    FEATURED_LIMIT = 3

    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_SCHEDULED = "scheduled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_SCHEDULED, "Scheduled"),
    ]

    # Content
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, max_length=250, blank=True)
    excerpt = models.TextField(max_length=300, help_text="Short summary shown in listing and SEO description")
    body = models.TextField(help_text="Full post content — supports HTML")
    featured_image = CloudinaryField("image", blank=True, null=True)
    featured_image_alt = models.CharField(max_length=200, blank=True)

    # Relations
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="blog_posts")
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="posts")
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")

    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    is_featured = models.BooleanField(
        default=False, db_index=True,
        help_text="Show on the homepage. Up to 3 posts; empty slots are filled with the newest posts.",
    )

    # SEO
    seo_title = models.CharField(max_length=70, blank=True, help_text="Overrides title for browser tab and Google (max 60 chars)")
    seo_description = models.CharField(max_length=160, blank=True, help_text="Meta description for Google (max 155 chars)")
    seo_keywords = models.CharField(max_length=300, blank=True, help_text="Comma-separated keywords")
    canonical_url = models.URLField(blank=True, help_text="Leave blank to auto-generate")

    # Open Graph (social sharing)
    og_title = models.CharField(max_length=200, blank=True)
    og_description = models.TextField(max_length=300, blank=True)
    og_image = CloudinaryField("og_image", blank=True, null=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Analytics
    view_count = models.PositiveIntegerField(default=0)
    read_time_minutes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        word_count = len(self.body.split())
        self.read_time_minutes = max(1, word_count // 200)
        if self.status == self.STATUS_PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title

    @property
    def author_name(self):
        if not self.author:
            return "LendPoint"
        full_name = f"{self.author.first_name or ''} {self.author.last_name or ''}".strip()
        return full_name or "LendPoint"

    @property
    def author_photo(self):
        """Static path stem of the author's headshot (".webp" and ".jpg" both exist), or None."""
        return AUTHOR_PHOTOS.get(self.author_name)

    @property
    def author_bio(self):
        """Bio text for the author box, or None."""
        return (AUTHOR_BIOS.get(self.author_name) or {}).get("bio")

    @property
    def author_knows_about(self):
        return (AUTHOR_BIOS.get(self.author_name) or {}).get("knows_about", [])

    @property
    def body_html(self):
        from .utils import enhance_post_html, format_plain_text_to_html
        return enhance_post_html(format_plain_text_to_html(self.body))

    @property
    def seo_title_display(self):
        return self.seo_title or self.title

    @property
    def seo_description_display(self):
        return self.seo_description or self.excerpt

    @property
    def og_title_display(self):
        return self.og_title or self.title

    @property
    def og_description_display(self):
        return self.og_description or self.excerpt
