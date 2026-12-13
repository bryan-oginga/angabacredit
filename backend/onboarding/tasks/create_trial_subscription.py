from celery import shared_task, chain
import logging
import traceback

logger = logging.getLogger(__name__)

@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 3, 'countdown': 60})
def create_trial_subscription(self, client_id):
    """Create or get trial subscription for client"""
    from subscriptions.services import SubscriptionService
    from invoicing.tasks.create_invoice import create_invoice
    from onboarding.utils.client_onboarding import check_client_exists
    
    try:
        client_id = int(client_id)  # Ensure client_id is an integer
        logger.info(f"Creating trial subscription for client ID {client_id}")
        client = check_client_exists(client_id)
        
        if not client:
            logger.warning(f"client with ID {client_id} not found.")
            return f"client with ID {client_id} not found."

        logger.info(f"client found: {client.subdomain} for ID {client_id}")
        logger.info(f"Starting trial subscription creation for client ID {client_id} - {client.subdomain}")
        
        subscription_service = SubscriptionService()
        subscription = subscription_service.ensure_trial(client)
        
        if not subscription:
            raise ValueError("Subscription creation returned None")
        
        logger.info(f"Trial subscription created/retrieved successfully for client {client.subdomain}")
        
        # Schedule invoice creation after a short delay
        # This allows the subscription to be fully registered before invoice creation
        create_invoice.apply_async(args=[client_id], countdown=10)
        return f"Trial subscription created for client {client.subdomain}"
    
    except Exception as e:
        logger.error(f"Error creating trial subscription for client ID {client_id}: {str(e)}")
        logger.error(traceback.format_exc())
        # If this is the last retry, don't raise to prevent infinite retries
        if self.request.retries >= self.max_retries:
            logger.error(f"Max retries reached for client {client_id}. Giving up.")
            return f"Failed to create subscription for client {client_id} after {self.max_retries} retries"
        raise