import re

from django.db import models

_REF = re.compile(r"^LN(\d{2})(\d{3,6})$")


def highest_ref(LoanApplication, year: str) -> int:
    """The highest LN<year>### number on any loan."""
    best = 0
    for ref in LoanApplication.objects.filter(application_ref__startswith=f"LN{year}").values_list(
            "application_ref", flat=True):
        m = _REF.match(ref)
        if m and m.group(1) == year:
            best = max(best, int(m.group(2)))
    return best


class LoanRefCounter(models.Model):
    """The last LN<year>### given out, so a deleted loan's number is never used again."""
    year = models.CharField(max_length=2, unique=True)
    last = models.PositiveIntegerField(default=0)

    @classmethod
    def next_ref(cls, year: str) -> str:
        """Call inside a transaction: the row lock keeps two new loans from sharing a number."""
        from loans.models.loan_application import LoanApplication
        cls.objects.get_or_create(year=year)
        row = cls.objects.select_for_update().get(year=year)
        row.last = max(row.last, highest_ref(LoanApplication, year)) + 1
        row.save(update_fields=["last"])
        return f"LN{year}{row.last:03d}"
