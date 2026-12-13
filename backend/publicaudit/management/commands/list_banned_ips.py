from django.core.management.base import BaseCommand
from django.utils import timezone

from publicaudit.models import BannedIP


class Command(BaseCommand):
    help = "List current IP bans."

    def handle(self, *args, **options):
        now = timezone.now()
        bans = [b for b in BannedIP.objects.all() if not b.expires_at or b.expires_at > now]
        if not bans:
            self.stdout.write("No active bans.")
        for b in bans:
            until = b.expires_at.strftime("%Y-%m-%d %H:%M") if b.expires_at else "permanent"
            self.stdout.write(f"{b.ip_address:<40} {b.reason:<17} until {until}  "
                              f"blocked={b.blocked_requests}  {b.detail[:80]}")
