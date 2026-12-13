from django.db import transaction
from subscriptions.services import SubscriptionService
from invoicing.services import InvoiceService
from clients.services.admin_service import clientAdminService
from django.utils import timezone
import logging
from celery import chain
from django.conf import settings 

base_domain = settings.BASE_DOMAIN
logger = logging.getLogger(__name__)

class ClientOnboardingService:
    def __init__(self, client, admin_user=None, raw_password=None):
        self.client = client
        self.admin_user = admin_user
        self.raw_password = raw_password
        self.subscription_service = SubscriptionService()
        self.invoice_service = InvoiceService()
        self.admin_service = clientAdminService()

    
    def _create_client_admin(self):
        """Create client administrator - runs in client schema context."""
        try:
            # This runs within schema_context in execute_onboarding
            self.admin_user = self.admin_service.create_client_admin(self.client)
            if not self.admin_user:
                raise ValueError("Admin user creation returned None")
            logger.info(f"Admin user created: {self.admin_user.first_name}")
            
        except Exception as e:
            logger.error(f"Admin creation failed: {e}")
            raise
        
        
    def create_trial_subscription(self):
        """Get or create trial subscription for the client."""
        try:
            subscription = self.subscription_service.ensure_trial(self.client)
            if not subscription:
                raise ValueError("Subscription creation returned None")
            logger.info(f"Trial subscription retrieved/created for client {self.client.schema_name}")
            return subscription
        except Exception as e:
            logger.error(f"Failed to get/create trial subscription: {e}")
            raise
    
    def create_trial_invoice(self, subscription):
        """Create trial invoice for the client."""
        try:
            invoice = self.invoice_service.create_trial_invoice(self.client, subscription)
            if not invoice:
                raise ValueError("Invoice creation returned None")
            logger.info(f"Trial invoice {invoice.invoice_number} created for client {self.client.schema_name}")
            return invoice
        except Exception as e:
            logger.error(f"Failed to create trial invoice: {e}")
            raise
        
    def generate_invoice_pdf(self, invoice):
        """Generate PDF for the invoice."""
        try:
            pdf_path = self.invoice_service.generate_invoice_pdf(invoice)
            if not pdf_path:
                raise ValueError("PDF generation returned None")
            logger.info(f"Invoice PDF generated at {pdf_path}")
            return pdf_path
        except Exception as e:
            logger.error(f"Failed to generate invoice PDF: {e}")
            raise
        


    def _finalize_onboarding(self):
        """Mark onboarding as complete."""
        try:
            with transaction.atomic():
                self.client.status = 'active'
                self.client.onboarding_completed_at = timezone.now()
                self.client.save(update_fields=['status', 'onboarding_completed_at'])
                logger.info(f"client {self.client.schema_name} activated successfully")
        except Exception as e:
            logger.error(f"Finalization failed: {e}")
            raise