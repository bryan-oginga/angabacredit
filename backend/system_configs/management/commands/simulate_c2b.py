from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
import logging

from system_configs.services.mpesa_client import MpesaClient
from finance.models.c2b_transactions import MpesaTransaction
logger = logging.getLogger('system_configs')


class Command(BaseCommand):
    help = 'Simulate an M-Pesa C2B payment for testing (sandbox only).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--short-code',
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
            '--bill-ref',
            type=str,
            default='',
            help='Bill reference number (optional)'
        )

    def handle(self, *args, **options):
        short_code = options['short_code']
        amount = options['amount']
        msisdn = options['msisdn']
        bill_ref = options['bill_ref']

        self.stdout.write(self.style.HTTP_INFO('Simulating M-Pesa payment...'))

        try:
            mpesa_client = MpesaClient()
            response = mpesa_client.simulate_c2b_payment(
                short_code=short_code,
                amount=amount,
                msisdn=msisdn,
                bill_ref_number=bill_ref
            )

            # Log & save transaction
            transaction = MpesaTransaction.objects.create(
                transaction_type="Simulation",
                short_code=short_code,
                msisdn=msisdn,
                amount=amount,
                bill_ref_number=bill_ref,
                raw_response=response,
                status="Success" if response.get("ResponseCode") == "0" else "Failed",
                created_at=timezone.now(),
            )

            if response.get("ResponseCode") == "0":
                self.stdout.write(self.style.SUCCESS("✓ Payment simulation successful!"))
                self.stdout.write(f"Transaction ID: {transaction.id}")
                self.stdout.write(f"Conversation ID: {response.get('ConversationID')}")
            else:
                self.stdout.write(self.style.ERROR("✗ Payment simulation failed"))
                self.stdout.write(f"Reason: {response.get('ResponseDescription')}")

        except Exception as e:
            error_msg = f"Simulation failed: {str(e)}"
            self.stdout.write(self.style.ERROR(error_msg))
            logger.error(error_msg, exc_info=True)
            raise CommandError(error_msg)
