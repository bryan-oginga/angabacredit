"""
python manage.py cleanup_superseded_invoices [--dry-run]

One-off cleanup for the "successful payment still shows as an upcoming
payment" bug: BillingRenewPaystackView's "pay for multiple months" flow
(no invoice_id) used to always create a brand-new Invoice instead of
reusing an existing unpaid one for the same subscription (e.g. one
billing.tasks.generate_upcoming_invoices auto-opened ahead of the due
date). Once the new invoice was paid, the older one was left behind,
still unpaid, and kept showing on the tenant portal's Billing page as a
phantom "Upcoming Payment" even though the tenant was fully paid up.

The runtime fix (invoice-reuse in BillingRenewPaystackView + a cleanup
step in billing.tasks.process_paystack_event) stops this going forward.
This command clears out the stale rows that already accumulated: for
every subscription, any unpaid invoice that is OLDER (by created_at)
than a PAID invoice on that same subscription is, by definition,
superseded — that period was already paid for by the newer invoice.

Deletes are per-row and logged; PaystackTransaction rows pointing at a
deleted invoice cascade-delete with it (they're abandoned/failed checkout
attempts against that same stale placeholder, not real payment records —
the real payment lives on the invoice that's being kept).

Run with --dry-run first and review the output before running for real.
"""
from django.core.management.base import BaseCommand
from django.db.models import Max

from invoicing.models import Invoice


class Command(BaseCommand):
    help = "Delete unpaid invoices superseded by a later paid invoice on the same subscription"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report what would be deleted without deleting")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        # Latest paid-invoice created_at per subscription.
        latest_paid = (
            Invoice.objects.filter(is_paid=True, subscription__isnull=False)
            .values("subscription")
            .annotate(latest=Max("created_at"))
        )
        latest_paid_by_sub = {row["subscription"]: row["latest"] for row in latest_paid}

        to_delete = []
        for invoice in Invoice.objects.filter(is_paid=False, subscription__isnull=False).select_related("client", "subscription"):
            latest = latest_paid_by_sub.get(invoice.subscription_id)
            if latest is not None and invoice.created_at < latest:
                to_delete.append(invoice)

        if not to_delete:
            self.stdout.write(self.style.SUCCESS("No superseded invoices found."))
            return

        for invoice in to_delete:
            label = (
                f"{invoice.invoice_number} | client={invoice.client.organization_name} "
                f"({invoice.client.schema_name}) | amount={invoice.amount_due} | "
                f"created={invoice.created_at:%Y-%m-%d}"
            )
            if dry_run:
                self.stdout.write(f"  Would delete: {label}")
            else:
                self.stdout.write(f"  Deleting: {label}")
                invoice.delete()

        self.stdout.write(self.style.SUCCESS(
            f"\n{len(to_delete)} superseded invoice(s) {'would be ' if dry_run else ''}deleted."
        ))
