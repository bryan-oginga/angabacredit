import logging
from decimal import Decimal
from django.db import transaction
from django.db.models import F, Q
from django_tenants.utils import schema_context, get_tenant_model
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.models.loan_audit_log import LoanAuditLog
from notifications.services.dispatcher import NotificationDispatcher
from settings.utils import tenant_localdate
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.penalties")


class PenaltyService:
    # Set per tenant in _process_tenant from Settings → Financial.
    penalty_rate, penalty_kind = Decimal("5.00"), "percent"

    def run_daily(self):
        Tenant = get_tenant_model()
        tenants = Tenant.objects.exclude(schema_name="public").filter(
            status__in=["active", "suspended"]
        ).only("schema_name", "id")

        total_applied = 0
        total_failed = 0

        for tenant in tenants:
            try:
                applied = self._process_tenant(tenant)
                total_applied += applied
                logger.info(
                    "[Penalties] tenant=%s penalties_applied=%s",
                    tenant.schema_name, applied,
                )
            except Exception as e:
                total_failed += 1
                logger.exception(
                    "[Penalties] Failed for tenant=%s: %s",
                    tenant.schema_name, str(e),
                )

        return {
            "total_applied": total_applied,
            "total_failed": total_failed,
            "tenants_processed": tenants.count(),
        }

    def _process_tenant(self, tenant):
        applied_count = 0

        with schema_context(tenant.schema_name):
            # tenant_localdate() must be computed here, inside schema_context —
            # it reads this tenant's own LocalizationSettings.timezone, and a
            # tenant east of UTC can otherwise get "today" a few hours stale
            # (timezone.now().date() is always the UTC calendar day) right
            # around their local midnight, delaying penalties by a day.
            today = tenant_localdate()

            # ── Check tenant overdue strategy ──────────────────────────
            org_strategy = "penalty"
            try:
                from settings.models.governance_settings import GovernanceSettings
                governance = GovernanceSettings.objects.get(id=1)
                org_strategy = governance.overdue_strategy
            except GovernanceSettings.DoesNotExist:
                pass  # no config = default behaviour (apply penalty)

            if org_strategy == "rollover":
                logger.info(
                    "[Penalties] tenant=%s strategy=rollover — skipping penalties "
                    "(staff handle restructuring via Arrears)",
                    tenant.schema_name,
                )
                return 0

            # ── Read grace period from FinancialSettings ───────────────
            # grace_period_enabled is a master off-switch — when off, the
            # overdue strategy applies immediately after the due date (0-day
            # grace) regardless of whatever penalty_grace_period_days is set to.
            try:
                from settings.models.financial_settings import FinancialSettings
                financial = FinancialSettings.objects.get(id=1)
                grace_days = int(financial.penalty_grace_period_days or 3) if financial.grace_period_enabled else 0
                self.penalty_rate = financial.late_payment_penalty_rate
                self.penalty_kind = financial.late_payment_penalty_type
            except FinancialSettings.DoesNotExist:
                grace_days = 3
                self.penalty_rate, self.penalty_kind = Decimal("5.00"), "percent"

            schedules = self._get_overdue_schedules(today, grace_days)

            logger.info(
                "[Penalties] tenant=%s overdue_schedules=%s strategy=%s",
                tenant.schema_name, schedules.count(), org_strategy,
            )

            from loans.services.maturity_service import effective_action
            for schedule in schedules:
                # Monthly-rollover loans carry their own once-per-period penalty (cycle_service).
                if effective_action(schedule.loan) in ("cycle", "cycle_carry"):
                    continue
                strategy = self._resolve_strategy(org_strategy, schedule)

                if strategy == "penalty":
                    if self._apply_penalty(schedule, today, tenant.schema_name):
                        applied_count += 1
                elif strategy == "manual_review":
                    self._flag_for_review(schedule, tenant.schema_name)
                # strategy == "rollover" → no automatic action here;
                # staff restructure these via Arrears, same as the org-wide
                # rollover strategy.

            # Products with their own penalty rules (excluded from the query above).
            from loans.services.penalty_rules import apply_penalty_rules
            applied_count += apply_penalty_rules(
                today,
                strategy_for=lambda loan: (org_strategy if org_strategy != "per_member"
                                           else getattr(loan.applicant, "overdue_strategy", None) or "manual_review"),
            )

        return applied_count

    def _resolve_strategy(self, org_strategy, schedule):
        """
        Resolve the effective overdue-handling strategy for a single schedule.

        "penalty"/"rollover" at the org level apply uniformly to every loan.
        "per_member" delegates to Member.overdue_strategy — a member with no
        override (null) resolves to "manual_review" so staff decide case by
        case rather than the system silently picking an action for them.
        """
        if org_strategy != "per_member":
            return org_strategy

        member_strategy = getattr(schedule.loan.applicant, "overdue_strategy", None)
        return member_strategy or "manual_review"

    def _flag_for_review(self, schedule, tenant_schema):
        """
        Mark an overdue loan as needing manual staff attention because the
        organization delegates overdue handling per-member and this member
        has no strategy override configured.
        """
        loan = schedule.loan

        if loan.needs_review:
            return False  # already flagged — don't re-notify every run

        loan.needs_review = True
        loan.save(update_fields=["needs_review"])

        days_overdue = (tenant_localdate() - schedule.due_date).days

        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.FLAGGED_FOR_REVIEW,
            description=(
                f"Loan flagged for manual review — installment "
                f"#{schedule.installment_number} is {days_overdue} days overdue "
                f"and the member has no overdue strategy override "
                f"(organization governance is set to per-member resolution)."
            ),
            metadata={
                "installment_number": schedule.installment_number,
                "due_date": str(schedule.due_date),
                "days_overdue": days_overdue,
            },
        )

        logger.info(
            "[Penalties] Flagged for review | tenant=%s | loan=%s | days_overdue=%s",
            tenant_schema, loan.id, days_overdue,
        )

        self._notify_admins_review_needed(loan, schedule, tenant_schema)
        return True

    def _notify_admins_review_needed(self, loan, schedule, tenant_schema):
        from tenant_accounts.models.tenant_user import TenantUser
        from notifications.models.in_app import InAppNotification
        from notifications.services.push_service import push_notification

        admins = TenantUser.objects.filter(role="business_admin", is_active=True)
        if not admins.exists():
            return

        member_name = loan.applicant.full_name if loan.applicant else "A member"
        title = "Loan flagged for manual review"
        message = (
            f"{member_name}'s loan {loan.application_ref} is overdue with no "
            f"overdue strategy set on their profile — review it in Arrears."
        )
        data = {
            "loan_id": loan.id,
            "application_ref": loan.application_ref,
            "member_id": loan.applicant_id,
            "schedule_id": schedule.id,
        }

        for admin in admins:
            try:
                push_notification(
                    event_type=InAppNotification.EventType.LOAN_OVERDUE,
                    user_id=admin.user_id,
                    title=title,
                    message=message,
                    data=data,
                    priority="high",
                    schema_name=tenant_schema,
                )
            except Exception:
                logger.exception(
                    "[Penalties] Failed to notify admin user_id=%s about loan=%s",
                    admin.user_id, loan.id,
                )

    def _get_overdue_schedules(self, today, grace_days=3):
        from datetime import timedelta
        cutoff_date = today - timedelta(days=grace_days)

        return LoanRepaymentSchedule.objects.select_related(
            "loan",
            "loan__applicant",
            "loan__applicant__tenant_user",
        ).filter(
            is_paid=False,
            due_date__lt=cutoff_date,
            penalty_amount=0,
            # Migrated fee / penalty / settlement rows aren't installments.
            row_type=LoanRepaymentSchedule.RowType.INSTALLMENT,
            # Only penalise loans that are still live — CLOSED and REJECTED are excluded.
            # Rolled-over loans are set to CLOSED by LoanRolloverService, so they are
            # already excluded by this status filter.
            loan__loan_status__in=["Approved", "Disbursed", "Active"],
            # Honour the per-loan penalty waiver flag
            loan__penalty_waived=False,
        ).filter(
            # Bulk-imported loans: installments already overdue when imported
            # were penalised (or not) by the source system — don't stack ours on top.
            Q(loan__imported_on__isnull=True) | Q(due_date__gte=F("loan__imported_on")),
        ).exclude(
            # Products with their own penalty rules are charged by loans.services.penalty_rules.
            loan__loan_product__penalty_rules__is_active=True,
        ).order_by("due_date", "loan__id")

    def _apply_penalty(self, schedule, today, tenant_schema):
        try:
            with transaction.atomic():
                # Re-fetch the schedule row with a row-level lock and fresh DB state.
                # select_for_update(of=("self",)) locks only the schedule row, not the
                # joined loan row, to avoid a deadlock with the rollover service which
                # also locks schedule rows via select_for_update.
                #
                # This re-fetch is essential for the concurrent-rollover race: if
                # LoanRolloverService holds locks on these schedule rows, we block here
                # until the rollover commits. After it commits the re-checks below will
                # see is_paid=True or loan_status=CLOSED and bail out cleanly.
                try:
                    schedule = (
                        LoanRepaymentSchedule.objects
                        .select_for_update(of=("self",))
                        .select_related(
                            "loan",
                            "loan__applicant",
                            "loan__applicant__tenant_user",
                        )
                        .get(pk=schedule.pk)
                    )
                except LoanRepaymentSchedule.DoesNotExist:
                    return False

                # Re-check all conditions against the latest committed DB state.
                # The initial _get_overdue_schedules() query may have returned stale
                # rows if a rollover committed between that query and here.
                if schedule.is_paid:
                    return False
                if schedule.loan.loan_status not in ["Approved", "Disbursed", "Active"]:
                    return False
                if schedule.penalty_amount > 0:
                    return False
                if schedule.loan.penalty_waived:
                    return False

                # Extra guard: skip if the loan was rolled over (has a LoanRollover
                # record pointing at it as the original). The status filter above
                # already excludes CLOSED loans, but an explicit check makes the
                # intent clear and protects against edge cases.
                from loans.models.loan_rollover import LoanRollover
                if LoanRollover.objects.filter(original_loan=schedule.loan).exists():
                    logger.debug(
                        "[Penalties] Skipping rolled-over loan=%s", schedule.loan.id
                    )
                    return False

                # In duplum: no room left under the product's cap, no penalty.
                from decimal import Decimal
                from loans.services import in_duplum
                room = in_duplum.room(schedule.loan, today)
                if room is not None and room <= 0:
                    return False

                penalty = schedule.apply_penalty(self.penalty_rate, self.penalty_kind)

                if penalty <= 0:
                    return False
                if room is not None and penalty > room:
                    penalty = room.quantize(Decimal("0.01"))
                    schedule.penalty_amount = penalty
                    schedule.save(update_fields=["penalty_amount"])

                # Keep loan-level penalty total and outstanding balance in sync.
                schedule.loan.apply_penalty(penalty)

                LoanAuditLog.record(
                    loan=schedule.loan,
                    event_type=LoanAuditLog.EventType.PENALTY_APPLIED,
                    description=(
                        f"Penalty of {_cur()} {penalty} applied to installment "
                        f"#{schedule.installment_number} "
                        f"(due {schedule.due_date}, "
                        f"{(today - schedule.due_date).days} days overdue)."
                    ),
                    amount=penalty,
                    metadata={
                        "installment_number": schedule.installment_number,
                        "due_date": str(schedule.due_date),
                        "days_overdue": (today - schedule.due_date).days,
                    },
                )

                logger.info(
                    "[Penalty] Applied %s | tenant=%s | loan=%s | installment=%s | days_overdue=%s",
                    penalty, tenant_schema, schedule.loan.id,
                    schedule.installment_number,
                    (today - schedule.due_date).days,
                )

            # Notification is outside the atomic block so a send failure never
            # rolls back the penalty that was already committed.
            self._send_notification(schedule, penalty, tenant_schema)
            return True

        except Exception as e:
            logger.exception(
                "[Penalties] Failed applying penalty: tenant=%s, schedule_id=%s, loan_id=%s, error=%s",
                tenant_schema, schedule.id, schedule.loan.id, str(e),
            )
            return False

    def _send_notification(self, schedule, penalty_amount, tenant_schema):
        member = schedule.loan.applicant
        tenant_user = getattr(member, "tenant_user", None) if member else None

        if not tenant_user or (not getattr(tenant_user, "email", None) and not getattr(tenant_user, "phone_number", None)):
            logger.warning(
                "[Penalties] Missing contact info for schedule_id=%s — skipping notification",
                schedule.id,
            )
            return

        days_overdue = (tenant_localdate() - schedule.due_date).days

        context = {
            "member_name":    tenant_user.first_name or "Client",
            "loan_ref":       schedule.loan.application_ref,
            "installment":    schedule.installment_number,
            "original_amount": float(schedule.principal_due + schedule.interest_due)
                if hasattr(schedule, "principal_due") else float(schedule.amount_due),
            "penalty_amount": float(penalty_amount),
            "balance":        float(schedule.loan.outstanding_balance),
            "days_overdue":   days_overdue,
            "due_date":       schedule.due_date.strftime("%B %d, %Y"),
        }

        recipient = {
            "email":        getattr(tenant_user, "email", None),
            "phone_number": getattr(tenant_user, "phone_number", None),
            "name":         tenant_user.first_name or "Client",
        }

        try:
            NotificationDispatcher().trigger(
                event="loan_penalty_applied",
                recipient=recipient,
                context=context,
            )
            logger.info(
                "[Penalties] Notification sent: tenant=%s, loan=%s",
                tenant_schema, schedule.loan.id,
            )
        except Exception:
            logger.exception(
                "[Penalties] Failed to send penalty notification for loan=%s",
                schedule.loan.application_ref,
            )
