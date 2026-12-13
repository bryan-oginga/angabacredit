from decimal import Decimal

from django.db import transaction

from refferal.models import ReferralEarning

REFERRAL_REWARD_AMOUNT = Decimal("1000.00")


def credit_referral_reward_if_eligible(invoice):
    """
    Called after an Invoice is saved. Credits the referrer once — the
    moment the referred Client's first invoice is marked paid (a trial
    converting to a paying subscription), never on signup alone.
    """
    if not invoice.is_paid:
        return

    client = invoice.client
    if not client.referred_by_id:
        return

    if ReferralEarning.objects.filter(referred_client=client).exists():
        return

    is_first_paid_invoice = not (
        type(invoice)
        .objects.filter(client=client, is_paid=True)
        .exclude(pk=invoice.pk)
        .exists()
    )
    if not is_first_paid_invoice:
        return

    with transaction.atomic():
        ReferralEarning.objects.get_or_create(
            referred_client=client,
            defaults={
                "referrer": client.referred_by,
                "invoice": invoice,
                "amount": REFERRAL_REWARD_AMOUNT,
            },
        )
