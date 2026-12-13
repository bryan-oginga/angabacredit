"""
Guarantor details a lender insists on (GovernanceSettings.required_guarantor_fields).
Checked when staff add or edit an application on the web, not on the client
portal, the partner API or imports.
"""

# "guarantor" = a loan can't be applied for without one; the rest apply to any guarantor added.
CATALOG = {
    "guarantor": "Every loan needs a guarantor",
    "full_name": "First and last name",
    "phone_number": "Phone number",
    "alt_phone": "Second phone number",
    "national_id": "National ID number",
    "id_document": "Copy of the ID",
    "photo": "Photo",
    # A rule, not a detail: see open_loan_block().
    "no_open_loan": "Guarantor has no loan of their own running",
}

NO_OPEN_LOAN = "no_open_loan"

GROUP_MARK = "Group guarantee:"     # business_name of guarantors added by group lending


def required_keys():
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.first()
    return [k for k in CATALOG if gov and k in (gov.required_guarantor_fields or [])]


def settings_payload():
    return {"catalog": [{"key": k, "label": v} for k, v in CATALOG.items()], "fields": required_keys()}


def loan_guarantor(loan):
    """The guarantor the application form edits: the loan's first one that isn't a group member."""
    return (loan.guarantors.filter(is_active=True).exclude(business_name__startswith=GROUP_MARK)
            .order_by("created_at", "id").first())


def group_guarantees(member):
    """The client's lending group will guarantee the loan."""
    from group_lending.models import GroupLendingSettings
    from group_lending.services import active_membership, feature_on
    if not feature_on() or not GroupLendingSettings.get().group_guarantees:
        return False
    membership = active_membership(member)
    return membership is not None and membership.group.memberships.filter(is_active=True).exclude(member=member).exists()


def member_id_document(member):
    """Which of a client's uploads is their ID, as a Member field name."""
    return next((f for f in ("id_document_front", "identification_document") if getattr(member, f, None)), None)


def missing(details, existing=None):
    """
    Labels of required details a guarantor lacks. details: LoanGuarantor field
    values; existing: the LoanGuarantor they update (its uploads still count).
    """
    member, registered = details.get("member"), details.get("member_guarantor")

    def has(key):
        if details.get(key):
            return True
        if key == "full_name":
            return False
        if existing is not None and key in ("id_document", "photo") and getattr(existing, key):
            return True
        if member is not None:
            if key == "id_document":
                return member_id_document(member) is not None
            if key == "photo":
                return bool(member.tenant_user_id and member.tenant_user.profile_picture)
        return key == "id_document" and registered is not None and bool(registered.id_document)

    out = []
    for key in required_keys():
        if key in ("guarantor", NO_OPEN_LOAN):
            continue
        ok = len((details.get("full_name") or "").split()) >= 2 if key == "full_name" else has(key)
        if not ok:
            out.append(CATALOG[key])
    return out


def guarantor_clients(member=None, national_id="", phone=""):
    """
    The clients a guarantor is: the one linked, else those whose ID number or
    phone matches what was typed (a guarantor is often entered by hand).
    """
    from members.models import Member
    from loans.services.repayment_allocation import members_by_msisdn
    if member is not None:
        return [member]
    found = {}
    national_id = (national_id or "").strip()
    if national_id:
        for m in Member.objects.filter(id_number__iexact=national_id)[:5]:
            found[m.pk] = m
    if phone:
        for m in members_by_msisdn(phone, limit=5):
            found.setdefault(m.pk, m)
    return list(found.values())


def open_loan_block(details, applicant=None):
    """
    When the organisation requires it (NO_OPEN_LOAN), the reason this guarantor
    can't be added — they're a client with a loan of their own that isn't
    closed (pending through active). None when they can.
    details: LoanGuarantor or MemberGuarantor values (member / member_guarantor /
    national_id or id_number / phone_number).
    """
    from loans.models.loan_application import LoanApplication
    if NO_OPEN_LOAN not in required_keys():
        return None
    registered = details.get("member_guarantor")
    national_id = details.get("national_id") or details.get("id_number") or getattr(registered, "id_number", "")
    phone = details.get("phone_number") or getattr(registered, "phone_number", "")
    for person in guarantor_clients(details.get("member"), national_id, phone):
        if applicant is not None and person.pk == applicant.pk:
            continue
        loan = (LoanApplication.objects.filter(applicant=person, loan_status__in=LoanApplication.ACTIVE_STATUSES)
                .order_by("-application_date").first())
        if loan is not None:
            return (f"{person.full_name} has a loan of their own ({loan.application_ref}, "
                    f"{loan.get_loan_status_display().lower()}), so they can't be a guarantor until it's closed.")
    return None
