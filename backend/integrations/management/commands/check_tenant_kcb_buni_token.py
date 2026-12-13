from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import schema_context
from clients.models import Client
from integrations.models.kcb_buni_access_token import TenantKcbBuniAccessToken as BuniAccessToken
from integrations.models.kcb_buni_config import TenantKcbBuniConfig as BuniConfig
from integrations.services.kcb_buni_service import BuniClient


class Command(BaseCommand):
    help = "Check and validate KCB Buni access tokens for tenants (DB storage instead of cache)."

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            default=None,
            help='Optional: check token for a specific tenant schema name'
        )
        parser.add_argument(
            '--force-refresh',
            action='store_true',
            default=False,
            help='Force request a new token even if one is still valid'
        )
        parser.add_argument(
            '--show-token',
            action='store_true',
            default=False,
            help='Show the full token (hidden by default for security)'
        )

    def handle(self, *args, **options):
        tenants = Client.objects.all()
        if options.get('tenant'):
            tenants = tenants.filter(schema_name=options['tenant'])

        if not tenants.exists():
            self.stdout.write(self.style.WARNING('No tenants found matching your criteria.'))
            return

        for tenant in tenants:
            with schema_context(tenant.schema_name):
                config = BuniConfig.objects.first()
                if not config:
                    self.stdout.write(self.style.WARNING(f'[{tenant.schema_name}] No KcbBuniConfig found.'))
                    continue

                access_token = BuniAccessToken.objects.order_by('-created_at').first()
                token_status = 'EXISTING'

                if (
                    not access_token
                    or options.get('force_refresh')
                    or access_token.expires_at <= timezone.now()
                ):
                    self.stdout.write(self.style.NOTICE(f'[{tenant.schema_name}] Requesting new token...'))
                    client = BuniClient(config)
                    try:
                        token, expires_in = client.get_access_token()
                        expires_at = timezone.now() + timezone.timedelta(seconds=expires_in)

                        access_token = BuniAccessToken.objects.create(
                            token=token,
                            expires_at=expires_at,
                        )
                        token_status = 'NEW'
                    except Exception as e:
                        self.stdout.write(
                            self.style.ERROR(f'[{tenant.schema_name}] Failed to fetch token: {e}')
                        )
                        continue

                if options.get('show_token'):
                    display_token = access_token.token
                else:
                    display_token = access_token.token[:20] + '...' if access_token.token else 'N/A'

                self.stdout.write(
                    f'[{tenant.schema_name}] Token ({token_status}, expires {access_token.expires_at}): {display_token}'
                )
