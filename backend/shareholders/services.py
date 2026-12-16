"""
Share register, dividend declarations and payouts (see shareholders.models).
"""
import logging
from datetime import date
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from shareholders.models import (
    METHOD_ACCOUNT, DividendAllocation, DividendDeclaration, DividendPayment, DividendPayout, Shareholder,
    ShareTransaction, next_after, total_shares,
)

logger = logging.getLogger(__name__)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


class ShareError(Exception):
    pass


def q(v) -> Decimal:
    return Decimal(v or 0).quantize(CENT)


# ─── Accounts ────────────────────────────────────────────────────────────────

DIVIDENDS_PAYABLE, SHARE_CAPITAL, DIVIDENDS = "2400", "3030", "3040"
SHARE_ACCOUNTS = [
    (DIVIDENDS_PAYABLE, "Dividends Payable", "liability", "Dividends declared and not yet paid to shareholders"),
    (SHARE_CAPITAL, "Share Capital", "equity", "Money paid to the company for its shares"),
    (DIVIDENDS, "Dividends Declared", "equity", "Profit shared out to shareholders (reduces equity)"),
]


def ensure_share_accounts():
    from finance.models.accounting import Account
    for code, name, type_, description in SHARE_ACCOUNTS:
        acct, _ = Account.objects.get_or_create(code=code, defaults={
            "name": name, "type": type_, "is_system": True, "description": description,
        })
        if acct.type != type_:
            raise ShareError(f"Account {code} is already used for '{acct.name}'. Shareholders need {code} for "
                             f"{name}; change that account's code in Accounting first.")


def _cash_account(method):
    from finance.services import accounting_service as acc
    code = METHOD_ACCOUNT.get(method or "bank", "1030")
    acc.ensure_account(code)
    return code


def _post(source_type, source_id, date_, memo, lines, reference=""):
    """Post when accounting is on. A failure is recorded for `accounting_retry` and never blocks the action."""
    from finance.services import accounting_service as acc
    if not acc.is_enabled():
        return None

    def go():
        ensure_share_accounts()
        return acc.post(date=date_, memo=memo, lines=lines, source_type=source_type, source_id=source_id,
                        reference=reference)
    return acc._guarded(source_type, source_id, go)


def _unpost(source_type, source_id, memo):
    from finance.services import accounting_service as acc
    if acc.is_enabled():
        acc.reverse_source(source_type, source_id, memo=memo)


def post_transaction(t: ShareTransaction):
    if t.amount <= 0 or t.kind not in ("issue", "buyback"):
        return None
    cash = _cash_account(t.method)
    if t.kind == "issue":
        lines = [{"account": cash, "debit": t.amount}, {"account": SHARE_CAPITAL, "credit": t.amount}]
        memo = f"{abs(t.shares):,} shares issued to {t.shareholder.name}"
    else:
        lines = [{"account": SHARE_CAPITAL, "debit": t.amount}, {"account": cash, "credit": t.amount}]
        memo = f"{abs(t.shares):,} shares bought back from {t.shareholder.name}"
    return _post("share_" + t.kind, t.pk, t.date, memo, lines, t.reference)


def post_declaration(d: DividendDeclaration):
    lines = [{"account": DIVIDENDS, "debit": d.total_amount}, {"account": DIVIDENDS_PAYABLE, "credit": d.total_amount}]
    day = timezone.localdate(d.approved_at) if d.approved_at else d.record_date
    return _post("dividend_declared", d.pk, day, f"Dividend declared: {d.title}", lines)


def post_payout(p: DividendPayout):
    lines = [{"account": DIVIDENDS_PAYABLE, "debit": p.total_amount},
             {"account": _cash_account(p.method), "credit": p.total_amount}]
    return _post("dividend_paid", p.pk, p.pay_date, f"Dividends paid to {p.payments.count()} shareholder(s)",
                 lines, p.reference)


# ─── Register ────────────────────────────────────────────────────────────────

@transaction.atomic
def issue(holder: Shareholder, *, shares: int, price: Decimal, day: date, method="bank", certificate_no="",
          reference="", note="", by=None) -> ShareTransaction:
    if shares <= 0:
        raise ShareError("Issue at least one share.")
    if price < 0:
        raise ShareError("The price can't be negative.")
    from shareholders.models import ShareSettings
    s = ShareSettings.get()
    if s.min_purchase and shares < s.min_purchase:
        raise ShareError(f"The minimum purchase is {s.min_purchase:,} shares.")
    cap = s.authorised_shares
    if cap and total_shares() + shares > cap:
        raise ShareError(f"That takes the company past its {cap:,} authorised shares "
                         f"({total_shares():,} already issued).")
    t = ShareTransaction.objects.create(
        shareholder=holder, date=day, kind="issue", shares=shares, price_per_share=price, amount=q(price * shares),
        method=method, certificate_no=certificate_no, reference=reference, note=note, created_by=by,
    )
    post_transaction(t)
    return t


@transaction.atomic
def buyback(holder: Shareholder, *, shares: int, price: Decimal, day: date, method="bank", reference="", note="",
            by=None) -> ShareTransaction:
    if shares <= 0:
        raise ShareError("Buy back at least one share.")
    Shareholder.objects.select_for_update().get(pk=holder.pk)
    held = holder.shares_on(None)
    if shares > held:
        raise ShareError(f"{holder.name} holds {held:,} shares.")
    t = ShareTransaction.objects.create(
        shareholder=holder, date=day, kind="buyback", shares=-shares, price_per_share=price,
        amount=q(price * shares), method=method, reference=reference, note=note, created_by=by,
    )
    post_transaction(t)
    return t


@transaction.atomic
def transfer(seller: Shareholder, buyer: Shareholder, *, shares: int, day: date, price=ZERO, certificate_no="",
             reference="", note="", by=None):
    if seller.pk == buyer.pk:
        raise ShareError("Pick two different shareholders.")
    if shares <= 0:
        raise ShareError("Transfer at least one share.")
    Shareholder.objects.select_for_update().filter(pk__in=[seller.pk, buyer.pk]).count()
    held = seller.shares_on(None)
    if shares > held:
        raise ShareError(f"{seller.name} holds {held:,} shares.")
    if buyer.status != "active":
        raise ShareError(f"{buyer.name} is no longer a shareholder. Mark them active first.")
    amount = q(Decimal(price or 0) * shares)
    out = ShareTransaction.objects.create(
        shareholder=seller, date=day, kind="transfer_out", shares=-shares, price_per_share=price or 0, amount=amount,
        counterparty=buyer, reference=reference, note=note, created_by=by,
    )
    inn = ShareTransaction.objects.create(
        shareholder=buyer, date=day, kind="transfer_in", shares=shares, price_per_share=price or 0, amount=amount,
        counterparty=seller, certificate_no=certificate_no, reference=reference, note=note, created_by=by,
        transfer_pair=out,
    )
    out.transfer_pair = inn
    out.save(update_fields=["transfer_pair"])
    return out, inn


@transaction.atomic
def undo(t: ShareTransaction, by=None):
    """Remove a mistaken entry (both halves of a transfer), reversing its journal."""
    rows = [t] + ([t.transfer_pair] if t.transfer_pair_id else [])
    ids = [r.pk for r in rows]
    for r in rows:
        if r.shares > 0:
            # Without these shares the holder mustn't go below zero at any point after.
            running = 0
            for n in (ShareTransaction.objects.filter(shareholder=r.shareholder).exclude(pk__in=ids)
                      .order_by("date", "id").values_list("shares", flat=True)):
                running += n
                if running < 0:
                    raise ShareError(f"{r.shareholder.name} has since sold or transferred these shares. "
                                     "Undo the later entries first.")
        if DividendAllocation.objects.filter(
                shareholder=r.shareholder, declaration__status="approved",
                declaration__record_date__gte=r.date).exists():
            raise ShareError("An approved dividend was worked out from holdings that include this entry.")
    for r in rows:
        if r.kind in ("issue", "buyback"):
            _unpost("share_" + r.kind, r.pk, f"Removed: {r.get_kind_display().lower()} for {r.shareholder.name}")
    ShareTransaction.objects.filter(pk__in=ids).update(transfer_pair=None)
    ShareTransaction.objects.filter(pk__in=ids).delete()


def register(day: date | None = None) -> list:
    """Every shareholder with their holding and share of the company on `day` (today if None)."""
    day = day or timezone.localdate()
    held = dict(ShareTransaction.objects.filter(date__lte=day).values("shareholder")
                .annotate(s=Sum("shares")).values_list("shareholder", "s"))
    total = sum(held.values()) or 0
    out = []
    for h in Shareholder.objects.all():
        shares = int(held.get(h.pk) or 0)
        out.append({"shareholder": h, "shares": shares,
                    "percent": (Decimal(shares) * 100 / total).quantize(Decimal("0.0001")) if total else Decimal("0")})
    return out


# ─── Declarations ────────────────────────────────────────────────────────────

def split(total: Decimal, holdings: dict) -> dict:
    """Share `total` by holdings, to the cent, so the parts add up exactly (largest remainder)."""
    total = q(total)
    shares = sum(holdings.values())
    if shares <= 0:
        return {}
    cents = int(total / CENT)
    exact = {k: Decimal(cents) * v / shares for k, v in holdings.items()}
    base = {k: int(x.to_integral_value(rounding=ROUND_DOWN)) for k, x in exact.items()}
    left = cents - sum(base.values())
    for k in sorted(exact, key=lambda k: (exact[k] - base[k], holdings[k]), reverse=True)[:left]:
        base[k] += 1
    return {k: Decimal(v) * CENT for k, v in base.items()}


@transaction.atomic
def calculate(d: DividendDeclaration) -> DividendDeclaration:
    if d.status != DividendDeclaration.Status.DRAFT:
        raise ShareError("Only a draft can be recalculated.")
    held = dict(ShareTransaction.objects.filter(date__lte=d.record_date).values("shareholder")
                .annotate(s=Sum("shares")).filter(s__gt=0).values_list("shareholder", "s"))
    total = sum(held.values())
    parts = split(d.total_amount, held)
    d.allocations.all().delete()
    DividendAllocation.objects.bulk_create([
        DividendAllocation(declaration=d, shareholder_id=sid, shares=held[sid],
                           percent=(Decimal(held[sid]) * 100 / total).quantize(Decimal("0.0001")), amount=amt)
        for sid, amt in parts.items()
    ])
    d.total_shares = total
    d.per_share = (q(d.total_amount) / total).quantize(Decimal("0.000001")) if total else Decimal("0")
    d.save(update_fields=["total_shares", "per_share"])
    return d


@transaction.atomic
def approve(d: DividendDeclaration, by=None) -> DividendDeclaration:
    d = DividendDeclaration.objects.select_for_update().get(pk=d.pk)
    if d.status != DividendDeclaration.Status.DRAFT:
        raise ShareError("Only a draft can be approved.")
    calculate(d)
    if not d.allocations.exists():
        raise ShareError(f"Nobody held shares on {d.record_date:%d %b %Y}.")
    if d.total_amount <= 0:
        raise ShareError("Set the amount to share out.")
    d.status, d.approved_at, d.approved_by = DividendDeclaration.Status.APPROVED, timezone.now(), by
    d.save(update_fields=["status", "approved_at", "approved_by"])
    post_declaration(d)
    return d


@transaction.atomic
def cancel_declaration(d: DividendDeclaration, by=None) -> DividendDeclaration:
    d = DividendDeclaration.objects.select_for_update().get(pk=d.pk)
    if d.status == DividendDeclaration.Status.CANCELLED:
        raise ShareError("Already cancelled.")
    if d.status == DividendDeclaration.Status.APPROVED:
        # Fine only while none of it has been paid: what's owed must still cover it for every owner.
        for a in d.allocations.select_related("shareholder"):
            if a.shareholder.owed() < a.amount:
                raise ShareError(f"Part of this dividend has already been paid to {a.shareholder.name}. "
                                 "It can't be cancelled.")
        in_draft = DividendPayment.objects.filter(payout__status="draft",
                                                  shareholder__in=d.allocations.values("shareholder"))
        if in_draft.exists():
            raise ShareError("A payout being prepared includes these shareholders. Cancel or pay it first.")
        _unpost("dividend_declared", d.pk, f"Cancelled dividend: {d.title}")
    d.status, d.cancelled_at = DividendDeclaration.Status.CANCELLED, timezone.now()
    d.save(update_fields=["status", "cancelled_at"])
    return d


def profit_for(start: date, end: date):
    """Net profit in the books for the period, or None when accounting is off."""
    from finance.services import accounting_service as acc
    if not acc.is_enabled():
        return None
    from finance.models.accounting import JournalLine
    from finance.services import financial_statements as fs
    return fs.income_statement(JournalLine.objects.filter(entry__isnull=False), start, end)["net_profit"]


# ─── Payouts ─────────────────────────────────────────────────────────────────

def _pay_to(h: Shareholder) -> str:
    if h.payment_method == "bank":
        return " · ".join(x for x in (h.bank_name, h.bank_account_name, h.bank_account_no) if x)
    if h.payment_method in ("mobile_money", "airtel"):
        return h.mobile_money_phone or h.phone
    return "Cash"


def due(day: date, include_not_due=False) -> list:
    """Owners with money owed whose payout date is on or before `day` (or everyone owed), not already on a draft."""
    busy = set(DividendPayment.objects.filter(payout__status="draft").values_list("shareholder_id", flat=True))
    rows = []
    for h in Shareholder.objects.exclude(pk__in=busy):
        owed = h.owed()
        if owed > 0 and (include_not_due or h.next_payout_date <= day):
            rows.append((h, owed))
    return rows


@transaction.atomic
def prepare_payout(day: date, *, include_not_due=False, by=None, notes="") -> DividendPayout:
    rows = due(day, include_not_due)
    if not rows:
        raise ShareError("Nobody is owed a dividend that's due by then.")
    p = DividendPayout.objects.create(pay_date=day, created_by=by, notes=notes)
    DividendPayment.objects.bulk_create([
        DividendPayment(payout=p, shareholder=h, amount=owed, frequency=h.payout_frequency,
                        due_date=h.next_payout_date, payment_method=h.payment_method, pay_to=_pay_to(h))
        for h, owed in rows
    ])
    p.total_amount = sum((owed for _, owed in rows), ZERO)
    p.save(update_fields=["total_amount"])
    return p


@transaction.atomic
def remove_payment(payment: DividendPayment):
    p = DividendPayout.objects.select_for_update().get(pk=payment.payout_id)
    if p.status != DividendPayout.Status.DRAFT:
        raise ShareError("Only a payout being prepared can be changed.")
    payment.delete()
    p.total_amount = p.payments.aggregate(s=Sum("amount"))["s"] or ZERO
    p.save(update_fields=["total_amount"])
    return p


@transaction.atomic
def mark_paid(p: DividendPayout, *, method: str, pay_date: date, reference="", by=None) -> DividendPayout:
    p = DividendPayout.objects.select_for_update().get(pk=p.pk)
    if p.status != DividendPayout.Status.DRAFT:
        raise ShareError("Only a payout being prepared can be marked paid.")
    payments = list(p.payments.select_related("shareholder"))
    if not payments:
        raise ShareError("There's nobody on this payout.")
    for pay in payments:
        if pay.amount > pay.shareholder.owed():
            raise ShareError(f"{pay.shareholder.name} is now owed less than this payout says. Cancel it and "
                             "prepare it again.")
    p.status, p.method, p.pay_date, p.reference = DividendPayout.Status.PAID, method, pay_date, reference
    p.paid_at, p.paid_by = timezone.now(), by
    p.total_amount = sum((x.amount for x in payments), ZERO)
    p.save(update_fields=["status", "method", "pay_date", "reference", "paid_at", "paid_by", "total_amount"])
    for pay in payments:
        h = pay.shareholder
        nxt = h.next_payout_date
        while nxt <= pay_date:
            nxt = next_after(nxt, h.payout_frequency)
        Shareholder.objects.filter(pk=h.pk).update(next_payout_date=nxt)
    post_payout(p)
    return p


@transaction.atomic
def cancel_payout(p: DividendPayout) -> DividendPayout:
    p = DividendPayout.objects.select_for_update().get(pk=p.pk)
    if p.status != DividendPayout.Status.DRAFT:
        raise ShareError("A paid payout can't be cancelled.")
    p.status, p.cancelled_at = DividendPayout.Status.CANCELLED, timezone.now()
    p.save(update_fields=["status", "cancelled_at"])
    return p


# ─── Statement ───────────────────────────────────────────────────────────────

def statement(h: Shareholder) -> dict:
    today = timezone.localdate()
    shares, total = h.shares_on(today), total_shares(today)
    allocations = (DividendAllocation.objects.filter(shareholder=h, declaration__status="approved")
                   .select_related("declaration").order_by("-declaration__record_date"))
    payments = (DividendPayment.objects.filter(shareholder=h, payout__status="paid")
                .select_related("payout").order_by("-payout__pay_date"))
    from shareholders.models import ShareSettings
    par = ShareSettings.get().par_value
    return {
        "shares": shares,
        "total_shares": total,
        "percent": str((Decimal(shares) * 100 / total).quantize(Decimal("0.01"))) if total else "0",
        "par_value": str(par),
        "nominal_value": str(q(par * shares)),
        "paid_in": str(q(h.transactions.filter(kind="issue").aggregate(s=Sum("amount"))["s"])),
        "total_declared": str(q(sum((a.amount for a in allocations), ZERO))),
        "total_paid": str(q(sum((p.amount for p in payments), ZERO))),
        "owed": str(q(h.owed())),
        "next_payout_date": h.next_payout_date,
        "payout_frequency": h.payout_frequency,
        "payout_frequency_display": h.get_payout_frequency_display(),
        "dividends": [{
            "id": a.pk, "title": a.declaration.title, "record_date": a.declaration.record_date,
            "period_start": a.declaration.period_start, "period_end": a.declaration.period_end,
            "shares": a.shares, "percent": str(a.percent), "amount": str(a.amount),
        } for a in allocations],
        "payments": [{
            "id": p.pk, "pay_date": p.payout.pay_date, "amount": str(p.amount), "method": p.payout.method,
            "method_display": p.payout.get_method_display(), "reference": p.payout.reference,
        } for p in payments],
        "transactions": [{
            "id": t.pk, "date": t.date, "kind": t.kind, "kind_display": t.get_kind_display(), "shares": t.shares,
            "price_per_share": str(t.price_per_share), "amount": str(t.amount),
            "counterparty": t.counterparty.name if t.counterparty_id else "", "certificate_no": t.certificate_no,
        } for t in h.transactions.select_related("counterparty")],
    }


# ─── Portal login ────────────────────────────────────────────────────────────

def portal_url() -> str:
    from django.conf import settings
    if settings.DEBUG:
        from staff.utils.tenant_login_url import build_tenant_login_url
        return build_tenant_login_url()
    return f"https://shareholders.{settings.BASE_DOMAIN}/login"


def _split_name(h: Shareholder):
    name = (h.contact_person if h.kind == "company" and h.contact_person else h.name).strip()
    first, _, last = name.partition(" ")
    first = first or name
    # Logins need a last name: a one-word name (or a company) repeats it.
    return first, last.strip() or first


def _send_login(tenant_user, password, is_reset):
    from notifications.services.dispatcher import NotificationDispatcher
    from notifications.services.sms_signature import get_brand_signature
    from notifications.services.sms_service import SMSService
    from settings.models.organization_profile import OrganizationProfile
    profile = OrganizationProfile.objects.filter(id=1).first()
    org = (profile.trading_name or profile.organization_name) if profile else "Angaba Credit"
    url = portal_url()
    sent = {"email_sent": False, "sms_sent": False, "login_url": url}
    if tenant_user.email:
        try:
            NotificationDispatcher().trigger(
                event="staff_credentials", recipient=tenant_user.email,
                context={"first_name": tenant_user.first_name, "email": tenant_user.email, "password": password,
                         "login_url": url, "organization_name": org, "role_display": "Shareholder",
                         "is_reset": is_reset, "brand_signature": get_brand_signature()},
                send_sms=False,
            )
            sent["email_sent"] = True
        except Exception:
            logger.warning("[Shareholders] login email failed", exc_info=True)
    if tenant_user.phone_number:
        try:
            SMSService().send_raw(
                tenant_user.phone_number,
                f"Hi {tenant_user.first_name}, your {org} shareholder login: {url} Email: {tenant_user.email} "
                f"Password: {password} Please change it after you log in.", essential=True)
            sent["sms_sent"] = True
        except Exception:
            logger.warning("[Shareholders] login SMS failed", exc_info=True)
    return sent


def give_portal_access(h: Shareholder) -> dict:
    """Create the owner's login (role "investor") on shareholders.<domain> and send it to them."""
    from django.contrib.auth import get_user_model
    from django.db import connection
    from lendpoint.common.easy_password import easy_password
    from tenant_accounts.models.tenant_user import TenantUser

    if not h.email or not h.phone:
        raise ShareError("Add their email address and phone number first: the email is their username.")
    if h.user_id:
        tu = h.user
        if not tu.user.is_active:
            tu.user.is_active = True
            tu.user.save(update_fields=["is_active"])
            TenantUser.objects.filter(pk=tu.pk).update(is_active=True)
        return reset_portal_password(h)

    User = get_user_model()
    schema = connection.schema_name
    email = User.objects.normalize_email(h.email)
    if User.objects.filter(email__iexact=email, tenant_schema=schema).exists():
        raise ShareError("Someone already logs in with that email (staff or client). Use another email.")
    if User.objects.filter(phone_number=h.phone, tenant_schema=schema).exists():
        raise ShareError("Someone already logs in with that phone number. Clear the phone or use another.")
    first, last = _split_name(h)
    password = easy_password(6)
    from django.core.exceptions import ValidationError
    try:
        tu = _create_login(h, User, email, schema, first, last, password)
    except ValidationError as exc:
        msgs = "; ".join(f"{k.replace('_', ' ')}: {', '.join(v)}" for k, v in exc.message_dict.items()) \
            if hasattr(exc, "message_dict") else str(exc)
        raise ShareError(f"The login couldn't be created ({msgs}).")
    h.user = tu
    return _send_login(tu, password, is_reset=False)


def _create_login(h, User, email, schema, first, last, password):
    from tenant_accounts.models.tenant_user import TenantUser
    with transaction.atomic():
        user = User.objects.create(email=email, phone_number=h.phone, first_name=first, last_name=last,
                                   user_category="business_investor", must_change_password=True,
                                   tenant_schema=schema)
        user.set_password(password)
        user.save(update_fields=["password"])
        tu = TenantUser.objects.create(user=user, role="investor", first_name=first, last_name=last,
                                       phone_number=h.phone, email=email)
        # The "investor" role starts with some staff reports; a shareholder only uses their own portal.
        TenantUser.objects.filter(pk=tu.pk).update(permissions={})
        Shareholder.objects.filter(pk=h.pk).update(user=tu)
    return tu


def reset_portal_password(h: Shareholder) -> dict:
    from lendpoint.common.easy_password import easy_password
    if not h.user_id:
        raise ShareError("They don't have a login yet.")
    password = easy_password(6)
    auth = h.user.user
    auth.set_password(password)
    auth.must_change_password = True
    auth.save(update_fields=["password", "must_change_password"])
    return _send_login(h.user, password, is_reset=True)


def revoke_portal_access(h: Shareholder):
    from tenant_accounts.models.tenant_user import TenantUser
    if not h.user_id:
        return
    auth = h.user.user
    auth.is_active = False
    auth.save(update_fields=["is_active"])
    TenantUser.objects.filter(pk=h.user_id).update(is_active=False)
