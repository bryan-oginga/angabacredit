from django.db import migrations, models
from django.utils import timezone


def feature_initial_posts(apps, schema_editor):
    """Start with the 3 newest published posts that aren't "LendPoint vs …"
    comparisons, so the homepage doesn't switch to showing those. Change the
    picks any time in the admin's blog editor."""
    Post = apps.get_model("blog", "Post")
    if Post.objects.filter(is_featured=True).exists():
        return
    picks = (
        Post.objects.filter(status="published", published_at__lte=timezone.now())
        .exclude(slug__startswith="lendpoint-vs-")
        .order_by("-published_at")
        .values_list("pk", flat=True)[:3]
    )
    Post.objects.filter(pk__in=list(picks)).update(is_featured=True)


class Migration(migrations.Migration):

    dependencies = [
        ("blog", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="post",
            name="is_featured",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text="Show on the homepage. Up to 3 posts; empty slots are filled with the newest posts.",
            ),
        ),
        migrations.RunPython(feature_initial_posts, migrations.RunPython.noop),
    ]
