from rest_framework import serializers

from hrm.models import (
    DisciplinaryRecord, EmployeeDocument, HRSettings, LeaveAdjustment, LeaveRequest, LeaveType, PerformanceReview,
    PublicHoliday,
)


def _name(user):
    if user is None:
        return ""
    return (f"{user.first_name} {user.last_name}".strip() or user.email or "")


class HRSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = HRSettings
        fields = ["saturday_is_workday", "review_criteria", "departments", "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_departments(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("A list of departments.")
        clean = []
        for v in value:
            name = str(v).strip()[:100]
            if name and name.lower() not in {c.lower() for c in clean}:
                clean.append(name)
        if not clean:
            raise serializers.ValidationError("Add at least one department.")
        return clean

    def validate_review_criteria(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("A list of criteria.")
        clean = [str(v).strip()[:80] for v in value if str(v).strip()]
        if not clean:
            raise serializers.ValidationError("Add at least one thing to rate.")
        return clean


class LeaveTypeSerializer(serializers.ModelSerializer):
    in_use = serializers.SerializerMethodField()

    class Meta:
        model = LeaveType
        fields = ["id", "name", "days_per_year", "is_paid", "prorate_first_year", "max_carry_over", "is_active",
                  "position", "in_use"]

    def get_in_use(self, obj):
        return obj.requests.exists()

    def validate(self, attrs):
        days = attrs.get("days_per_year", getattr(self.instance, "days_per_year", None))
        if days is not None and days < 0:
            raise serializers.ValidationError({"days_per_year": "Can't be negative."})
        if attrs.get("max_carry_over") is not None and attrs["max_carry_over"] < 0:
            raise serializers.ValidationError({"max_carry_over": "Can't be negative."})
        return attrs


class PublicHolidaySerializer(serializers.ModelSerializer):
    class Meta:
        model = PublicHoliday
        fields = ["id", "date", "name"]


class LeaveRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_no = serializers.CharField(source="employee.employee_no", read_only=True)
    department = serializers.CharField(source="employee.department", read_only=True)
    leave_type_name = serializers.CharField(source="leave_type.name", read_only=True)
    is_paid = serializers.BooleanField(source="leave_type.is_paid", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ["id", "employee", "employee_name", "employee_no", "department", "leave_type", "leave_type_name",
                  "is_paid", "start_date", "end_date", "half_day", "days", "reason", "handover_note", "status",
                  "status_display", "requested_by_name", "decided_by_name", "decided_at", "decision_note",
                  "created_at"]
        read_only_fields = fields

    def get_requested_by_name(self, obj):
        return _name(obj.requested_by)

    def get_decided_by_name(self, obj):
        return _name(obj.decided_by)


class LeaveInputSerializer(serializers.Serializer):
    leave_type = serializers.PrimaryKeyRelatedField(queryset=LeaveType.objects.all())
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    half_day = serializers.BooleanField(required=False, default=False)
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)
    handover_note = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class LeaveAdjustmentSerializer(serializers.ModelSerializer):
    leave_type_name = serializers.CharField(source="leave_type.name", read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LeaveAdjustment
        fields = ["id", "leave_type", "leave_type_name", "year", "days", "note", "created_at", "created_by_name"]
        read_only_fields = ["created_at"]

    def get_created_by_name(self, obj):
        return _name(obj.created_by)

    def validate_days(self, value):
        if value == 0:
            raise serializers.ValidationError("Add or take off at least half a day.")
        if (value * 2) % 1:
            raise serializers.ValidationError("Use whole or half days.")
        return value


class EmployeeDocumentSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    url = serializers.SerializerMethodField()
    uploaded_by_name = serializers.SerializerMethodField()
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)

    class Meta:
        model = EmployeeDocument
        fields = ["id", "employee", "employee_name", "category", "category_display", "title", "file", "url",
                  "issued_on", "expires_on", "note", "uploaded_by_name", "created_at"]
        read_only_fields = ["employee", "created_at"]
        extra_kwargs = {"file": {"write_only": True}}

    def get_url(self, obj):
        try:
            return obj.file.url if obj.file else ""
        except Exception:
            return ""

    def get_uploaded_by_name(self, obj):
        return _name(obj.uploaded_by)

    def validate_file(self, f):
        if f and f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("Files can be up to 10 MB.")
        return f


class PerformanceReviewSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    reviewer_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = PerformanceReview
        fields = ["id", "employee", "employee_name", "title", "period_start", "period_end", "reviewer",
                  "reviewer_name", "scores", "overall_rating", "strengths", "improvements", "goals",
                  "employee_comment", "status", "status_display", "completed_at", "created_at", "updated_at"]
        read_only_fields = ["employee", "reviewer", "overall_rating", "employee_comment", "status", "completed_at",
                            "created_at", "updated_at"]

    def get_reviewer_name(self, obj):
        return _name(obj.reviewer)

    def validate_scores(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("A list of scores.")
        clean = []
        for row in value:
            if not isinstance(row, dict) or not str(row.get("criterion") or "").strip():
                continue
            rating = row.get("rating")
            if rating in ("", None):
                rating = None
            else:
                try:
                    rating = int(rating)
                except (TypeError, ValueError):
                    raise serializers.ValidationError("Ratings are 1 to 5.")
                if not 1 <= rating <= 5:
                    raise serializers.ValidationError("Ratings are 1 to 5.")
            clean.append({"criterion": str(row["criterion"]).strip()[:80], "rating": rating,
                          "comment": str(row.get("comment") or "")[:1000]})
        return clean

    def validate(self, attrs):
        start = attrs.get("period_start", getattr(self.instance, "period_start", None))
        end = attrs.get("period_end", getattr(self.instance, "period_end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"period_end": "Ends before it starts."})
        return attrs


class DisciplinaryRecordSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    recorded_by_name = serializers.SerializerMethodField()
    attachment_url = serializers.SerializerMethodField()
    is_current = serializers.SerializerMethodField()

    class Meta:
        model = DisciplinaryRecord
        fields = ["id", "employee", "employee_name", "date", "kind", "kind_display", "subject", "details",
                  "action_taken", "employee_response", "suspension_from", "suspension_to", "expires_on", "status",
                  "status_display", "attachment", "attachment_url", "is_current", "recorded_by_name", "created_at",
                  "updated_at"]
        read_only_fields = ["employee", "created_at", "updated_at"]
        extra_kwargs = {"attachment": {"write_only": True, "required": False, "allow_null": True}}

    def get_recorded_by_name(self, obj):
        return _name(obj.recorded_by)

    def get_attachment_url(self, obj):
        try:
            return obj.attachment.url if obj.attachment else ""
        except Exception:
            return ""

    def get_is_current(self, obj):
        from django.utils import timezone
        return obj.status == "open" and (obj.expires_on is None or obj.expires_on >= timezone.localdate())

    def validate(self, attrs):
        kind = attrs.get("kind", getattr(self.instance, "kind", None))
        s_from = attrs.get("suspension_from", getattr(self.instance, "suspension_from", None))
        s_to = attrs.get("suspension_to", getattr(self.instance, "suspension_to", None))
        if kind == "suspension" and not (s_from and s_to):
            raise serializers.ValidationError({"suspension_from": "Give the suspension's first and last day."})
        if s_from and s_to and s_to < s_from:
            raise serializers.ValidationError({"suspension_to": "Ends before it starts."})
        f = attrs.get("attachment")
        if f and f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError({"attachment": "Files can be up to 10 MB."})
        return attrs
