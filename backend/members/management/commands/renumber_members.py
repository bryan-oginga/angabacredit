"""
Renumber a workspace's members in the order they joined — PR0001, PR0002 … —
and set the counter so new members carry on from the last one.

    python manage.py renumber_members --schema primetrust            # preview
    python manage.py renumber_members --schema primetrust --apply

Members quote their number when paying (reconciliation matches the paybill
account reference against it), so tell them their new number. The preview
prints old → new for that.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django_tenants.utils import schema_context

from members.models import Member
from members.models.member import MEMBERSHIP_NUMBER_SEQ, format_membership_number


class Command(BaseCommand):
    help = "Renumber a workspace's members sequentially (PR0001, PR0002 …) in joining order."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--apply", action="store_true", help="Save the new numbers (default is a preview).")

    def handle(self, *args, schema, apply, **options):
        from clients.models import Client
        if not Client.objects.filter(schema_name=schema).exists():
            raise CommandError(f"No workspace with schema '{schema}'.")

        with schema_context(schema):
            members = list(Member.objects.order_by("created_at", "id").only("id", "membership_number", "created_at"))
            plan = [(m, format_membership_number(i)) for i, m in enumerate(members, start=1)]

            self.stdout.write("id,old_number,new_number")
            for m, new in plan:
                self.stdout.write(f"{m.id},{m.membership_number},{new}")

            if not apply:
                self.stdout.write(self.style.WARNING(f"Preview only — {len(plan)} members. Re-run with --apply to save."))
                return

            with transaction.atomic():
                # Two passes so a new number never clashes with an old one
                # still on another member (unique constraint).
                for m, _ in plan:
                    Member.objects.filter(pk=m.pk).update(membership_number=f"TMP{m.pk}")
                for m, new in plan:
                    Member.objects.filter(pk=m.pk).update(membership_number=new)
                with connection.cursor() as cur:
                    cur.execute("SELECT setval(%s, %s, %s)", [MEMBERSHIP_NUMBER_SEQ, max(len(plan), 1), bool(plan)])

        self.stdout.write(self.style.SUCCESS(f"Renumbered {len(plan)} members in '{schema}'."))
