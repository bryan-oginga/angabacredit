from datetime import date

from rest_framework import serializers

from decimal import Decimal, InvalidOperation

from payroll.models import (
    Employee, EmploymentType, PayItem, PayrollRun, PayrollSettings, Payslip, StatutoryDeduction, statutory_defaults,
)
from payroll.services.payroll_service import kenya_rules, parse_period

STATUTORY_FIELDS = ("apply_paye", "apply_nssf", "apply_shif", "apply_housing_levy", "apply_withholding")
STATUTORY_LABELS = {"apply_paye": "PAYE", "apply_nssf": "NSSF", "apply_shif": "SHIF",
                    "apply_housing_levy": "Housing levy", "apply_withholding": "Withholding tax"}


class PeriodField(serializers.Field):
    """A month: 'YYYY-MM' in, 'YYYY-MM' out (stored as the first of the month)."""

    def to_internal_value(self, data):
        p = parse_period(data)
        if p is None:
            raise serializers.ValidationError("Use YYYY-MM.")
        return p

    def to_representation(self, value):
        return value.strftime("%Y-%m") if value else None


class EmployeeSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    employment_type_display = serializers.CharField(source="get_employment_type_display", read_only=True)
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    branch_name = serializers.CharField(source="branch.name", default="", read_only=True)
    staff_name = serializers.SerializerMethodField()
    member_name = serializers.SerializerMethodField()
    statutory_off = serializers.SerializerMethodField()
    employee_no = serializers.CharField(required=False, allow_blank=True, max_length=30)
    # Optional on create: the employment type's defaults fill in what isn't sent.
    apply_paye = serializers.BooleanField(required=False)
    apply_nssf = serializers.BooleanField(required=False)
    apply_shif = serializers.BooleanField(required=False)
    apply_housing_levy = serializers.BooleanField(required=False)
    apply_withholding = serializers.BooleanField(required=False)

    class Meta:
        model = Employee
        fields = [
            "id", "employee_no", "staff", "staff_name", "member", "member_name",
            "first_name", "middle_name", "last_name", "full_name", "phone", "email",
            "national_id", "kra_pin", "nssf_no", "shif_no",
            "job_title", "department", "branch", "branch_name",
            "employment_type", "employment_type_display", "date_joined", "date_left", "status", "status_display",
            "basic_salary", "payment_method", "payment_method_display",
            "bank_name", "bank_branch", "bank_account_no", "mpesa_phone",
            *STATUTORY_FIELDS, "secondary_employment", "disability_exempt", "disability_cert_no",
            "statutory_exempt", "exemption_note",
            "statutory_off", "created_at", "updated_at",
        ]
        read_only_fields = ["status", "created_at", "updated_at"]

    def get_staff_name(self, obj):
        s = obj.staff
        return f"{s.first_name} {s.last_name}".strip() if s else ""

    def get_member_name(self, obj):
        return obj.member.full_name if obj.member_id else ""

    def _custom_names(self):
        if "custom_names" not in self.context:
            self.context["custom_names"] = dict(StatutoryDeduction.objects.values_list("id", "name"))
        return self.context["custom_names"]

    def get_statutory_off(self, obj):
        """Statutory deductions this person doesn't get that their employment type normally would."""
        if not self.context.get("kenya", kenya_rules()):
            names = self._custom_names()
            return [names[int(i)] for i in (obj.statutory_exempt or []) if str(i).isdigit() and int(i) in names]
        defaults = statutory_defaults(obj.employment_type)
        return [STATUTORY_LABELS[k] for k in STATUTORY_FIELDS if defaults[k] and not getattr(obj, k)]

    def validate_employee_no(self, value):
        value = (value or "").strip()
        if value and Employee.objects.filter(employee_no=value).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Another employee already has this number.")
        return value

    def validate_staff(self, value):
        if value and value.role in ("member", "investor"):
            raise serializers.ValidationError("Pick a staff member.")
        if value and Employee.objects.filter(staff=value).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("This staff member is already on the payroll.")
        return value

    def validate_statutory_exempt(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Send a list of deduction ids.")
        ids = sorted({int(v) for v in value if str(v).isdigit()})
        known = set(StatutoryDeduction.objects.filter(pk__in=ids).values_list("pk", flat=True))
        return [i for i in ids if i in known]

    def validate_basic_salary(self, value):
        if value < 0:
            raise serializers.ValidationError("Salary can't be negative.")
        return value

    def validate(self, attrs):
        inst = self.instance
        get = lambda k, default=None: attrs.get(k, getattr(inst, k, default) if inst else default)  # noqa: E731

        etype = get("employment_type", EmploymentType.PERMANENT)
        defaults = statutory_defaults(etype)
        if inst is None or "employment_type" in attrs and attrs["employment_type"] != inst.employment_type:
            # New employee, or a new employment type: start from that type's switches unless sent.
            for k in STATUTORY_FIELDS:
                attrs.setdefault(k, defaults[k])

        def effective(k):
            if k in attrs:
                return attrs[k]
            return getattr(inst, k) if inst else defaults[k]

        if kenya_rules():
            switched_off = [STATUTORY_LABELS[k] for k in STATUTORY_FIELDS if defaults[k] and not effective(k)]
        else:
            exempt = get("statutory_exempt") or []
            switched_off = list(StatutoryDeduction.objects.filter(pk__in=exempt).values_list("name", flat=True))
        if switched_off and not (get("exemption_note") or "").strip():
            raise serializers.ValidationError({"exemption_note": (
                f"Say why {', '.join(switched_off)} {'is' if len(switched_off) == 1 else 'are'} switched off "
                f"for this person. {EmploymentType(etype).label} staff normally pay it.")})

        if get("disability_exempt") and not (get("disability_cert_no") or "").strip():
            raise serializers.ValidationError({"disability_cert_no": "Enter the KRA exemption certificate number."})

        joined, left = get("date_joined"), get("date_left")
        if joined and left and left < joined:
            raise serializers.ValidationError({"date_left": "Can't be before the date they joined."})

        staff = get("staff")
        if staff and inst is None:
            # Fill the basics from the staff profile when left blank.
            for f_emp, f_staff in (("first_name", "first_name"), ("middle_name", "middle_name"),
                                   ("last_name", "last_name"), ("phone", "phone_number"), ("email", "email")):
                if not attrs.get(f_emp):
                    attrs[f_emp] = getattr(staff, f_staff) or ""
            attrs.setdefault("branch", staff.branch)
        return attrs

    def create(self, validated):
        if not validated.get("employee_no"):
            validated["employee_no"] = Employee.next_number()
        return super().create(validated)


class PayItemSerializer(serializers.ModelSerializer):
    start_period = PeriodField()
    end_period = PeriodField(required=False, allow_null=True)
    one_off = serializers.BooleanField(write_only=True, required=False, default=False)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    loan_ref = serializers.CharField(source="loan.application_ref", default="", read_only=True)
    loan_balance = serializers.DecimalField(source="loan.outstanding_balance", max_digits=14, decimal_places=2,
                                            default=None, read_only=True)

    class Meta:
        model = PayItem
        fields = ["id", "employee", "kind", "kind_display", "category", "category_display", "name", "amount",
                  "taxable", "loan", "loan_ref", "loan_balance", "start_period", "end_period", "one_off",
                  "is_active", "note", "created_at"]
        read_only_fields = ["employee", "created_at"]

    def validate(self, attrs):
        inst = self.instance
        get = lambda k: attrs.get(k, getattr(inst, k, None) if inst else None)  # noqa: E731
        kind, category = get("kind"), get("category") or PayItem.Category.OTHER
        allowed = PayItem.EARNING_CATEGORIES if kind == PayItem.Kind.EARNING else PayItem.DEDUCTION_CATEGORIES
        if category not in allowed:
            raise serializers.ValidationError({"category": f"Not a valid {kind} type."})
        amount = get("amount")
        if amount is not None and amount <= 0:
            raise serializers.ValidationError({"amount": "Enter an amount above zero."})

        if attrs.pop("one_off", False):
            attrs["end_period"] = attrs.get("start_period") or get("start_period")
        start, end = get("start_period"), attrs.get("end_period", getattr(inst, "end_period", None) if inst else None)
        if start and end and end < start:
            raise serializers.ValidationError({"end_period": "Can't be before the first month."})

        employee = self.context.get("employee") or (inst.employee if inst else None)
        loan = get("loan")
        if category == PayItem.Category.LOAN:
            if loan is None:
                raise serializers.ValidationError({"loan": "Pick the loan this repays."})
            if not employee.member_id or loan.applicant_id != employee.member_id:
                raise serializers.ValidationError({"loan": "That loan isn't this employee's."})
        else:
            attrs["loan"] = None
        # "taxable" only means something for earnings, and reimbursements are never taxed.
        if kind == PayItem.Kind.DEDUCTION or category == PayItem.Category.REIMBURSEMENT:
            attrs["taxable"] = False
        return attrs


class PayslipSerializer(serializers.ModelSerializer):
    total_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    employment_type_display = serializers.SerializerMethodField()
    period = PeriodField(source="run.period", read_only=True)
    run_status = serializers.CharField(source="run.status", read_only=True)
    email = serializers.SerializerMethodField()

    class Meta:
        model = Payslip
        exclude = ["run"]

    def get_employment_type_display(self, obj):
        try:
            return EmploymentType(obj.employment_type).label
        except ValueError:
            return obj.employment_type

    def get_email(self, obj):
        e = obj.employee
        return e.email or (e.staff.email if e.staff_id and e.staff else "") or ""


class OwnPayslipSerializer(serializers.ModelSerializer):
    """What an employee sees of their own payslip."""
    period = PeriodField(source="run.period", read_only=True)
    pay_date = serializers.DateField(source="run.pay_date", read_only=True)
    total_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Payslip
        fields = ["id", "period", "pay_date", "gross_pay", "total_deductions", "net_pay", "paye", "nssf_employee",
                  "shif", "housing_levy", "other_deductions", "earnings", "deductions", "basic_pay",
                  "statutory_lines", "custom_statutory"]


def _user_name(u):
    tp = getattr(u, "tenant_profile", None) if u else None
    return f"{tp.first_name} {tp.last_name}".strip() if tp else (getattr(u, "email", "") or "")


class PayrollRunSerializer(serializers.ModelSerializer):
    period = PeriodField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    paid_from_display = serializers.CharField(source="get_paid_from_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    paid_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PayrollRun
        exclude = ["created_by", "approved_by", "paid_by"]

    def get_created_by_name(self, obj):
        return _user_name(obj.created_by)

    def get_approved_by_name(self, obj):
        return _user_name(obj.approved_by)

    def get_paid_by_name(self, obj):
        return _user_name(obj.paid_by)


class PayrollSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollSettings
        exclude = ["id"]
        read_only_fields = ["updated_at"]


class RunCreateSerializer(serializers.Serializer):
    period = PeriodField()

    def validate_period(self, value):
        today = date.today()
        if value > date(today.year + (today.month == 12), today.month % 12 + 1, 1):
            raise serializers.ValidationError("Payroll can be started at most one month ahead.")
        return value


class MarkPaidSerializer(serializers.Serializer):
    pay_date = serializers.DateField(required=False)
    paid_from = serializers.ChoiceField(choices=PayrollSettings.PayFrom.choices, required=False)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    send_emails = serializers.BooleanField(required=False, allow_null=True, default=None)


def _dec(v, label):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        raise serializers.ValidationError({"bands": f"{label}: enter a number."})
    if d < 0:
        raise serializers.ValidationError({"bands": f"{label}: can't be negative."})
    return d


class StatutoryDeductionSerializer(serializers.ModelSerializer):
    method_display = serializers.CharField(source="get_method_display", read_only=True)

    class Meta:
        model = StatutoryDeduction
        fields = ["id", "name", "method", "method_display", "employee_rate", "employer_rate", "pay_ceiling",
                  "minimum", "maximum", "fixed_employee", "fixed_employer", "bands", "relief",
                  "reduces_taxable_pay", "applies_to_consultants", "is_active", "position", "preset",
                  "created_at", "updated_at"]
        read_only_fields = ["preset", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Give it a name.")
        return value

    def validate(self, attrs):
        inst = self.instance
        get = lambda k: attrs.get(k, getattr(inst, k) if inst else None)  # noqa: E731
        method = get("method") or StatutoryDeduction.Method.PERCENT
        for k in ("employee_rate", "employer_rate"):
            v = get(k)
            if v is not None and not (0 <= v <= 100):
                raise serializers.ValidationError({k: "Enter a percentage between 0 and 100."})
        for k in ("pay_ceiling", "minimum", "maximum", "fixed_employee", "fixed_employer", "relief"):
            v = get(k)
            if v is not None and v < 0:
                raise serializers.ValidationError({k: "Can't be negative."})

        if method == StatutoryDeduction.Method.PERCENT:
            if not (get("employee_rate") or get("employer_rate")):
                raise serializers.ValidationError({"employee_rate": "Enter the employee or employer rate."})
            lo, hi = get("minimum"), get("maximum")
            if lo is not None and hi is not None and hi < lo:
                raise serializers.ValidationError({"maximum": "Can't be below the minimum."})
        elif method == StatutoryDeduction.Method.FIXED:
            if not (get("fixed_employee") or get("fixed_employer")):
                raise serializers.ValidationError({"fixed_employee": "Enter the employee or employer amount."})
        else:
            bands = get("bands") or []
            if not isinstance(bands, list) or not bands:
                raise serializers.ValidationError({"bands": "Add at least one tax band."})
            clean, last = [], Decimal("0")
            for i, b in enumerate(bands, 1):
                if not isinstance(b, dict):
                    raise serializers.ValidationError({"bands": f"Band {i}: invalid."})
                rate = _dec(b.get("rate", 0), f"Band {i} rate")
                if rate > 100:
                    raise serializers.ValidationError({"bands": f"Band {i}: the rate is a percentage up to 100."})
                up_to = b.get("up_to")
                last_band = i == len(bands)
                if up_to in (None, ""):
                    if not last_band:
                        raise serializers.ValidationError({"bands": f"Band {i}: only the last band has no upper limit."})
                    clean.append({"up_to": None, "rate": str(rate)})
                    continue
                up = _dec(up_to, f"Band {i} upper limit")
                if up <= last:
                    raise serializers.ValidationError({"bands": f"Band {i}: each upper limit must be above the one before."})
                last = up
                clean.append({"up_to": str(up), "rate": str(rate)})
            attrs["bands"] = clean
        return attrs
