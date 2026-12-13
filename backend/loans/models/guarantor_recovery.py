from django.db import models


class GuarantorRecovery(models.Model):
    """
    Money taken from a guarantor's account to pay a loan they guaranteed —
    written only by loans.services.guarantor_recovery. Also caps what each
    guarantor pays on a loan at their guaranteed_amount.
    """
    loan = models.ForeignKey("loans.LoanApplication", on_delete=models.CASCADE, related_name="guarantor_recoveries")
    guarantor = models.ForeignKey("loans.LoanGuarantor", on_delete=models.PROTECT, related_name="recoveries")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="guarantor_recoveries",
                               help_text="The guarantor whose account paid.")
    account_type = models.ForeignKey("finance.MemberAccountType", on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="+", help_text="Empty: their Client balance.")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    wallet_entry = models.ForeignKey("finance.WalletLedgerEntry", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    ledger_entry = models.ForeignKey("finance.GeneralLedger", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    days_late = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.amount} from guarantor {self.member_id} → loan {self.loan_id}"
