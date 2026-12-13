from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
import logging
from django_tenants.utils import schema_context

from integrations.services.mpesa_service import MpesaClient
from finance.models.c2b_transactions import MpesaC2BTransaction
from integrations.models.mpesa_config import TenantMpesaConfig

logger = logging.getLogger('integrations.repayment_callback')


class Command(BaseCommand):
    help = 'Simulate an M-Pesa C2B payment for testing (sandbox only).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--shortcode',
            type=str,
            required=True,
            help='M-Pesa short code (sandbox only)'
        )
        parser.add_argument(
            '--amount',
            type=int,
            required=True,
            help='Transaction amount'
        )
        parser.add_argument(
            '--msisdn',
            type=str,
            default='254708374149',
            help='Customer phone number (default: 254708374149 for sandbox)'
        )
        parser.add_argument(
            '--billref',
            type=str,
            default='CR283G',
            help='Bill reference number (optional)'
        )
        parser.add_argument(
            '--schema',
            type=str,
            required=True,
            help='Tenant schema to simulate payment in'
        )

    def handle(self, *args, **options):
        shortcode = options['shortcode']
        amount = options['amount']
        msisdn = options['msisdn']
        billref = options['billref']
        schema_name = options['schema']

        self.stdout.write(self.style.HTTP_INFO(
            f"Simulating M-Pesa payment in schema '{schema_name}'..."
        ))

        try:
            # ✅ Switch to tenant schema
            with schema_context(schema_name):
                config = TenantMpesaConfig.primary()
                if not config:
                    raise CommandError(f"No MpesaConfig found for schema '{schema_name}'")

                mpesa_client = MpesaClient(config)
                response = mpesa_client.simulate_c2b_payment(
                    shortcode=shortcode,
                    amount=amount,
                    msisdn=msisdn,
                    bill_ref_number=billref
                )

                # Log & save transaction
                from django.utils import timezone

                transaction = MpesaC2BTransaction.objects.create(
                    transaction_type="Pay Bill",  # or "Buy Goods" depending on your config
                    trans_amount=amount,
                    trans_time=timezone.now().strftime("%Y%m%d%H%M%S"),  # required field
                    business_short_code=shortcode,
                    bill_ref_number=billref,
                    msisdn=msisdn,
                    status="completed" if response.get("ResponseCode") == "0" else "failed",
                    validation_response=str(response)  # optional: store raw JSON as text here
                )


                if response.get("ResponseCode") == "0":
                    self.stdout.write(self.style.SUCCESS("Payment simulation successful!"))
                    self.stdout.write(f"Transaction ID: {transaction.id}")
                    self.stdout.write(f"Conversation ID: {response.get('OriginatorCoversationID')}")
                else:
                    self.stdout.write(self.style.ERROR("Payment simulation failed"))
                    self.stdout.write(f"Reason: {response.get('ResponseDescription')}")

        except Exception as e:
            error_msg = f"Simulation failed: {str(e)}"
            self.stdout.write(self.style.ERROR(error_msg))
            logger.error(error_msg, exc_info=True)
            raise CommandError(error_msg)
