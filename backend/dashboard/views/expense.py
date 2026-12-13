from django.views.generic import ListView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from expenses.models import Expense, ExpenseCategory
from django.db.models import Sum, Count

class ExpenseListView(LoginRequiredMixin, ListView):
    model = Expense
    template_name = "expenses/expense_list.html"
    context_object_name = "expenses"

    def get_queryset(self):
        return Expense.objects.filter(approved=True)


class AddExpenseView(LoginRequiredMixin, TemplateView):
    template_name = "expenses/add_expense.html"
    # Form handling logic would go here
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = ExpenseCategory.objects.all()
        return context
    
