from rest_framework import serializers

from expenses.models import Expense, ExpenseCategory


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "name", "description"]


class ExpenseSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = Expense
        fields = [
            "id", "category", "category_name", "amount", "description",
            "incurred_on", "receipt", "approved", "recorded_by",
            "approved_by", "approved_at", "created_at", "branch", "branch_name",
        ]
        read_only_fields = ["approved", "recorded_by", "approved_by", "approved_at", "created_at"]


class RecordExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = ["category", "amount", "description", "incurred_on", "receipt", "branch"]
        extra_kwargs = {"branch": {"required": False}}
