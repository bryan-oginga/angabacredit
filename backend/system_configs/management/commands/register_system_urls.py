from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.utils import timezone
from system_configs.models.register_urls import MpesaURLRegistration
from system_configs.services.mpesa_client import MpesaClient


class Command(BaseCommand):
    help = "Register validation and confirmation URLs with M-Pesa"

    def add_arguments(self, parser):
        parser.add_argument(
            "--short-code",
            type=str,
            default=getattr(settings, "MPESA_SHORTCODE", ""),
            help="M-Pesa short code",
        )
        parser.add_argument(
            "--response-type",
            type=str,
            default="Completed",
            choices=["Completed", "Cancelled"],
            help="Response type",
        )
        parser.add_argument(
            "--site-url",
            type=str,
            default=getattr(settings, "SITE_URL", ""),
            help="Base URL of your app (used to build callback URLs)",
        )

    def handle(self, *args, **options):
        short_code = options["short_code"]
        response_type = options["response_type"]
        site_url = (options["site_url"] or getattr(settings, "SITE_URL", "")).rstrip("/")

        if not short_code or not site_url:
            raise CommandError("Short code and site URL are required.")

        validation_url = getattr(settings, "MPESA_C2B_VALIDATION_URL", "")
        confirmation_url = getattr(settings, "MPESA_C2B_CONFIRMATION_URL", "")

        self.stdout.write(self.style.NOTICE("🔗 Registering M-Pesa URLs..."))
        self.stdout.write(f"Short Code: {short_code}")
        self.stdout.write(f"Validation URL: {validation_url}")
        self.stdout.write(f"Confirmation URL: {confirmation_url}")

        # Check existing successful registration
        existing = MpesaURLRegistration.objects.filter(
            short_code=short_code, response_type=response_type, is_registered=True
        ).first()
        if existing:
            self.stdout.write(self.style.WARNING("⚠ URLs already registered."))
            return

        try:
            client = MpesaClient()
            response = client.register_urls(
                short_code=short_code,
                response_type=response_type,
                confirmation_url=confirmation_url,
                validation_url=validation_url,
            )

            # Save result
            response_code = response.get("ResponseCode", "")
            is_success = response_code == "0"

            registration = MpesaURLRegistration.objects.create(
                short_code=short_code,
                response_type=response_type,
                confirmation_url=confirmation_url,
                validation_url=validation_url,
                response_code=response_code,
                response_description=response.get("ResponseDescription", ""),
                is_registered=is_success,
                registered_at=timezone.now() if is_success else None,
            )

            if is_success:
                self.stdout.write(self.style.SUCCESS("✓ URLs registered successfully!"))
                self.stdout.write(f"Registration ID: {registration.id}")
            else:
                self.stdout.write(
                    self.style.ERROR(
                        f"✗ Registration failed: {response.get('ResponseDescription')}"
                    )
                )

        except Exception as e:
            raise CommandError(f"Failed to register URLs: {str(e)}")
