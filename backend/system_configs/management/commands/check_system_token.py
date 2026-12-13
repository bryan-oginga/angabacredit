from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone
from system_configs.models.mpesa_access_token import MpesaAccessToken
from system_configs.services.mpesa_client import MpesaClient


class Command(BaseCommand):
    help = "Check and validate M-Pesa access token"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force-refresh",
            action="store_true",
            help="Force request a new token even if one is still valid",
        )
        parser.add_argument(
            "--show-token",
            action="store_true",
            help="Show the full token (hidden by default for security)",
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("🔎 Checking M-Pesa Access Token..."))

        # Display config info
        self.stdout.write("Base URL: " + getattr(settings, "MPESA_BASE_URL", "NOT SET"))
        self.stdout.write(
            "Consumer Key: " + getattr(settings, "MPESA_CONSUMER_KEY", "NOT SET")[:6] + "..."
        )

        # Check latest token
        latest_token = MpesaAccessToken.objects.order_by("-created_at").first()

        if latest_token and latest_token.expires_at > timezone.now() and not options["force_refresh"]:
            self.stdout.write(self.style.SUCCESS("Using existing valid token"))
            token = latest_token.access_token
        else:
            self.stdout.write(self.style.WARNING("Requesting new token..."))
            client = MpesaClient()
            token = client.get_access_token()
            self.stdout.write(self.style.SUCCESS("New token obtained"))

        # Show token
        if options["show_token"]:
            self.stdout.write("Token: " + token)
        else:
            self.stdout.write("Token: " + token[:20] + "...")

        # Expiry info
        db_token = MpesaAccessToken.objects.order_by("-created_at").first()
        if db_token:
            time_remaining = db_token.expires_at - timezone.now()
            status = "VALID" if time_remaining.total_seconds() > 0 else "EXPIRED"
            self.stdout.write(f"Expires at: {db_token.expires_at} ({status})")
