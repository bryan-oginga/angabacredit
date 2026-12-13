"""
Which company moved an M-Pesa payment for us.

M-Pesa repayments, STK pushes and disbursements share one set of tables
(MpesaC2BTransaction, MpesaSTKTransaction, MpesaB2CTransaction) whether they
went through Safaricom's own Daraja API or through Kopo Kopo — the money is
M-Pesa money either way, so matching, the unmatched queue and the loan steps
are the same. `provider` says which API, so the books post to the right cash
account (M-Pesa float vs Kopo Kopo wallet) and status checks ask the right API.
"""
from django.db import models


class PaymentProvider(models.TextChoices):
    DARAJA = "daraja", "Safaricom (Daraja)"
    KOPOKOPO = "kopokopo", "Kopo Kopo"


def provider_field():
    return models.CharField(max_length=10, choices=PaymentProvider.choices, default=PaymentProvider.DARAJA,
                            db_index=True)
