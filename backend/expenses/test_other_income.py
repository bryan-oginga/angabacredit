"""Other income (insurance commission, brokerage fees…): its own P&L line, posted to the books on save."""
from datetime import date
from decimal import Decimal as D

from django.db.models import Sum

from expenses.models import IncomeCategory, OtherIncome
from expenses.services import other_income
from finance.models.accounting import JournalLine
from finance.services import accounting_service as acc
from insights.tests import _MigratedTenantTestCase


def _balance(code):
    t = JournalLine.objects.filter(account__code=code).aggregate(d=Sum("debit"), c=Sum("credit"))
    return (t["d"] or D(0)) - (t["c"] or D(0))


class OtherIncomeTests(_MigratedTenantTestCase):

    def setUp(self):
        acc.enable_for_new_tenant()
        self.insurance = IncomeCategory.objects.create(name="Insurance Commission")
        self.trucks = IncomeCategory.objects.create(name="Truck Sales Commission")

    def _record(self, category, amount, into="MPESA"):
        income = OtherIncome.objects.create(category=category, amount=D(amount), received_on=date(2026, 11, 20),
                                            received_into=into, reference="UKX123")
        other_income.saved(income)
        return income

    def test_each_category_is_its_own_income_line(self):
        self._record(self.insurance, "15000")
        self._record(self.trucks, "40000", into="BANK")
        self.insurance.refresh_from_db()
        self.trucks.refresh_from_db()
        ins, trk = self.insurance.account, self.trucks.account
        self.assertEqual((ins.type, ins.name), ("income", "Insurance Commission"))
        self.assertNotEqual(ins.code, trk.code)
        self.assertEqual(_balance(ins.code), D("-15000.00"))      # income: credit
        self.assertEqual(_balance(trk.code), D("-40000.00"))
        self.assertEqual(_balance(acc.MPESA), D("15000.00"))
        self.assertEqual(_balance(acc.BANK), D("40000.00"))

    def test_edit_reposts_and_delete_reverses(self):
        income = self._record(self.insurance, "15000")
        income.amount, income.received_into = D("12000"), "CASH"
        income.save()
        other_income.saved(income)
        code = self.insurance.account.code if self.insurance.account_id else IncomeCategory.objects.get(
            pk=self.insurance.pk).account.code
        self.assertEqual(_balance(code), D("-12000.00"))
        self.assertEqual((_balance(acc.MPESA), _balance(acc.CASH)), (D("0.00"), D("12000.00")))
        pk = income.pk
        income.delete()
        other_income.deleted(pk)
        self.assertEqual(_balance(code), D("0.00"))
        self.assertEqual(_balance(acc.CASH), D("0.00"))
