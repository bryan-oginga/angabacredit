from datetime import datetime
from celery import shared_task
import logging
import os
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_invoice_notification_async(self, client_id, invoice_id, pdf_path):
    """
    Sends invoice email + SMS with already-generated PDF.
    Works correctly for both local (with port) and production.
    """
    from clients.models.client import Client
    from invoicing.models import Invoice
    from notifications.services.dispatcher import NotificationDispatcher
    from django.conf import settings

    try:
        client = Client.objects.get(id=client_id)
        invoice = Invoice.objects.get(id=invoice_id, client=client)

        # ✅ Load PDF content
        if not pdf_path or not os.path.exists(pdf_path):
            raise FileNotFoundError(f"Invoice PDF missing: {pdf_path}")

        with open(pdf_path, 'rb') as f:
            pdf_content = f.read()

        attachments = [
            (f"INVOICE-{invoice.invoice_number}.pdf", pdf_content, 'application/pdf')
        ]

        # ✅ Extract base domain + port if running locally
        tenant_url_scheme = getattr(settings, "TENANT_URL_SCHEME", "https")
        base_domain = getattr(settings, "BASE_DOMAIN")

        # Parse SITE_URL to detect if we are in dev with a port
        parsed_site = urlparse(getattr(settings, "SITE_URL"))
        port_suffix = f":{parsed_site.port}" if parsed_site.port else ""

        # ✅ Build correct tenant domain
        # Local dev → jomoaa.127.0.0.1.sslip.io:8000
        # Production → jomoaa.lendpoint.africa
        tenant_domain = f"{client.subdomain}.{base_domain}{port_suffix}"

        # ✅ Final tenant invoice link
        invoice_link = f"{tenant_url_scheme}://{tenant_domain}/invoices/{invoice.id}"

        # ✅ Build notification context
        context = {
            "client_name": f"{client.first_name} {client.last_name}",
            "invoice_number": invoice.invoice_number,
            "amount_due": invoice.amount_due,
            "due_date": invoice.due_date.strftime('%Y-%m-%d') if invoice.due_date else "N/A",
            "platform_name": getattr(settings, "PLATFORM_NAME", "Your Lending Platform"),
            "support_email": getattr(settings, "SUPPORT_EMAIL", "support@example.com"),
            "invoice_link": invoice_link,
            "current_year": datetime.now().year,
        }

        # ✅ Trigger dispatcher for both Email + SMS
        NotificationDispatcher().trigger(
            event="invoice_generated",
            recipient=client,
            context=context,
            attachments=attachments
        )

        logger.info(
            f"Invoice notification sent for {client.organization_name} invoice={invoice.invoice_number}"
        )

    except Exception as e:
        logger.error(
            f"Error sending invoice notification for client={client_id}, invoice={invoice_id}: {str(e)}"
        )
        raise self.retry(exc=e)
