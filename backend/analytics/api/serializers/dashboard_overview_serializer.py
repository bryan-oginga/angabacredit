from rest_framework import serializers

class DashboardOverviewSerializer(serializers.Serializer):
    today               = serializers.DateField()   # the organisation's own date, for the cards' links
    members_count       = serializers.IntegerField()
    total_disbursed     = serializers.DecimalField(max_digits=18, decimal_places=2)
    total_repaid        = serializers.DecimalField(max_digits=18, decimal_places=2)
    outstanding_balance = serializers.DecimalField(max_digits=18, decimal_places=2)
    currency_symbol     = serializers.CharField(max_length=5)

    today_approved         = serializers.DecimalField(max_digits=18, decimal_places=2)
    today_approved_count   = serializers.IntegerField()
    today_disbursed       = serializers.DecimalField(max_digits=18, decimal_places=2)
    today_disbursed_count = serializers.IntegerField()
    today_collected       = serializers.DecimalField(max_digits=18, decimal_places=2)
    today_collected_count = serializers.IntegerField()
    month_collected       = serializers.DecimalField(max_digits=18, decimal_places=2)
    month_collected_count = serializers.IntegerField()
    today_due             = serializers.DecimalField(max_digits=18, decimal_places=2)
    today_due_count       = serializers.IntegerField()
    total_overdue         = serializers.DecimalField(max_digits=18, decimal_places=2)
    total_overdue_count   = serializers.IntegerField()

    olb                   = serializers.DecimalField(max_digits=18, decimal_places=2)
    olb_loans             = serializers.IntegerField()
    par1_pct              = serializers.DecimalField(max_digits=18, decimal_places=2)
    par30_pct             = serializers.DecimalField(max_digits=18, decimal_places=2)
    par30_amount          = serializers.DecimalField(max_digits=18, decimal_places=2)
    total_arrears         = serializers.DecimalField(max_digits=18, decimal_places=2)
    arrears_loans         = serializers.IntegerField()
    # None when nothing fell due in the window (no rate to show, not 0%).
    collection_rate_today = serializers.DecimalField(max_digits=7, decimal_places=2, allow_null=True)
    collection_due_today  = serializers.DecimalField(max_digits=18, decimal_places=2)
    collection_paid_today = serializers.DecimalField(max_digits=18, decimal_places=2)
    collection_rate_month = serializers.DecimalField(max_digits=7, decimal_places=2, allow_null=True)
    collection_due_month  = serializers.DecimalField(max_digits=18, decimal_places=2)
    collection_paid_month = serializers.DecimalField(max_digits=18, decimal_places=2)

    overdue_loans_count   = serializers.IntegerField()
    overdue_loans_balance = serializers.DecimalField(max_digits=18, decimal_places=2)
    clients_active        = serializers.IntegerField()
    clients_inactive      = serializers.IntegerField()
    clients_reactivated   = serializers.IntegerField()
