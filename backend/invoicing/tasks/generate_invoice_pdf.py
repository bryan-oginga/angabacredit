from datetime import datetime
from celery import shared_task
import logging
logger = logging.getLogger(__name__)
import traceback
import os

@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 3, 'countdown': 30})
def generate_invoice_pdf_task(self, client_id, invoice_id):
    """
    Generates an invoice PDF, then triggers the notification task.
    """
    try:
        from clients.models.client import Client
        from invoicing.models import Invoice
        from invoicing.services import InvoiceService
        from subscriptions.services import SubscriptionService
        
        # Fetch client
        client = Client.objects.filter(id=client_id).first()
        if not client:
            raise ValueError(f"client with ID {client_id} not found.")
        
        # Fetch invoice
        invoice = Invoice.objects.filter(id=invoice_id, client=client).first()
        if not invoice:
            raise ValueError(f"Invoice with ID {invoice_id} not found for client {client.subdomain}.")

        logger.info(f"Generating PDF for invoice={invoice.invoice_number} ({invoice_id}) tenant={client.subdomain}")

        # We still need subscription because InvoiceService requires it
        subscription = SubscriptionService().ensure_trial(client)
        invoice_service = InvoiceService(client, subscription)
        
        # Pass the invoice object explicitly
        pdf_path = invoice_service.generate_pdf_invoice(invoice)
        if not pdf_path:
            raise ValueError("Invoice PDF generation returned None")

        logger.info(f"Invoice PDF generated at {pdf_path} for {client.subdomain}")

        # Chain to notification task
        from .send_invoice_notification import send_invoice_notification_async
        send_invoice_notification_async.apply_async(
            args=[client.id, invoice.id, pdf_path],
            countdown=5  # slight delay before sending email
        )

        return {"status": "success", "pdf_path": pdf_path, "invoice": invoice.invoice_number}

    except Exception as e:
        logger.error(f"PDF generation failed: client={client_id}, invoice={invoice_id}, error={e}")
        logger.error(traceback.format_exc())
        raise  # triggers Celery retry
