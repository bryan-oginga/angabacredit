# clients/tests_tenant_delete.py
"""
Deleting a tenant that has real users. Both the admin-panel delete
(DeleteClientView) and the archive → scheduled drop (drop_tenant_schema)
used to remove the GlobalUsers before dropping the schema, which Postgres
refuses (the schema's tenant_users rows FK to public.users), and the view
then crashed in client.delete() walking into tenant-only tables.
"""
from unittest.mock import patch

from django.db import connection

from insights.tests import _MigratedTenantTestCase


def _schema_exists(name):
    with connection.cursor() as cur:
        cur.execute("select 1 from information_schema.schemata where schema_name = %s", [name])
        return cur.fetchone() is not None


class _TenantWithUsers(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser

        connection.set_tenant(self.tenant)
        self.tenant_admin = TenantUser.objects.create_business_admin(
            first_name="Del", last_name="Admin", phone_number="+254700000097",
            email="del.admin@example.com", password="TestPass123!",
        )
        # The test's wrapping transaction leaves the new rows' deferred FK
        # checks pending, and Postgres won't DROP a table with pending
        # trigger events. In production the user was committed long before.
        with connection.cursor() as cur:
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        connection.set_schema_to_public()
        self.schema = self.tenant.schema_name


class DeleteClientViewTests(_TenantWithUsers):

    def test_deletes_tenant_with_users_and_leaves_platform_admin(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIRequestFactory, force_authenticate
        from clients.api.views.lifecycle_views import DeleteClientView
        from clients.models import Client, Domain

        User = get_user_model()
        superuser = User.objects.create_superuser(email="root@example.com", password="TestPass123!")
        self.assertTrue(User.objects.filter(email="del.admin@example.com").exists())

        request = APIRequestFactory().delete(f"/api/v1/clients/{self.tenant.pk}/delete/")
        force_authenticate(request, user=superuser)
        res = DeleteClientView.as_view()(request, id=self.tenant.pk)
        connection.set_schema_to_public()

        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(Client.objects.filter(pk=self.tenant.pk).exists())
        self.assertFalse(Domain.objects.filter(tenant_id=self.tenant.pk).exists())
        self.assertFalse(_schema_exists(self.schema))
        self.assertFalse(User.objects.filter(email="del.admin@example.com").exists())
        self.assertTrue(User.objects.filter(pk=superuser.pk).exists())


class DropTenantSchemaTaskTests(_TenantWithUsers):

    def test_archived_tenant_with_users_is_dropped(self):
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from clients.models import Client
        from clients.tasks.drop_tenant_schema import drop_tenant_schema

        Client.objects.filter(pk=self.tenant.pk).update(
            status=Client.Status.ARCHIVED, is_active=False,
            schema_deletion_scheduled_at=timezone.now() - timezone.timedelta(minutes=1),
        )
        with patch("notifications.services.push_service.notify_admin"):
            drop_tenant_schema.apply(kwargs={"client_id": self.tenant.pk}, throw=True)
        connection.set_schema_to_public()

        client = Client.objects.get(pk=self.tenant.pk)
        self.assertIsNotNone(client.schema_deleted_at)
        self.assertFalse(_schema_exists(self.schema))
        self.assertFalse(get_user_model().objects.filter(email="del.admin@example.com").exists())
        # Teardown deletes the client by its original schema name.
        Client.objects.filter(pk=self.tenant.pk).update(schema_name=self.schema)


class NoSchemaIsNotAWildcardTests(_MigratedTenantTestCase):

    def test_no_schema_deletes_no_users(self):
        from django.contrib.auth import get_user_model
        from accounts.services.global_user_cleanup import delete_global_users_for_schema

        connection.set_schema_to_public()
        User = get_user_model()
        root = User.objects.create_superuser(email="root2@example.com", password="TestPass123!")
        self.assertIsNone(root.tenant_schema)

        self.assertEqual(delete_global_users_for_schema(None), 0)
        self.assertEqual(delete_global_users_for_schema(""), 0)
        self.assertTrue(User.objects.filter(pk=root.pk).exists())


class ProtectedSchemaTests(_MigratedTenantTestCase):

    def test_public_schema_is_never_dropped_or_its_users_deleted(self):
        from django.contrib.auth import get_user_model
        from accounts.services.global_user_cleanup import delete_global_users_for_schema
        from clients.services.schema_guard import assert_droppable, ProtectedSchemaError

        for name in ("public", "pg_catalog", "information_schema", "", None):
            with self.subTest(name=name), self.assertRaises(ProtectedSchemaError):
                assert_droppable(name)
        assert_droppable(self.tenant.schema_name)  # a real tenant is fine

        connection.set_schema_to_public()
        User = get_user_model()
        u = User.objects.create_superuser(email="root3@example.com", password="TestPass123!")
        User.objects.filter(pk=u.pk).update(tenant_schema="public")
        self.assertEqual(delete_global_users_for_schema("public"), 0)
        self.assertTrue(User.objects.filter(pk=u.pk).exists())
        self.assertTrue(_schema_exists("public"))

    def test_reserved_subdomains_blocked_and_never_generated(self):
        from clients.utils import is_reserved_subdomain, make_unique_subdomain

        for s in ("public", "PUBLIC", "pg-catalog", "pg-toast", "information-schema", "www", "api"):
            with self.subTest(s=s):
                self.assertTrue(is_reserved_subdomain(s))
        self.assertFalse(is_reserved_subdomain("sycamore"))
        # "Public Investments Ltd" must not become schema "public".
        self.assertEqual(make_unique_subdomain("Public Investments Ltd", lambda s: False), "public-1")
