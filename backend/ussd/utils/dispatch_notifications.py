import logging

logger = logging.getLogger("ussd.tasks.mini_statement")


def _dispatch_notifications(
    member,
    tenant_user,
    global_user,
    pdf_path: str,
    pdf_password: str,
    months: int,
    transaction_count: int,
    current_balance,
    schema_name: str,
):
    from notifications.services.dispatcher import NotificationDispatcher

    period_label = {1: "1 month", 3: "3 months", 6: "6 months", 12: "12 months"}

    # ✅ Use tenant_user.email — global_user.email is mangled on deletion
    member_email = tenant_user.email
    member_phone = tenant_user.phone_number
    member_name  = tenant_user.first_name

    class Recipient:
        def __init__(self, email, phone_number, name):
            self.email        = email
            self.phone_number = phone_number
            self.name         = name

        def __str__(self):
            return self.name

    recipient = Recipient(
        email=member_email,
        phone_number=member_phone,
        name=member_name,
    )

    from ussd.utils.org_name import member_facing_name

    context = {
        "first_name":        member_name,
        "organization_name": member_facing_name(schema_name=schema_name),
        "period_label":      period_label.get(months, f"{months} months"),
        "transaction_count": transaction_count,
        "current_balance":   f"{current_balance:,.2f}",
        "passcode":          pdf_password,   # SMS template
        "pdf_password":      pdf_password,   # email template
    }

    # Raw bytes: EmailService base64-encodes attachments itself. Encoding here
    # too sent base64 text named .pdf, which no reader could open.
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    NotificationDispatcher().trigger(
        event="mini_statement",
        recipient=recipient,
        context=context,
        attachments=[("Mini_Statement.pdf", pdf_bytes, "application/pdf")],
    )

    logger.info(
        f"[MiniStatement] Dispatched — member={member.id} "
        f"months={months} schema={schema_name} "
        f"email={member_email} phone={member_phone}"
    )