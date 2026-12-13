"""
Keeps Lead rows in step with Client rows.

Called from the Client post_save / pre_delete signals *and* explicitly from
ManageTenant.raw_delete_client — that path deletes Client with a raw SQL
DELETE, which fires no signals and skips the ORM's SET_NULL on Lead.client
(the real Postgres FK is NO ACTION), so it must detach leads itself.
"""
import logging

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def _snapshot(client):
    return {
        "organization_name": client.organization_name or "",
        "contact_name": " ".join(p for p in [client.first_name, client.last_name] if p),
        "email": client.organization_email or "",
        "phone": client.phone_number or "",
        "schema_name": client.schema_name or "",
        "subdomain": client.subdomain or "",
        "plan_slug": client.plan_slug or "",
    }


def sync_lead_for_client(client, created=False):
    from leads.models import Lead, LeadEvent

    data = _snapshot(client)
    lead = Lead.objects.filter(client=client).first()
    if lead:
        # Refresh the snapshot only — never touch status/notes here.
        Lead.objects.filter(pk=lead.pk).update(**data, updated_at=timezone.now())
        return lead

    if not created:
        return None

    # A manually-added lead with the same email that later signs up: link it
    # instead of creating a duplicate.
    lead = None
    if data["email"]:
        lead = Lead.objects.filter(client__isnull=True, tenant_deleted_at__isnull=True,
                                   email__iexact=data["email"]).first()
    if lead:
        for k, v in data.items():
            setattr(lead, k, v)
        lead.client = client
        if lead.status in (Lead.Status.NEW, Lead.Status.CONTACTED, Lead.Status.QUALIFIED, Lead.Status.NOT_READY):
            lead.status = Lead.Status.TRIAL
        lead.save()
        LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.SYSTEM,
                                 body=f"Signed up — workspace {data['subdomain']} created")
        return lead

    lead = Lead.objects.create(
        client=client, source=Lead.Source.SIGNUP, status=Lead.Status.TRIAL,
        registered_at=client.created_at or timezone.now(), **data,
    )
    LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.SYSTEM,
                             body=f"Signed up — workspace {data['subdomain']} created")
    return lead


def mark_tenant_deleted(client):
    """Detach the lead from a Client that is about to be deleted, keeping its data."""
    from leads.models import Lead, LeadEvent

    try:
        # Own savepoint: callers run inside transaction.atomic(), and a failed
        # query here would otherwise poison their whole transaction.
        with transaction.atomic():
            lead = Lead.objects.filter(client_id=client.pk).first()
            if lead is None:
                lead = sync_lead_for_client(client, created=True)
            if lead is None:
                return
            data = _snapshot(client)
            Lead.objects.filter(pk=lead.pk).update(
                **data, client=None, tenant_deleted_at=timezone.now(), updated_at=timezone.now(),
            )
            LeadEvent.objects.create(lead_id=lead.pk, kind=LeadEvent.Kind.SYSTEM,
                                     body=f"Workspace {data['subdomain'] or data['schema_name']} was deleted")
    except Exception:
        # Never block a tenant delete over lead bookkeeping.
        logger.exception("[leads] could not mark lead for deleted client %s", client.pk)
