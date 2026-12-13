import logging
from datetime import date

from celery import shared_task
from django_tenants.utils import schema_context
from loans.services.payment_accounts import account_number_for

logger = logging.getLogger("loans.collection_sheets")


def build_reminders(tenant_schema: str, sheet: str, loan_ids: list, on_date: str | None = None) -> dict:
    """
    The reminders a collection sheet's "Send SMS" would send, one per loan —
    shared by the task (which sends them) and the preview (which shows them
    before anyone presses Send). Must run inside the tenant's schema.

    Daily sheet → payment-due reminder for the amount to collect;
    due-date sheet → payment-due reminder for the balance, or an overdue
    notice once the due date has passed; missed / past-maturity → overdue notice.

    Returns {"messages": [{loan_id, name, phone, email, event, context}],
             "unreachable": [names with no phone or email],
             "payment_setup_missing": bool}
    """
    from loans.models.loan_application import LoanApplication
    from loans.services import collection_sheet_service as cs
    from loans.services.repayment_reminder_service import payment_instruction
    from notifications.services.sms_signature import get_contact_phone
    from settings.utils import tenant_localdate

    today = tenant_localdate()
    day = date.fromisoformat(on_date) if on_date else today
    loans_qs = cs.open_loans().filter(id__in=loan_ids)
    if sheet == "daily":
        rows = cs.daily_sheet(loans_qs, day, include_arrears=True)
    elif sheet == "missed":
        rows = cs.missed_sheet(loans_qs, today)
    elif sheet == "due_date":
        rows = cs.due_date_sheet(loans_qs, today)
    else:
        rows = cs.past_maturity_sheet(loans_qs, today)

    # Same payment-instruction resolution as RepaymentReminderService.
    is_till, shortcode = payment_instruction(tenant_schema)
    contact_phone = get_contact_phone()

    members = {
        l.id: l.applicant for l in
        LoanApplication.objects.filter(id__in=[r["loan_id"] for r in rows]).select_related("applicant__tenant_user")
    }

    messages, unreachable = [], []
    for row in rows:
        member = members.get(row["loan_id"])
        tenant_user = getattr(member, "tenant_user", None)
        name = (tenant_user.first_name if tenant_user else "") or "Client"
        if tenant_user is None or not (tenant_user.phone_number or tenant_user.email):
            unreachable.append(row.get("member_name") or name)
            continue
        base = {"member_name": name, "loan_ref": row["application_ref"], "contact_phone": contact_phone,
                "outstanding_balance": f"{float(row['outstanding_balance']):,.0f}"}
        upcoming = sheet == "due_date" and row["maturity_date"] >= today
        if sheet == "daily" or upcoming:
            event = "loan_repayment_reminder"
            context = {
                **base,
                "amount_due": f"{float(row['to_collect'] if sheet == 'daily' else row['outstanding_balance']):,.0f}",
                "due_date": (day if sheet == "daily" else row["maturity_date"]).strftime("%B %d, %Y"),
                "is_till": is_till,
                "till_number": shortcode if is_till else "",
                "paybill_number": shortcode if not is_till else "",
                "account_number": account_number_for(member, loan_ref=row["application_ref"]),
            }
        else:
            event = "loan_overdue"
            due = row.get("oldest_missed_date") or row.get("maturity_date")
            context = {
                **base,
                "due_date": due.strftime("%B %d, %Y") if due else "",
            }
        messages.append({
            "loan_id": row["loan_id"], "name": row.get("member_name") or name,
            "phone": tenant_user.phone_number or "", "email": tenant_user.email or "",
            "event": event, "context": context,
        })
    return {
        "messages": messages,
        "unreachable": unreachable,
        # The daily reminder tells borrowers where to pay; with no paybill set up it would say nothing useful.
        "payment_setup_missing": sheet in ("daily", "due_date") and not shortcode and not _has_payment_provider(),
    }


def _has_payment_provider():
    """A mobile money / bank account set up under Integrations → Payments (quoted instead of M-Pesa)."""
    from integrations.models.payment_provider import PaymentProvider
    return PaymentProvider.primary() is not None


@shared_task(bind=True)
def send_collection_sheet_reminders_task(self, tenant_schema: str, sheet: str, loan_ids: list,
                                         on_date: str | None = None):
    """
    "Send SMS" on a collection sheet: one reminder per selected loan, with the
    amount that sheet shows for it. No automatic retry — a retry would re-text
    every borrower who already got one.
    """
    with schema_context(tenant_schema):
        from notifications.services.dispatcher import NotificationDispatcher

        plan = build_reminders(tenant_schema, sheet, loan_ids, on_date)
        sent, failed = 0, len(plan["unreachable"])
        dispatcher = NotificationDispatcher()
        for msg in plan["messages"]:
            recipient = {"email": msg["email"], "phone_number": msg["phone"], "name": msg["context"]["member_name"]}
            try:
                dispatcher.trigger(event=msg["event"], recipient=recipient, context=msg["context"])
                sent += 1
            except Exception:
                logger.exception("[CollectionSheet] reminder failed for loan %s", msg["loan_id"])
                failed += 1

        logger.info("[CollectionSheet] %s reminders tenant=%s sent=%s failed=%s",
                    sheet, tenant_schema, sent, failed)
        return {"sent": sent, "failed": failed}
