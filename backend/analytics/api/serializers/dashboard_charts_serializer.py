from rest_framework import serializers


class LoanSummaryChartSerializer(serializers.Serializer):
    month = serializers.CharField()
    disbursed = serializers.DecimalField(max_digits=18, decimal_places=2)
    collected = serializers.DecimalField(max_digits=18, decimal_places=2)


class MemberSummaryChartSerializer(serializers.Serializer):
    month = serializers.CharField()
    new_members = serializers.IntegerField()
    active_members = serializers.IntegerField()


class DashboardChartsSerializer(serializers.Serializer):
    loan_summary = LoanSummaryChartSerializer(many=True)
    member_summary = MemberSummaryChartSerializer(many=True)
    total_members = serializers.IntegerField()