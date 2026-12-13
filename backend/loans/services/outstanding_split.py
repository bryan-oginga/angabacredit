"""
Principal and interest still owed on each loan, for the Loan Applications list.

Same split as the Outstanding Balance report (loans.api.views.portfolio_reports):
payments go penalty → fee → interest → principal, and schedule rows without a
stored principal/interest split are divided in the loan's own proportions.
One schedule query for the whole list.
"""
from collections import defaultdict
from decimal import Decimal

ZERO = Decimal("0.00")


def outstanding_split(loans):
    """{loan id: {"principal": Decimal, "interest": Decimal}} for loans with unpaid rows."""
    from loans.api.views.portfolio_reports import _loan_mix, _with_split
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.services.settlement_service import _unpaid

    by_id = {l.id: l for l in loans}
    if not by_id:
        return {}
    rows = defaultdict(list)
    for r in (LoanRepaymentSchedule.objects.filter(loan_id__in=by_id, is_paid=False)
              .only("loan_id", "row_type", "amount_due", "penalty_amount", "amount_paid",
                    "principal_due", "interest_due", "fee_due")):
        rows[r.loan_id].append(r)

    split = {}
    for loan_id, unpaid_rows in rows.items():
        mix = _loan_mix(by_id[loan_id])
        principal = interest = ZERO
        for r in unpaid_rows:
            left = _unpaid(_with_split(r, mix))
            principal += max(left["principal"], ZERO)
            interest += max(left["interest"], ZERO)
        split[loan_id] = {"principal": principal, "interest": interest}
    return split
