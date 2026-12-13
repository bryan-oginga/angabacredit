from django.contrib import admin
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.client_subscription import ClientSubscription
from subscriptions.models.plan_features import PlanFeature,Feature

@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)
    ordering = ('name',)

@admin.register(PlanFeature)
class PlanFeatureAdmin(admin.ModelAdmin):
    list_display = ('plan', 'feature', 'is_included')
    list_filter = ('plan', 'is_included')
    search_fields = ('plan__name', 'feature__name')
    ordering = ('plan__name',)

@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'billing_cycle', 'yearly_price','monthly_price', 'is_active')
    list_filter = ('billing_cycle', 'is_active')
    search_fields = ('name',)
    
@admin.register(ClientSubscription)   
class ClientSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('client', 'plan', 'start_date', 'end_date', 'is_trial', 'subscription_status','is_cancelled')
    list_filter = ('client', 'plan', 'is_trial', 'subscription_status', 'is_cancelled')
    search_fields = ('client__organization_name', 'plan__name')
    ordering = ('-start_date',)
    date_hierarchy = 'start_date'
    readonly_fields = ('start_date',)
    
    def has_add_permission(self, request):
        return False