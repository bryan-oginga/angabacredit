import os
import uuid
import logging
from django.conf import settings
from django.utils.timezone import now
from invoicing.models import Invoice

logger = logging.getLogger(__name__)
base_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')

def create_invoice(client, subscription):
    try:
        invoice = Invoice.objects.create(
            client=client,
            subscription=subscription,
            amount_due=0.00 if subscription.is_trial else subscription.plan.price,
            invoice_type='Trial' if subscription.is_trial else 'Regular',
            invoice_description='Trial Subscription' if subscription.is_trial else 'Regular Subscription',
            status='PAID' if subscription.is_trial else 'NOT PAID',
            payment_method='M-Pesa',
            payment_reference=f'TRIAL-{uuid.uuid4().hex[:8]}' if subscription.is_trial else f'INV-{uuid.uuid4().hex[:8]}',
            is_paid=True if subscription.is_trial else False,
            issue_date=now(),
        )
        logger.info(f"Created invoice {invoice.invoice_number} for {client.schema_name}")
        return invoice
    except Exception as e:
        logger.error(f"Failed to create invoice for client {client.schema_name}: {e}")
        raise


    