"""
HR records for the people on the payroll (payroll.Employee): leave, staff
documents, performance reviews and disciplinary records.

There is one staff list. HR never keeps its own copy of a person: everything
here hangs off payroll.Employee, so someone added to the payroll is on HR too.

Leave
    LeaveType       annual, sick, maternity… with days a year (none = no limit)
    LeaveRequest    pending ──approve──▶ approved      pending ──reject──▶ rejected
                    pending/approved (not yet started) ──cancel──▶ cancelled
    LeaveAdjustment days added or taken off a balance by hand, with a reason
    PublicHoliday   not counted as leave days

    Balance for a year = entitlement (pro-rated in the year they joined)
                         + days carried over from last year (up to the type's cap)
                         + adjustments − approved days (− pending, for "available").

    Approved leave of an unpaid type reduces basic pay on the payroll
    (hrm.services.unpaid_leave_days, read by payroll_service.build_payslip).
"""
import os
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import connection, models

from lendpoint.storage_paths import tenant_prefixed_path

ZERO = Decimal("0")
FILE_TYPES = ["pdf", "jpg", "jpeg", "png"]


def hr_file_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return tenant_prefixed_path(connection.schema_name, "hr_documents", f"{uuid.uuid4()}{ext}")


DEFAULT_DEPARTMENTS = [
    "Recovery", "Collections", "Credit", "Finance & Accounts", "Operations", "Customer Service",
    "Marketing & Sales", "Human Resources", "Administration", "ICT", "Audit & Compliance", "Management",
]


def default_departments():
    return list(DEFAULT_DEPARTMENTS)


class HRSettings(models.Model):
    """Singleton (pk=1)."""
    saturday_is_workday = models.BooleanField(
        default=False, help_text="Count Saturdays as leave days (a six-day week).")
    review_criteria = models.JSONField(
        default=list, blank=True, help_text="What every performance review rates, 1 to 5.")
    departments = models.JSONField(
        default=default_departments, blank=True,
        help_text="The departments staff and employees are picked from (Staff and Payroll forms).")
    updated_at = models.DateTimeField(auto_now=True)

    DEFAULT_CRITERIA = [
        "Quality of work", "Targets & productivity", "Attendance & punctuality",
        "Teamwork", "Customer care", "Integrity",
    ]

    class Meta:
        verbose_name = verbose_name_plural = "HR settings"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"review_criteria": list(cls.DEFAULT_CRITERIA)})
        return obj


# ─── Leave ───────────────────────────────────────────────────────────────────

class LeaveType(models.Model):
    name = models.CharField(max_length=80, unique=True)
    # None = no limit (unpaid leave, compassionate leave by approval).
    days_per_year = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    is_paid = models.BooleanField(default=True, help_text="Unpaid leave reduces basic pay on the payroll.")
    prorate_first_year = models.BooleanField(
        default=True, help_text="In the year someone joins, they get a share of the year's days.")
    max_carry_over = models.DecimalField(
        max_digits=5, decimal_places=1, default=ZERO, help_text="Unused days that roll into next year.")
    is_active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "name"]

    @property
    def has_balance(self):
        return self.days_per_year is not None

    def __str__(self):
        return self.name


# Uganda Employment Act 2006: 21 working days annual leave (s.54), maternity
# 60 working days (s.56), paternity 4 working days (s.57); sick pay for up to
# two months (s.55). The organisation can change any of them.
UGANDA_LEAVE_TYPES = [
    dict(name="Annual leave", days_per_year=Decimal("21"), is_paid=True, prorate_first_year=True,
         max_carry_over=Decimal("5")),
    dict(name="Sick leave", days_per_year=Decimal("30"), is_paid=True, prorate_first_year=False),
    dict(name="Maternity leave", days_per_year=Decimal("60"), is_paid=True, prorate_first_year=False),
    dict(name="Paternity leave", days_per_year=Decimal("4"), is_paid=True, prorate_first_year=False),
    dict(name="Compassionate leave", days_per_year=Decimal("5"), is_paid=True, prorate_first_year=False),
    dict(name="Study leave", days_per_year=None, is_paid=True, prorate_first_year=False),
    dict(name="Unpaid leave", days_per_year=None, is_paid=False, prorate_first_year=False),
]


class LeaveRequest(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    LIVE = ("pending", "approved")

    employee = models.ForeignKey("payroll.Employee", on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="requests")
    start_date = models.DateField()
    end_date = models.DateField()
    half_day = models.BooleanField(default=False, help_text="Half a day (start and end the same day).")
    days = models.DecimalField(max_digits=5, decimal_places=1, help_text="Leave days counted (working days).")
    reason = models.TextField(blank=True, default="")
    handover_note = models.CharField(max_length=255, blank=True, default="")

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "-id"]
        indexes = [models.Index(fields=["employee", "start_date"])]

    def __str__(self):
        return f"{self.leave_type} {self.start_date}–{self.end_date} for {self.employee_id} ({self.status})"


class LeaveAdjustment(models.Model):
    """Days added to (or taken off) one person's balance for one year by hand."""
    employee = models.ForeignKey("payroll.Employee", on_delete=models.CASCADE, related_name="leave_adjustments")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, related_name="adjustments")
    year = models.PositiveSmallIntegerField()
    days = models.DecimalField(max_digits=5, decimal_places=1)
    note = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        ordering = ["-year", "-created_at"]


class PublicHoliday(models.Model):
    date = models.DateField(unique=True)
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} {self.name}"


# Fixed-date public holidays in Uganda. Easter and Eid move: add them each year.
UGANDA_FIXED_HOLIDAYS = [
    (1, 1, "New Year's Day"), (1, 26, "Liberation Day"), (2, 16, "Archbishop Janani Luwum Day"),
    (3, 8, "International Women's Day"), (5, 1, "Labour Day"), (6, 3, "Martyrs' Day"),
    (6, 9, "National Heroes' Day"), (10, 9, "Independence Day"), (12, 25, "Christmas Day"),
    (12, 26, "Boxing Day"),
]


# ─── Documents ───────────────────────────────────────────────────────────────

class EmployeeDocument(models.Model):

    class Category(models.TextChoices):
        CONTRACT = "contract", "Employment contract"
        OFFER = "offer", "Offer / appointment letter"
        ID = "id", "National ID / passport"
        CERTIFICATE = "certificate", "Academic certificate"
        CV = "cv", "CV"
        PERMIT = "permit", "Work permit / licence"
        MEDICAL = "medical", "Medical"
        OTHER = "other", "Other"

    employee = models.ForeignKey("payroll.Employee", on_delete=models.CASCADE, related_name="hr_documents")
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to=hr_file_path, validators=[FileExtensionValidator(FILE_TYPES)])
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True)
    note = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "-created_at"]

    def __str__(self):
        return self.title


# ─── Performance reviews ─────────────────────────────────────────────────────

class PerformanceReview(models.Model):
    """
    A draft is the reviewer's working copy. Completing it fixes the ratings and
    lets the employee see it (and add their own comment) under My HR.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        COMPLETED = "completed", "Completed"

    employee = models.ForeignKey("payroll.Employee", on_delete=models.CASCADE, related_name="reviews")
    title = models.CharField(max_length=120, help_text="e.g. 2026 annual review, probation review")
    period_start = models.DateField()
    period_end = models.DateField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                 blank=True, related_name="+")
    # [{criterion, rating (1–5), comment}]
    scores = models.JSONField(default=list, blank=True)
    overall_rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    strengths = models.TextField(blank=True, default="")
    improvements = models.TextField(blank=True, default="")
    goals = models.TextField(blank=True, default="", help_text="Goals for the next period.")
    employee_comment = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period_end", "-id"]

    RATING_LABELS = {1: "Poor", 2: "Below expectations", 3: "Meets expectations", 4: "Exceeds expectations",
                     5: "Outstanding"}

    def average(self):
        ratings = [int(s["rating"]) for s in self.scores or [] if str(s.get("rating") or "").isdigit()]
        if not ratings:
            return None
        return (Decimal(sum(ratings)) / len(ratings)).quantize(Decimal("0.1"))


# ─── Disciplinary ────────────────────────────────────────────────────────────

class DisciplinaryRecord(models.Model):

    class Kind(models.TextChoices):
        VERBAL = "verbal_warning", "Verbal warning"
        WRITTEN = "written_warning", "Written warning"
        FINAL = "final_warning", "Final written warning"
        SUSPENSION = "suspension", "Suspension"
        DISMISSAL = "dismissal", "Dismissal"
        COUNSELLING = "counselling", "Counselling / note"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    employee = models.ForeignKey("payroll.Employee", on_delete=models.CASCADE, related_name="disciplinary")
    date = models.DateField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    subject = models.CharField(max_length=200)
    details = models.TextField(blank=True, default="", help_text="What happened.")
    action_taken = models.TextField(blank=True, default="")
    employee_response = models.TextField(blank=True, default="")
    suspension_from = models.DateField(null=True, blank=True)
    suspension_to = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, help_text="When a warning stops counting.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    attachment = models.FileField(upload_to=hr_file_path, null=True, blank=True,
                                  validators=[FileExtensionValidator(FILE_TYPES)])
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
