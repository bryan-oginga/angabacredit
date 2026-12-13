from django.db.models import Q
from django.utils import timezone

from clients.models.client import Client

SEGMENTS = {
    "all":               "All clients",
    "active":            "Active workspaces",
    "suspended":         "Suspended workspaces",
    "dormant":           "Dormant (30+ days inactive)",
    "trials_expiring_7": "Trials expiring within 7 days",
}


def resolve_segment(segment_key):
    """Returns a Client queryset for a named segment. Mirrors the filters
    already used by ClientListView's activity/status params, kept here so
    the manual-send flow and the client list stay in sync."""
    now = timezone.now()

    if segment_key == "all":
        return Client.objects.exclude(status=Client.Status.ARCHIVED)

    if segment_key == "active":
        return Client.objects.filter(status=Client.Status.ACTIVE)

    if segment_key == "suspended":
        return Client.objects.filter(status=Client.Status.SUSPENDED)

    if segment_key == "dormant":
        month_ago = now - timezone.timedelta(days=30)
        return Client.objects.filter(
            Q(last_activity_at__lt=month_ago) | Q(last_activity_at__isnull=True)
        ).exclude(status=Client.Status.ARCHIVED)

    if segment_key == "trials_expiring_7":
        week_out = now + timezone.timedelta(days=7)
        return Client.objects.filter(
            status=Client.Status.ACTIVE,
            trial_ends_at__isnull=False,
            trial_ends_at__gte=now,
            trial_ends_at__lte=week_out,
        )

    raise ValueError(f"Unknown segment: {segment_key}")
