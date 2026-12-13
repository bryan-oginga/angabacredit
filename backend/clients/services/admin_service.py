from django.contrib.auth import get_user_model
from django.utils.crypto import get_random_string

class clientAdminService:
    """Service for managing tenant administrators"""

    def create_client_admin(self, client):
        """
        Creates a tenant-scoped admin user in the PUBLIC schema,
        linked to the given `client` tenant.
        """

        User = get_user_model()
        # Easy password, e.g. "7k9gnf" — same format for every user.
        from lendpoint.common.easy_password import easy_password
        raw_password = easy_password()
        staff_id = f"ADM-{get_random_string(6).upper()}"

        # ✅ Create the tenant admin
        admin_user = User.objects.create_client_admin(
            email=client.organization_email,
            password=raw_password,
            first_name=client.first_name,
            last_name=client.last_name,
            phone_number=client.phone_number,
            staff_id=staff_id,
        )

        # ✅ Link user to tenant
        admin_user.client = client        # associate with the correct client tenant
        admin_user.is_global_user = False     # explicitly tenant-scoped
        admin_user.save(update_fields=["client", "is_global_user"])

        # ✅ Attach temporary plain password & staff_id (not saved in DB)
        admin_user._raw_password = raw_password
        admin_user._staff_id = staff_id

        return admin_user  # Return with temp credentials for onboarding emails
