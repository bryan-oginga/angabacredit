from finance.models.b2c_transactions import MpesaB2CTransaction
import logging
from finance.models.c2b_transactions import MpesaC2BTransaction as MpesaTransaction
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.views.generic import TemplateView

logger = logging.getLogger(__name__)

def get_all_transactions():
    try:
        transactions = MpesaTransaction.objects.all().order_by('-created_at')
        return transactions
    except Exception as e:
        logger.error(f"Error fetching all transactions: {e}")
        return []

def get_disbursed_transactions():
    try:
        transactions = MpesaB2CTransaction.objects.filter(status='disbursed').order_by('-created_at')
        return transactions
    except Exception as e:
        logger.error(f"Error fetching disbursed transactions: {e}")
        return []
    
def get_repayment_transactions():
    try:
        transactions = MpesaB2CTransaction.objects.filter(status='repaid').order_by('-created_at')
        return transactions
    except Exception as e:
        logger.error(f"Error fetching repayment transactions: {e}")
        return []   
    


class AllTransactionsView(LoginRequiredMixin, TemplateView):
    template_name = "tenants/all_transactions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["transactions"] = get_all_transactions()
        return context

class DisbursedTransactionsView(LoginRequiredMixin, TemplateView):
    template_name = "tenants/disbursed_transactions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["transactions"] = get_disbursed_transactions()
        return context
    
class RepaymentTransactionsView(LoginRequiredMixin, TemplateView):
    template_name = "tenants/repayment_transactions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["transactions"] = get_repayment_transactions()
        return context