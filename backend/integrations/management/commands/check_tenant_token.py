from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import schema_context
from clients.models import Client
from integrations.models.mpesa_access_token import TenantMpesaAccessToken as MpesaAccessToken
from integrations.models.mpesa_config import TenantMpesaConfig as MpesaConfig
from integrations.services.mpesa_service import MpesaClient


class Command(BaseCommand):
    help = "Check and validate M-Pesa access tokens for tenants (DB storage instead of cache)."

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
                config = MpesaConfig.primary()
                if not config:
                    self.stdout.write(self.style.WARNING(f'[{tenant.schema_name}] No MpesaConfig found.'))
                    continue

                # Fetch latest token for this tenant
                access_token = MpesaAccessToken.objects.order_by('-created_at').first()
                token_status = 'EXISTING'

                # Check expiry
                if (
                    not access_token
                    or options.get('force_refresh')
                    or access_token.expires_at <= timezone.now()
                ):
                    self.stdout.write(self.style.NOTICE(f'[{tenant.schema_name}] Requesting new token...'))
                    client = MpesaClient(config)
                    try:
                        # Get the token response
                        token_response = client.get_access_token()
                        
                        # Debug: Check what we're getting
                        self.stdout.write(self.style.WARNING(f'DEBUG: token_response type: {type(token_response)}'))
                        self.stdout.write(self.style.WARNING(f'DEBUG: token_response value: {token_response}'))
                        
                        # Handle different return formats
                        if isinstance(token_response, tuple) and len(token_response) == 2:
                            token, expires_in = token_response
                        elif isinstance(token_response, dict):
                            token = token_response.get('access_token')
                            expires_in = int(token_response.get('expires_in', 3600))
                        elif isinstance(token_response, str):
                            # If it just returns the token string
                            token = token_response
                            expires_in = 3600  # Default 1 hour
                        else:
                            raise ValueError(f'Unexpected token response format: {token_response}')
                        
                        expires_at = timezone.now() + timezone.timedelta(seconds=expires_in)

                        access_token = MpesaAccessToken.objects.create(
                            token=token,
                            expires_at=expires_at,
                        )
                        token_status = 'NEW'
                    except Exception as e:
                        self.stdout.write(
                            self.style.ERROR(f'[{tenant.schema_name}] Failed to fetch token: {e}')
                        )
                        import traceback
                        self.stdout.write(self.style.ERROR(traceback.format_exc()))
                        continue

                # Display token safely
                if options.get('show_token'):
                    display_token = access_token.token
                else:
                    display_token = access_token.token[:20] + '...' if access_token.token else 'N/A'

                self.stdout.write(
                    f'[{tenant.schema_name}] Token ({token_status}, expires {access_token.expires_at}): {display_token}'
                )