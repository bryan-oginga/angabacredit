import logging
from django.conf import settings
from invoicing.utils.generate_invoice import create_invoice
from invoicing.utils.generate_invoice_pdf import generate_invoice_pdf

logger = logging.getLogger(__name__)
base_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')

class InvoiceService:
    def __init__(self, client, subscription):
        self.client = client
        self.subscription = subscription

    def create_invoice(self):
        """
        Creates a new invoice for the given client + subscription.
        Returns the created invoice object.
        """
        invoice = create_invoice(self.client, self.subscription)
        logger.info(f"Invoice {invoice.invoice_number} created for {self.client.subdomain}")
        return invoice

    def generate_pdf_invoice(self, invoice):
        """
        Generates a PDF for an existing invoice.
        Returns the file path to the generated PDF.
        """
        pdf_path = generate_invoice_pdf(invoice)
        logger.info(f"Generated PDF for invoice {invoice.invoice_number} -> {pdf_path}")
        return pdf_path
