from clients.models.client import Client
import logging
from django_tenants.utils import schema_context
from django.db import transaction
# from accounts.models.utils.create_groups import create_group_and_permissions

logger = logging.getLogger(__name__)


def check_client_exists(client_id):
    try:
        return Client.objects.get(id=client_id)
    except Client.DoesNotExist:
        logger.warning(f"client with ID {client_id} does not exist.")
        return None



def setup_tenant_defaults(client):
    """
    Set up default data and permissions for a new tenant
    """
    logger.info(f"🚀 Starting tenant defaults setup for {client.subdomain}")
    
    try:        
        # Create tenant group and permissions
        # create_group_and_permissions(client)
        
        # Setup tenant-specific data in tenant schema
        with schema_context(client.schema_name):
            with transaction.atomic():
                _create_default_tenant_data(client)
        
        logger.info(f"✅ Tenant defaults setup completed for {client.subdomain}")
        
    except Exception as e:
        logger.error(f"Error setting up defaults for {client.subdomain}: {str(e)}")
        raise

def _create_default_tenant_data(client):
    """
    Create default data in tenant schema
    """
    # Example: Create default categories, settings, etc.
    # This runs in tenant schema context
    logger.debug(f"Creating default tenant data for {client.subdomain}")

    # Start the workspace in the owner's market (currency, timezone, phone
    # format), read from the dial code of the phone they signed up with.
    # The organization profile picks its country up from this row when it is
    # first opened (OrganizationSettingsView._get_or_create_all).
    from settings.utils import ensure_localization_settings
    ensure_localization_settings(client)
    
