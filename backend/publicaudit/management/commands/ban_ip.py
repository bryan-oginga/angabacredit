from django.core.management.base import BaseCommand

from publicaudit.services.ip_ban import ban


class Command(BaseCommand):
    help = "Ban an IP by hand: python manage.py ban_ip 1.2.3.4 [--days 30] (0 = permanent)"

    def add_arguments(self, parser):
        parser.add_argument("ip")
        parser.add_argument("--days", type=int, default=0)
        parser.add_argument("--note", default="")

    def handle(self, *args, ip, days, note, **options):
        if ban(ip, "manual", note, days=days):  # 0 → permanent
            self.stdout.write(self.style.SUCCESS(f"Banned {ip} ({days or 'permanent'} days)"))
        else:
            self.stdout.write(f"{ip} not banned: already banned, or protected (private/Safaricom/allowlist)")
