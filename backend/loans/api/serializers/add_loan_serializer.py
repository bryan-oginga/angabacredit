# loans/api/serializers/add_loan_serializer.py
import logging
from django.db import transaction
from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError

from loans.models.loan_application import LoanApplication
from loans.models.loan_gaurantor import LoanGuarantor
from members.models.member import Member
from members.models.member_gaurantor import MemberGuarantor
from tenant_accounts.models.tenant_user import TenantUser
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger(__name__)


class LoanGuarantorSerializer(serializers.ModelSerializer):
    class Meta:
        model  = LoanGuarantor
        fields = ['full_name', 'phone_number', 'alt_phone', 'email', 'national_id']


class AddLoanApplicationSerializer(serializers.ModelSerializer):
    guarantor = LoanGuarantorSerializer(write_only=True, required=False, allow_null=True)

    # Optional — if the loan officer picked a registered guarantor,
    # the frontend sends this ID so we can store the reference.
    registered_guarantor_id = serializers.IntegerField(
        required=False, allow_null=True, write_only=True
    )

    # Staff form only: an existing client stands as guarantor; their details come from their record.
    guarantor_member = serializers.IntegerField(required=False, allow_null=True, write_only=True)

    # Guarantor document uploads — optional, only present on multipart requests
    guarantor_id_document        = serializers.FileField(required=False, allow_null=True, write_only=True)
    guarantor_photo              = serializers.ImageField(required=False, allow_null=True, write_only=True)
    guarantor_secondary_document = serializers.FileField(required=False, allow_null=True, write_only=True)
    guarantor_other_document     = serializers.FileField(required=False, allow_null=True, write_only=True)

    # Officer-supplied overrides: stored on the application before approval.
    # When provided, approval/_calculate_loan_details() uses these values instead
    # of the loan product's defaults — see AddLoanApplication.jsx "Adjust Rates
    # for This Client" panel, which is where these come from. Leaving a field
    # unset (None) falls back to the product default, per-field.
    processing_fee = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True,
    )
    interest_rate = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True,
    )
    legal_fee_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True,
    )
    # This loan's own term (flexible-terms products), within the product's limits.
    term_override = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    cycle_override = serializers.CharField(required=False, allow_blank=True, max_length=20)
    # The unit of term_override when it isn't the product's (weeks → months).
    term_unit_override = serializers.CharField(required=False, allow_blank=True, max_length=10)

    # The product's custom loan fields ({key: value}) and, for secured products,
    # the collateral ({name, valuation, registration_number, …, custom_fields}) — one item, or a list of
    # them; each may name its own item type (category), else it takes the loan's product_category.
    # Both checked against the product's rules here, at application.
    custom_fields = serializers.JSONField(required=False)
    # The product's item type (TV, Laptop… — loans.LoanProductCategory) by id; required once the product has types.
    product_category = serializers.IntegerField(required=False, allow_null=True)
    # Additional charges for this loan: [{name, type: fixed|percent, value, deduct}].
    extra_fees    = serializers.JSONField(required=False)
    collateral    = serializers.JSONField(required=False, allow_null=True, write_only=True)
    # Pay a school / supplier instead of the borrower: {name, channel, account, reference, bank}.
    payee         = serializers.JSONField(required=False, allow_null=True, write_only=True)
    # One-third rule failed on a "block" product: someone who can approve loans may go ahead anyway.
    affordability_override = serializers.BooleanField(required=False, default=False, write_only=True)
    # The staff member this loan is credited to (targets, collections) — anyone on staff. Only admins, credit
    # admins and branch managers may pick one; left out, _officer_for_new_loan decides.
    assigned_officer = serializers.PrimaryKeyRelatedField(
        queryset=TenantUser.objects.filter(is_active=True).exclude(role="member"),
        required=False, allow_null=True, write_only=True,
    )

    class Meta:
        model  = LoanApplication
        fields = [
            'id',
            'applicant',
            'loan_product',
            'principal_amount',
            'interest_rate',
            'processing_fee',
            'legal_fee_rate',
            'term_override',
            'cycle_override',
            'term_unit_override',
            'extra_fees',
            'custom_fields',
            'product_category',
            'collateral',
            'payee',
            'affordability_override',
            'assigned_officer',
            'topup_of',
            'topup_payoff_mode',
            'guarantor',
            'registered_guarantor_id',
            'guarantor_member',
            'guarantor_photo',
            'guarantor_id_document',
            'guarantor_secondary_document',
            'guarantor_other_document',
        ]
        read_only_fields = (
            'id',
            'application_ref',
            'loan_status',
            'outstanding_balance',
            'loan_yield',
            'total_repayment',
            'payment_complete',
            'disbursement_date',
            'approval_date',
            'disbursement_reference',
            'disbursement_error_message',
            'loan_penalty',
            'due_date',
            'is_overdue',
        )

    # ── Validation ─────────────────────────────────────────────────────────────

    def validate_extra_fees(self, value):
        from loans.services.extra_fees import validate_extra_fees
        try:
            return validate_extra_fees(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def _check_assigned_officer(self, attrs, member):
        """Same rules as AssignLoanOfficerAPIView: who may pick, and the officer must work in the loan's branch."""
        officer = attrs.get("assigned_officer")
        if officer is None:
            attrs.pop("assigned_officer", None)
            return
        request = self.context.get("request")
        me = getattr(request, "tenant_user", None) or getattr(getattr(request, "user", None), "tenant_profile", None)
        if me is None or me.role not in ("business_admin", "credit_admin", "branch_manager"):
            attrs.pop("assigned_officer")   # a loan officer's own applications are theirs
            return
        from branch.models import Branch
        from branch.utils import MAIN_BRANCH_CODE
        main_id = Branch.objects.filter(code=MAIN_BRANCH_CODE).values_list("pk", flat=True).first()
        loan_branch = member.branch_id or main_id
        if loan_branch and (officer.branch_id or main_id) != loan_branch:
            raise serializers.ValidationError({"assigned_officer": "That staff member is not in this client's branch."})

    def validate(self, attrs):
        applicant    = attrs.get('applicant')
        loan_product = attrs.get('loan_product')
        principal    = attrs.get('principal_amount')

        for field in ('interest_rate', 'legal_fee_rate', 'processing_fee'):
            value = attrs.get(field)
            if value is not None and value < 0:
                raise serializers.ValidationError({field: "Cannot be negative."})

        if not applicant:
            raise serializers.ValidationError({"applicant": "Applicant is required."})

        member = applicant if isinstance(applicant, Member) else Member.objects.get(pk=applicant)
        self._check_assigned_officer(attrs, member)

        if member.do_not_lend:
            reason = f" {member.do_not_lend_reason}" if member.do_not_lend_reason else ""
            raise serializers.ValidationError({"applicant": f"This client is marked Do not lend.{reason}"})

        if not member.is_activated:
            raise serializers.ValidationError({"applicant": "This member is not activated."})

        if member.credit_score is None:
            raise serializers.ValidationError({"applicant": "Client has no credit score on file."})

        if principal is None or principal <= 0:
            raise serializers.ValidationError({"principal_amount": "Principal must be greater than zero."})

        # A top-up of the client's running loan (loans.services.topup_service).
        if self.instance is not None:
            # Set when it's created, by someone allowed to top up — an edit can't change it.
            attrs.pop('topup_of', None)
            attrs.pop('topup_payoff_mode', None)
        topup_of = attrs.get('topup_of')
        if topup_of is not None:
            from loans.services import topup_service
            request = self.context.get("request")
            me = getattr(request, "tenant_user", None) or getattr(getattr(request, "user", None), "tenant_profile", None)
            # Needs its own permission, on top of creating applications.
            if request is not None and (me is None or not me.has_module_perm("loans", "topup")):
                raise serializers.ValidationError({"topup_of": "You don't have permission to top up loans."})
            try:
                topup_service.validate_application(topup_of, member, principal, created_by=me,
                                                   mode=attrs.get('topup_payoff_mode') or topup_service.PRINCIPAL)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(exc.message_dict)
            # Same terms as the loan it replaces unless the officer set their own
            # (on the same product — another product's limits may not fit them).
            if loan_product is not None and topup_of.loan_product_id == loan_product.id:
                # A migrated loan's rate is the old system's whole-loan figure, not this product's.
                if (attrs.get('interest_rate') is None and topup_of.interest_rate is not None
                        and not topup_of.imported_from):
                    attrs['interest_rate'] = topup_of.interest_rate
                if attrs.get('term_override') is None and not attrs.get('cycle_override'):
                    attrs['term_override'] = topup_of.term_override
                    attrs['cycle_override'] = topup_of.cycle_override or ""
                    attrs['term_unit_override'] = topup_of.term_unit_override or ""

        from group_lending.services import loan_errors
        group_errors = loan_errors(member, principal)
        if group_errors:
            raise serializers.ValidationError(group_errors)

        if member.loan_limit and principal > member.loan_limit:
            raise serializers.ValidationError({
                "principal_amount": (
                    f"Requested {_cur()} {principal:,.0f} exceeds loan limit of {_cur()} {member.loan_limit:,.0f}."
                )
            })

        if loan_product:
            if member.credit_score < loan_product.minimum_credit_score:
                raise serializers.ValidationError({
                    "applicant": (
                        f"Credit score too low ({member.credit_score}/100). "
                        f"Minimum for {loan_product.name} is {loan_product.minimum_credit_score}."
                    )
                })
            if principal < loan_product.min_amount:
                raise serializers.ValidationError({
                    "principal_amount": (
                        f"Amount {_cur()} {principal:,.0f} is below product minimum of {_cur()} {loan_product.min_amount:,.0f}."
                    )
                })
            if principal > loan_product.max_amount:
                raise serializers.ValidationError({
                    "principal_amount": (
                        f"Amount {_cur()} {principal:,.0f} exceeds product maximum of {_cur()} {loan_product.max_amount:,.0f}."
                    )
                })
            # Per-loan rate / term must sit inside the product's limits.
            # A unit only means something with a term; the product's own unit is stored as blank.
            if 'term_override' in attrs or 'term_unit_override' in attrs:
                unit = (attrs.get('term_unit_override') or "").strip().lower()
                if not attrs.get('term_override') or unit == loan_product.term_unit:
                    unit = ""
                attrs['term_unit_override'] = unit
            limit_errors = loan_product.per_loan_errors(
                rate=attrs.get('interest_rate'), term=attrs.get('term_override'),
                cycle=attrs.get('cycle_override') or None, unit=attrs.get('term_unit_override') or None,
            )
            if limit_errors:
                raise serializers.ValidationError(limit_errors)
            # Only fall back to the product default when the officer didn't supply
            # their own rate — LoanApplication.save() also does this fallback, but
            # setting it explicitly here keeps attrs consistent for anything that
            # reads attrs before save() runs.
            # (An edit that doesn't send a rate keeps the loan's own.)
            keeps_rate = (self.instance is not None and 'interest_rate' not in attrs
                          and self.instance.loan_product_id == loan_product.id)
            if attrs.get('interest_rate') is None and not keeps_rate:
                attrs['interest_rate'] = loan_product.interest_rate

            self._check_custom_fields_and_collateral(attrs, loan_product)

        self._take_guarantor(attrs, member)
        return attrs

    def _take_guarantor(self, attrs, applicant):
        """Moves the guarantor out of attrs into self._guarantor (LoanGuarantor values, or None)."""
        from loans.services import guarantor_rules as rules

        sent = "guarantor" in attrs or "guarantor_member" in attrs
        values = {k: v for k, v in (attrs.pop("guarantor", None) or {}).items()}
        registered_id = attrs.pop("registered_guarantor_id", None)
        member_id = attrs.pop("guarantor_member", None)
        files = {}
        for field in ("id_document", "secondary_document", "other_document", "photo"):
            f = attrs.pop(f"guarantor_{field}", None)
            if f:
                files[field] = f
        staff_form = bool(self.context.get("staff_form"))
        existing = rules.loan_guarantor(self.instance) if self.instance is not None else None

        links = {}
        if member_id and staff_form:
            links["member"] = person = self._guarantor_client(member_id, applicant, existing)
            values = {
                "full_name": person.full_name[:100], "phone_number": (person.phone_number or "")[:15],
                "email": person.email or None, "national_id": person.id_number or "",
                "alt_phone": values.get("alt_phone") or person.alt_phone or "",
            }
        elif registered_id:
            registered = MemberGuarantor.objects.filter(pk=registered_id, member=applicant).first()
            if registered is not None:
                links["member_guarantor"] = registered
            else:
                logger.warning("[AddLoan] registered_guarantor_id=%s is not a guarantor of member %s",
                               registered_id, applicant.pk)

        has_person = bool(links) or any(values.get(f) for f in ("full_name", "phone_number", "national_id"))
        self._guarantor = {**values, **links, **files} if has_person or files else None
        # An edit that says nothing about the guarantor leaves it alone.
        self._guarantor_sent = sent or bool(links) or bool(files)
        self._guarantor_existing = existing
        if not staff_form or (self.instance is not None and not self._guarantor_sent):
            return

        if not has_person:
            if existing is not None and files:
                return      # more papers for the guarantor already there
            if "guarantor" in rules.required_keys() and not rules.group_guarantees(applicant):
                raise serializers.ValidationError({"guarantor": "Add a guarantor. Every loan needs one."})
            return
        keep = existing if existing is not None and self._same_guarantor(existing) else None
        lacking = rules.missing(self._guarantor, keep)
        if lacking:
            raise serializers.ValidationError({"guarantor": f"Still needed for the guarantor: {', '.join(lacking)}."})
        if keep is None:
            blocked = rules.open_loan_block(self._guarantor, applicant)
            if blocked:
                raise serializers.ValidationError({"guarantor": blocked})

    def _guarantor_client(self, member_id, applicant, existing):
        if member_id == applicant.pk:
            raise serializers.ValidationError({"guarantor_member": "Clients can't guarantee their own loan."})
        if existing is not None and existing.member_id == member_id:
            return existing.member
        from members.api.views.secure_document import _scoped_members
        person = _scoped_members(self.context["request"]).select_related("tenant_user").filter(pk=member_id).first()
        if person is None:
            raise serializers.ValidationError({"guarantor_member": "That client wasn't found."})
        return person

    def _same_guarantor(self, existing):
        """The edit is about the person already on the loan, so their uploads stay."""
        g = self._guarantor
        ids = lambda key: getattr(g.get(key), "pk", None)
        if ids("member") != existing.member_id or ids("member_guarantor") != existing.member_guarantor_id:
            return False
        norm = lambda v: " ".join((v or "").lower().split())
        return (norm(g.get("full_name")) == norm(existing.full_name)
                or norm(g.get("national_id")) == norm(existing.national_id) != "")

    def _check_custom_fields_and_collateral(self, attrs, product):
        from loans.services.custom_fields import (
            check_collateral, clean_values, definitions, repeated_in_application, resolve_category)

        loan = self.instance
        if loan is not None and "product_category" not in (self.initial_data or {}):
            # An edit that doesn't touch the type keeps it (older loans may have none).
            category = loan.product_category if loan.loan_product_id == product.id else None
            error = None if category is not None or loan.loan_product_id == product.id else \
                resolve_category(product, None)[1]
        else:
            category, error = resolve_category(product, attrs.get("product_category"))
        if error:
            raise serializers.ValidationError({"product_category": error})
        attrs["product_category"] = category
        if loan is not None:
            attrs.setdefault("custom_fields", loan.custom_fields or {})
        cleaned, errors = clean_values("loan", attrs.get("custom_fields") or {}, definitions("loan", product, None, category))
        if errors:
            raise serializers.ValidationError({"custom_fields": errors})
        attrs["custom_fields"] = cleaned

        sent = attrs.get("collateral") or None
        items = sent if isinstance(sent, list) else [sent] if sent else []
        if len(items) > 20 or not all(isinstance(c, dict) for c in items):
            raise serializers.ValidationError({"collateral": "Send up to 20 collateral items."})
        # A category only counts once checked against the product, below.
        items = [{**c, "category": c.get("category") if product.collateral_type else None} for c in items]
        if product.collateral_type:
            already = loan is not None and (loan.loan_product_id == product.id or loan.collateral.exists())
            if not items and product.collateral_required and not already:
                raise serializers.ValidationError(
                    {"collateral": f"{product.name} needs its collateral details before you can apply."})
            checked, errors = [], []
            for c in items:
                own, problem = resolve_category(product, c["category"]) if c["category"] else (category, None)
                custom, item_errors = check_collateral(c, product.collateral_type, product, category=own)
                if problem:
                    item_errors["category"] = problem
                checked.append({**c, "custom_fields": custom,
                                "category": own.pk if own else None})
                errors.append(item_errors)
            for i, repeated in repeated_in_application(checked, product.collateral_type, product).items():
                errors[i] = {**repeated, **errors[i]}
            if any(errors):
                # In the shape it was sent: one item's errors, or a list matching the items.
                raise serializers.ValidationError({"collateral": errors if isinstance(sent, list) else errors[0]})
            items = checked
        attrs["collateral"] = items
        self._check_collateral_limit(attrs, product, items)

        if loan is None or "payee" in attrs:
            from loans.services.payee import clean_payee
            try:
                attrs.update(clean_payee(attrs.pop("payee", None), product))
            except ValueError as exc:
                raise serializers.ValidationError({"payee": str(exc)})

        self._check_checkoff(attrs, product)

    def _check_collateral_limit(self, attrs, product, items):
        """Lend no more than the collateral allows: each item's second-hand value x its type's
        lending % (Settings → Collateral Types). Only when the type has a lending % and every item
        has a value; otherwise there's nothing to check against."""
        from decimal import Decimal, InvalidOperation
        from loans.models import CollateralType
        principal = attrs.get("principal_amount")
        if not items or principal is None:
            return
        pcts = CollateralType.percentages()
        limit = Decimal(0)
        for item in items:
            kind = item.get("type") or product.collateral_type
            lending_pct = (pcts.get(kind) or (None, None))[1]
            try:
                value = Decimal(str(item.get("valuation")))
            except (InvalidOperation, TypeError, ValueError):
                return
            if lending_pct is None or value <= 0:
                return
            limit += value * Decimal(lending_pct) / 100
        limit = limit.quantize(Decimal("0.01"))
        if principal > limit:
            raise serializers.ValidationError({"principal_amount": (
                f"The collateral allows up to {_cur()} {limit:,.0f} "
                f"(second-hand value x the lending % for its type). Lower the amount or add collateral.")})

    def _check_checkoff(self, attrs, product):
        """Payslip / check-off products: the client's employer, and the one-third rule."""
        override = attrs.pop("affordability_override", False)
        member = attrs["applicant"]
        if product.checkoff and member.employer_id is None:
            raise serializers.ValidationError({"applicant": (
                f"{product.name} is repaid by check-off — link {member.full_name} to their employer first "
                "(client page → Employer).")})
        if product.affordability_check not in ("warn", "block"):
            return
        from loans.services.checkoff import affordability
        ok, message = affordability(product, attrs["principal_amount"], attrs.get("interest_rate"),
                                    attrs.get("term_override"), attrs.get("custom_fields") or {}, member,
                                    cycle=attrs.get("cycle_override") or "",
                                    unit=attrs.get("term_unit_override") or "")
        if ok:
            return
        request = self.context.get("request")
        me = getattr(getattr(request, "user", None), "tenant_profile", None)
        can_override = me is not None and me.has_module_perm("loans", "approve")
        if product.affordability_check == "block" and not (override and can_override):
            raise serializers.ValidationError({"affordability": message + (
                " Someone who can approve loans may override this." if not can_override else
                " Tick 'Override affordability' to go ahead anyway.")})
        # warn, or an approved override: go ahead, flagged for a second look.
        attrs["needs_review"] = True
        self._affordability_note = message

    # ── Creation ───────────────────────────────────────────────────────────────

    @transaction.atomic
    def create(self, validated_data):
        collateral = validated_data.pop("collateral", None)
        product = validated_data.get("loan_product")
        if product is not None:
            # Amounts shown on the application straight away; recomputed at approval.
            # Includes the client's registration fee when they pay it through this loan.
            draft = LoanApplication(loan_product=product, term_override=validated_data.get("term_override"),
                                    cycle_override=validated_data.get("cycle_override") or "",
                                    term_unit_override=validated_data.get("term_unit_override") or "",
                                    applicant=validated_data.get("applicant"))
            validated_data["extra_fees"] = _priced_fees(
                draft, validated_data.get("extra_fees"), validated_data["principal_amount"])

        if validated_data.get("assigned_officer") is None:
            validated_data["assigned_officer"] = _officer_for_new_loan(self.context.get("request"),
                                                                       validated_data.get("applicant"))

        try:
            loan_app = LoanApplication.objects.create(**validated_data)
            from group_lending.services import on_loan_created
            on_loan_created(loan_app)
            # Bell + phone alert to whoever can approve it (staff form, client portal, partner API).
            if loan_app.loan_status == LoanApplication.LoanStatus.PENDING:
                from loans.services.loan_notifications import notify_new_application
                request = self.context.get("request")
                creator = getattr(request, "tenant_user", None) or getattr(getattr(request, "user", None), "tenant_profile", None)
                notify_new_application(loan_app, created_by=creator,
                                       source="online" if creator is not None and creator.role == "member" else "")
            if collateral:
                from loans.api.views.loan_records import create_collateral
                for item in collateral:
                    create_collateral(loan_app, item)
            if getattr(self, "_affordability_note", None):
                from loans.models import LoanAuditLog
                request = self.context.get("request")
                LoanAuditLog.record(loan=loan_app, event_type=LoanAuditLog.EventType.FLAGGED_FOR_REVIEW,
                                    description=f"Affordability: {self._affordability_note}",
                                    performed_by=getattr(getattr(request, "user", None), "email", ""))

            if self._guarantor:
                LoanGuarantor.objects.create(loan_application=loan_app, **self._guarantor)

            return loan_app

        except DjangoValidationError as e:
            raise DRFValidationError(
                e.message_dict if hasattr(e, "message_dict") else {"detail": str(e)}
            )

    @transaction.atomic
    def update(self, instance, validated_data):
        collateral = validated_data.pop("collateral", None)
        loan = super().update(instance, validated_data)
        if {"extra_fees", "principal_amount", "loan_product", "term_override", "cycle_override",
                "term_unit_override"} & set(validated_data):
            # Same pricing as a new application; recomputed at approval.
            loan.extra_fees = _priced_fees(loan, loan.extra_fees, loan.principal_amount)
            loan.save(update_fields=["extra_fees"])
        if collateral:
            from loans.api.views.loan_records import create_collateral
            for item in collateral:
                create_collateral(loan, item)

        existing = self._guarantor_existing
        if self._guarantor_sent:
            files_only = self._guarantor and set(self._guarantor) <= {
                "id_document", "secondary_document", "other_document", "photo"}
            if existing is not None and self._guarantor and (files_only or self._same_guarantor(existing)):
                for field, value in self._guarantor.items():
                    setattr(existing, field, value)
                existing.save()
            else:
                if existing is not None:
                    existing.delete()
                if self._guarantor:
                    LoanGuarantor.objects.create(loan_application=loan, **self._guarantor)
        return loan


def _priced_fees(loan, fees, principal):
    """The loan's own charges plus the product's and any registration fee, with their amounts."""
    from loans.services.extra_fees import priced
    from loans.services.product_charges import with_product_charges
    from members.services.registration_fee import with_registration_fee
    product = loan.loan_product
    return priced(with_registration_fee(with_product_charges(fees, loan.terms_product()), loan), principal,
                  product.disbursement_type == product.DisbursementType.NET)[0]


def _officer_for_new_loan(request, applicant):
    """
    The staff member a new application is credited to (targets, collections,
    who sees it). Whoever fills it in gets it — loan officer, agent, any field
    staff — except admins and branch managers, who are entering it for someone
    else; then it's the client's account manager. None = unassigned.
    """
    creator = getattr(request, "tenant_user", None) or getattr(getattr(request, "user", None), "tenant_profile", None)
    if (creator is not None and creator.is_active
            and creator.role not in ("member", "business_admin", "credit_admin", "branch_manager")):
        return creator
    manager = getattr(applicant, "account_manager", None)
    if manager is not None and manager.is_active and manager.role != "member":
        return manager
    return None
