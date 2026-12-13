"""A pending loan's detail page shows the figures approval will store."""
from loans.api.serializers.loan_detail_serializer import LoanApplicationDetailSerializer as Detail
from loans.models import LoanApplication
from loans.services.approval_service import LoanApprovalService
from loans.tests.test_accounting import _LoanFixture


class PendingLoanQuoteTests(_LoanFixture):

    def test_pending_figures_match_approval(self):
        self.product.charges = [
            {"name": "NTSA", "type": "fixed", "value": "1", "recovery": "installment", "frequency": "daily"}]
        self.product.save()
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=10000,
            interest_rate=self.product.interest_rate, loan_status=LoanApplication.LoanStatus.PENDING,
            extra_fees=[
                {"name": "Battery", "type": "fixed", "value": "1400", "amount": "1400.00", "deduct": True},
                {"name": "NTSA", "type": "fixed", "value": "19", "source": "product", "override": True}])
        quoted = Detail(loan).data
        loan.refresh_from_db()
        self.assertEqual(loan.total_repayment, 0)               # nothing saved
        self.assertEqual([f["name"] for f in quoted["extra_fees"]], ["Battery", "NTSA"])
        self.assertGreater(float(quoted["total_repayment"]), 10000)

        LoanApprovalService.approve(loan)
        approved = Detail(LoanApplication.objects.get(pk=loan.pk)).data
        for field in Detail.QUOTED_FIELDS:
            self.assertEqual(quoted[field], approved[field], field)
