from django.db import connection, transaction
from django.db.utils import DEFAULT_DB_ALIAS

class ManageTenant:
    @staticmethod
    def delete_tenant(client):
        """
        Safely deletes all tenant data, drops schema, and removes the client record.
        """

        schema_name = client.schema_name

        # 1️⃣ Drop the tenant schema outright — do NOT try to ORM-delete
        # Member (or anything else) inside it first. Several tenant models
        # intentionally use on_delete=PROTECT against Member (LoanApplication,
        # LoanRepayment, LoanGuarantor, GeneralLedger — "deleting a Member
        # must never silently wipe their financial history"), so a plain
        # Member.objects.all().delete() raises ProtectedError for any tenant
        # with real loan data. DROP SCHEMA ... CASCADE removes every table
        # (and every row in it) at the DDL level — it doesn't go through the
        # ORM at all, so Django's on_delete semantics never come into play.
        if schema_name:
            from clients.services.schema_guard import assert_droppable
            assert_droppable(schema_name)
            with connection.cursor() as cursor:
                cursor.execute(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE;')

        # 2️⃣ Delete the client record in the public schema
        with transaction.atomic():
            ManageTenant.raw_delete_client(client)

    @staticmethod
    def raw_delete_client(client):
        """
        Delete a Client and every public-schema row that references it, then
        remove the Client row itself with a raw SQL DELETE.

        Two separate problems make a plain `client.delete()` unsafe here:

        1. Tenant apps (integrations.TenantMpesaConfig, finance.*, etc.) hold
           an FK to Client, but their tables live only inside per-tenant
           schemas — never in public. Django's ORM delete() walks every
           reverse FK to collect cascades and raises ProgrammingError trying
           to query those tables — worse once the tenant schema is dropped.
        2. Django's on_delete=CASCADE is enforced by the ORM collector, not a
           real `ON DELETE CASCADE` constraint in Postgres. So even ignoring
           (1), a raw DELETE on Client alone violates the FK constraints from
           genuine public-schema dependents (ClientProfile, billing,
           invoicing, subscriptions, onboarding, indexing, referrals,
           communications, django_tenants Domain) with IntegrityError.

        Fix: explicitly delete every public-schema dependent via its own
        (perfectly safe — no tenant-app reverse relations) queryset delete,
        then raw-delete the Client row, which skips Django's broken
        collection step on Client's tenant-app reverse relations.
        """
        from django.db.models import Q

        from accounts.services.global_user_cleanup import delete_global_users_for_schema
        from billing.models.billing_stk_transaction import BillingSTKTransaction
        from billing.models.payment_history import PaymentHistory
        from billing.models.paystack_transaction import PaystackTransaction
        from billing.models.subscription_payment import SubscriptionPayment
        from clients.models import Client, ClientProfile, Domain
        from communications.models.platform_notification_log import PlatformNotificationLog
        from indexing.models import PublicMemberIndex
        from invoicing.models import Invoice
        from onboarding.models import OnboardingLog
        from refferal.models import ReferralEarning
        from subscriptions.models.client_subscription import ClientSubscription

        # Raw delete below fires no signals — keep the lead (and its notes)
        # by detaching it from the Client first.
        from leads.services.sync import mark_tenant_deleted
        mark_tenant_deleted(client)

        delete_global_users_for_schema(client.schema_name)
        # SET_NULL in the model — preserve the log rows, just detach them.
        PlatformNotificationLog.objects.filter(client=client).update(client=None)
        ReferralEarning.objects.filter(Q(referrer=client) | Q(referred_client=client)).delete()
        PaystackTransaction.objects.filter(client=client).delete()
        PaymentHistory.objects.filter(client=client).delete()
        SubscriptionPayment.objects.filter(client=client).delete()
        BillingSTKTransaction.objects.filter(client=client).delete()
        Invoice.objects.filter(client=client).delete()
        ClientSubscription.objects.filter(client=client).delete()
        ClientProfile.objects.filter(client=client).delete()
        OnboardingLog.objects.filter(tenant=client).delete()
        PublicMemberIndex.objects.filter(client=client).delete()
        Domain.objects.filter(tenant=client).delete()

        # Anything else in the public schema that points at the Client — added by
        # later features (platform SMS usage, M-Pesa billing payments, API keys…)
        # — handled the way its model says, so a new FK can't block a delete
        # again. Tenant-only tables (not in public) are skipped: their schema is
        # already gone.
        from django.db import connection, models as dj_models
        public_tables = set(connection.introspection.table_names())
        for rel in Client._meta.related_objects:
            model = rel.related_model
            if model._meta.db_table not in public_tables or not rel.field.concrete:
                continue
            qs = model._base_manager.filter(**{rel.field.name: client})
            if rel.on_delete is dj_models.SET_NULL:
                qs.update(**{rel.field.name: None})
            elif rel.on_delete in (dj_models.CASCADE, dj_models.PROTECT, dj_models.RESTRICT):
                qs.delete()

        Client.objects.filter(pk=client.pk)._raw_delete(
            client._state.db or DEFAULT_DB_ALIAS
        )
