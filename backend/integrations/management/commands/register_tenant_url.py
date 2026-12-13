from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context
from clients.models import Client
from integrations.models.mpesa_config import TenantMpesaConfig as MpesaConfig
from integrations.models.register_urls import TenantMpesaURLRegistration as MpesaURLRegistration
from integrations.services.c2b_registration import register_paybill_urls


class Command(BaseCommand):
    help = (
        "Register C2B validation and confirmation URLs with M-Pesa. Every paybill "
        "of a tenant registers the same per-tenant URLs; payments are told apart "
        "by the BusinessShortCode Safaricom sends."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            default=None,
            help='Optional: register URLs for a specific tenant schema name'
        )
        parser.add_argument(
            '--shortcode',
            type=str,
            default=None,
            help='Optional: register only this paybill (default: all of the tenant\'s paybills)'
        )
        parser.add_argument(
            '--response-type',
            type=str,
            default='Completed',
            choices=['Completed', 'Cancelled'],
            help='Response type (default: Completed)'
        )
        parser.add_argument(
            '--force',
            action='store_true',
            default=False,
            help='Force re-registration even if already registered'
        )

    def handle(self, *args, **options):
        tenants = Client.objects.all()
        if options.get('tenant'):
            tenants = tenants.filter(schema_name=options['tenant'])

        if not tenants.exists():
            raise CommandError('No tenants found matching your criteria.')

        response_type = options['response_type']
        force_register = options['force']

        for tenant in tenants:
            self.stdout.write(self.style.NOTICE(f'\n Processing tenant: {tenant.schema_name}'))

            with schema_context(tenant.schema_name):
                configs = MpesaConfig.objects.all()
                if options.get('shortcode'):
                    configs = configs.filter(shortcode=options['shortcode'])
                if not configs.exists():
                    self.stdout.write(
                        self.style.WARNING(f'[{tenant.schema_name}] No matching M-Pesa paybill. Skipping.')
                    )
                    continue

                for config in configs:
                    self._register(tenant, config, response_type, force_register)

        self.stdout.write(self.style.SUCCESS('\nRegistration process completed.'))

    def _register(self, tenant, config, response_type, force_register):
        name = f"{tenant.schema_name}/{config.shortcode}"
        self.stdout.write(f'Short Code: {config.shortcode}{f" ({config.label})" if config.label else ""}')
        self.stdout.write(f'Validation URL: {config.c2b_validation_url}')
        self.stdout.write(f'Confirmation URL: {config.c2b_confirmation_url}')

        if not force_register:
            existing = MpesaURLRegistration.objects.filter(
                short_code=config.shortcode, is_registered=True,
            ).first()
            if existing:
                self.stdout.write(self.style.WARNING(
                    f'URLs already registered for {name} '
                    f'(Registered at: {existing.registered_at}). Use --force to re-register.'
                ))
                return

        try:
            registration = register_paybill_urls(config, response_type=response_type)
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error for {name}: {e}'))
            return

        if registration.is_registered:
            self.stdout.write(self.style.SUCCESS(
                f'URLs registered for {name}: {registration.response_code} {registration.response_description}'
            ))
        else:
            self.stdout.write(self.style.ERROR(
                f'Registration failed for {name}: {registration.response_code} {registration.response_description}'
            ))
