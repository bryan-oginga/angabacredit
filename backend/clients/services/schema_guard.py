"""
Last line of defense against ever dropping a schema that isn't a tenant's.

ChamaPoint (same codebase lineage) lost its whole platform on 2026-08-31:
a Client ended up with schema_name="public" (schema_name defaults to the
subdomain, and "public" wasn't reserved), and deleting that Client ran
`DROP SCHEMA "public" CASCADE` — users, clients, billing, subscriptions,
every SHARED_APPS table. Reserved subdomains now block this at signup
(clients.utils.is_reserved_subdomain), but every DROP SCHEMA call site also
calls assert_droppable() first, so a bad schema_name reaching delete time
from anywhere else — a manual row edit, a data migration, code added later
that forgets the reservation — still can't do it again.
"""
from django_tenants.utils import get_public_schema_name


class ProtectedSchemaError(Exception):
    """Raised when a delete path would drop a non-tenant schema."""


def assert_droppable(schema_name) -> None:
    name = (schema_name or "").lower()
    if (
        not name
        or name == get_public_schema_name()
        or name == "information_schema"
        or name.startswith("pg_")
    ):
        raise ProtectedSchemaError(
            f"Refusing to drop schema {schema_name!r} — it is not a tenant schema."
        )
