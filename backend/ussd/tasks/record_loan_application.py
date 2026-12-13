from celery import shared_task
from django.db import transaction
from django_tenants.utils import schema_context
from decimal import Decimal

from members.models.member import Member
from loans.models.loan_product import LoanProduct
from loans.models.loan_application import LoanApplication
from ussd.utils.application_utils import update_member_loan_limit

@shared_task
def record_loanapplication_task(applicant_id, loan_product_id, principal_amount, schema_name="public"):
    """
    Safely records a new loan application in the correct tenant schema.
    """
    from ussd.utils.application_utils import update_member_loan_limit  # import inside to avoid cross-schema issues
    
    with schema_context(schema_name):  # ✅ make sure we’re in the right tenant
        with transaction.atomic():
            applicant = Member.objects.select_for_update().get(id=applicant_id)
            if applicant.do_not_lend:
                return None
            loan_product = LoanProduct.objects.get(id=loan_product_id)

            loan_application = LoanApplication.objects.create(
                applicant=applicant,
                loan_product=loan_product,
                principal_amount=Decimal(principal_amount),
                interest_rate=loan_product.interest_rate,
            )

            from loans.services.loan_notifications import notify_new_application
            notify_new_application(loan_application, source="USSD")

            # ✅ Update loan limit in DB
            update_member_loan_limit(applicant)
            applicant.refresh_from_db()  # 🔑 ensure we get the latest state after update

            return loan_application.id
