from django.urls import path
from expenses.api.views.expense_views import (
    ExpenseCategoryListCreateView, ExpenseListCreateView, ExpenseApproveView,
    ExpenseDefaultBranchView, ExpenseDetailView, ExpenseStatsView,
)

from expenses.api.views.other_income_views import (
    IncomeCategoryListCreateView, OtherIncomeDetailView, OtherIncomeListCreateView, OtherIncomeStatsView,
)

urlpatterns = [
    path("income-categories/", IncomeCategoryListCreateView.as_view(), name="income-categories"),
    path("other-income/", OtherIncomeListCreateView.as_view(), name="other-income"),
    path("other-income/stats/", OtherIncomeStatsView.as_view(), name="other-income-stats"),
    path("other-income/<int:id>/", OtherIncomeDetailView.as_view(), name="other-income-detail"),
    path("categories/", ExpenseCategoryListCreateView.as_view(), name="expense-categories"),
    path("expenses/", ExpenseListCreateView.as_view(), name="expenses"),
    path("expenses/stats/", ExpenseStatsView.as_view(), name="expense-stats"),
    path("expenses/default-branch/", ExpenseDefaultBranchView.as_view(), name="expense-default-branch"),
    path("expenses/<int:id>/approve/", ExpenseApproveView.as_view(), name="expense-approve"),
    path("expenses/<int:id>/", ExpenseDetailView.as_view(), name="expense-detail"),
]
