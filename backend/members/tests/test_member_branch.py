"""Moving a client to another branch takes their open loans along; closed ones stay."""
from decimal import Decimal

from insights.tests import _MigratedTenantTestCase


class MoveClientBranchTests(_MigratedTenantTestCase):

    def test_open_loans_move_closed_stay(self):
        from branch.models import Branch
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_product import LoanProduct
        from members.api.views.member_branch import move_open_loans
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        home = Branch.objects.create(name="Kisumu T", code="KSMT")
        rodi = Branch.objects.create(name="Rodi T", code="RODIT")
        tu = TenantUser.objects.create_member(first_name="Move", last_name="Me", phone_number="+254700000777")
        TenantUser.objects.filter(pk=tu.pk).update(branch=home)
        member = Member.objects.create(tenant_user=tu, credit_score=90, loan_limit=Decimal("100000"))
        product = LoanProduct.objects.create(
            name="P", interest_rate=Decimal("10"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"), min_amount=Decimal("100"),
            minimum_credit_score=0)
        S = LoanApplication.LoanStatus
        loans = {st: LoanApplication(applicant=member, loan_product=product, principal_amount=Decimal("1000"),
                                     interest_rate=Decimal("10"), loan_status=st, branch=home)
                 for st in (S.ACTIVE, S.PENDING, S.WRITTEN_OFF, S.CLOSED, S.REJECTED)}
        LoanApplication.objects.bulk_create(loans.values())

        self.assertEqual(move_open_loans(member, rodi), 3)
        where = dict(LoanApplication.objects.filter(applicant=member).values_list("loan_status", "branch__name"))
        self.assertEqual(where, {S.ACTIVE: "Rodi T", S.PENDING: "Rodi T", S.WRITTEN_OFF: "Rodi T",
                                 S.CLOSED: "Kisumu T", S.REJECTED: "Kisumu T"})
        active = LoanApplication.objects.get(applicant=member, loan_status=S.ACTIVE)
        self.assertTrue(active.audit_logs.filter(description__contains="Moved from Kisumu T to Rodi T").exists())
        self.assertEqual(move_open_loans(member, rodi), 0)          # already there
