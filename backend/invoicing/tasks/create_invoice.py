from celery import shared_task
import logging
logger = logging.getLogger(__name__)
import traceback


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 3, 'countdown': 45})
def create_invoice(self, client_id):
    """Create trial invoice and queue PDF generation"""
    from onboarding.utils.client_onboarding import check_client_exists
    
    try:
        client_id = int(client_id)
        logger.info(f"Creating trial invoice for client ID {client_id}")
        client = check_client_exists(client_id)
        
        if not client:
            logger.warning(f"client with ID {client_id} not found.")
            return f"client with ID {client_id} not found."
        
        logger.info(f"Starting trial invoice creation for client ID {client_id} - {client.subdomain}")
        
        from subscriptions.services import SubscriptionService
        from invoicing.services import InvoiceService
        
        subscription = SubscriptionService().ensure_trial(client)
        invoice_service = InvoiceService(client, subscription)
        
        # ✅ Correct call: no extra params
        invoice = invoice_service.create_invoice()
        
        if not invoice:
            raise ValueError("Invoice creation returned None")
        
        logger.info(f"Created trial invoice {invoice.invoice_number} for client {client.subdomain}")
        
        # ✅ Pass both client_id and invoice_id
        from invoicing.tasks.generate_invoice_pdf import generate_invoice_pdf_task
        generate_invoice_pdf_task.apply_async(
            args=[client.id, invoice.id],
            countdown=10
        )
        
        logger.info(f"Trial invoice created successfully for client {client.subdomain}")
        return f"Trial invoice {invoice.invoice_number} created for client {client.subdomain}"
    
    except Exception as e:
        logger.error(f"Error creating trial invoice for client ID {client_id}: {str(e)}")
        logger.error(traceback.format_exc())
        
        if self.request.retries >= self.max_retries:
            logger.error(f"Max retries reached for invoice creation. client: {client_id}")
            return f"Failed to create invoice for client {client_id} after {self.max_retries} retries"
        raise
