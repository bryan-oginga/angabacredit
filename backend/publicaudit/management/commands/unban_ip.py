from django.core.management.base import BaseCommand

from publicaudit.services.ip_ban import unban


class Command(BaseCommand):
    help = "Lift an automatic IP ban: python manage.py unban_ip 1.2.3.4"

    def add_arguments(self, parser):
        parser.add_argument("ip")

    def handle(self, *args, ip, **options):
        if unban(ip):
            self.stdout.write(self.style.SUCCESS(f"Unbanned {ip}"))
        else:
            self.stdout.write(f"{ip} was not banned (cache cleared anyway)")
