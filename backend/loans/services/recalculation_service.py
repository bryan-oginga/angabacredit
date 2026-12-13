import logging
from django_tenants.utils import schema_context, get_tenant_model
from loans.models.loan_application import LoanApplication

logger = logging.getLogger("loans.recalculation_service")


class LoanRecalculationService:
    def run_daily(self):
        Tenant = get_tenant_model()
        tenants = Tenant.objects.exclude(schema_name="public").only("schema_name", "id")

        total_processed = 0
        total_failed = 0

        for tenant in tenants:
            try:
                processed = self._process_tenant(tenant)
                total_processed += processed
                logger.info(
                    "[Recalculation] tenant=%s loans_processed=%s",
                    tenant.schema_name, processed,
                )
            except Exception as e:
                total_failed += 1
                logger.exception(
                    "[Recalculation] Failed for tenant=%s: %s",
                    tenant.schema_name, str(e),
                )

        return {
            "total_processed": total_processed,
            "total_failed": total_failed,
            "tenants_processed": tenants.count(),
        }

    def _process_tenant(self, tenant):
        processed_count = 0

        with schema_context(tenant.schema_name):
            loans = LoanApplication.objects.filter(
                loan_status__in=["Disbursed", "Active"],
                payment_complete=False,
            )

            for loan in loans:
                try:
                    loan.recalculate_outstanding_balance()
                    loan.update_completion_status()
                    processed_count += 1
                except Exception as e:
                    logger.exception(
                        "[Recalculation] Failed: tenant=%s loan=%s error=%s",
                        tenant.schema_name, loan.application_ref, str(e),
                    )

        return processed_count