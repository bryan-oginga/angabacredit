from django.urls import path, include

urlpatterns = [

    #Tenant API Urls   
    path("v1/auth/",         include("accounts.api.urls")),
    path("v1/dashboard/",    include("dashboard.api.urls")),
    path("v1/members/",      include("members.api.urls")),
    path("v1/loans/",        include("loans.api.urls")),
    path("v1/integrations/", include("integrations.api.urls")),  # config API, keep
    path("v1/expenses/",     include("expenses.api.urls")),
    path("v1/documents/",    include("documents.api.urls")),
    path("v1/finance/",      include("finance.api.urls")),
    path("v1/staff/",        include("staff.api.urls")),
    path("v1/branches/",     include("branch.api.urls")),
    path("v1/analytics/",    include("analytics.api.urls")),
    path("v1/reports/",      include("reports.api.urls")),
    path("v1/audits/",       include("tenantaudit.api.urls")),
    path("v1/settings/",     include("settings.api.urls")),
    path("v1/portal/",       include("portal.api.urls")),
    path("v1/automations/",  include("automations.api.urls")),
    path("v1/insights/",     include("insights.api.urls")),
    path("v1/support/",      include("support.api.urls")),
    path("v1/referrals/",    include("refferal.api.urls")),
    path("v1/notifications/", include("notifications.api.urls")),
    path("v1/migration/",    include("legacy_import.api")),
    path("v1/partner/",      include("partner_api.urls")),
    path("v1/groups/",       include("group_lending.urls")),
    path("v1/banking/",      include("banking.api.urls")),
    path("v1/crb/",          include("crb.api.urls")),
    path("v1/commissions/",  include("commissions.api.urls")),
    path("v1/payroll/",      include("payroll.api.urls")),
    path("v1/hrm/",          include("hrm.api.urls")),
    path("v1/shareholders/", include("shareholders.api.urls")),

    # Angaba (single organisation): no self-serve signup, platform
    # super-admin, blog or sales-leads API — workspaces are created only by
    # `manage.py setup_angaba`.

    # Public API Urls
    path("v1/subscriptions/",       include("subscriptions.api.urls")),
    path("v1/clients/",             include("clients.api.urls")),
    path("v1/billing/",             include("billing.api.urls")),
    path("v1/platform-audits/",     include("publicaudit.api.urls")),
    path("v1/admin-support/",       include("publicaudit.api.support_urls")),
    path("v1/communications/",      include("communications.api.urls")),

]