from django.urls import path

from payroll.api import views as v

urlpatterns = [
    path("options/", v.OptionsView.as_view(), name="payroll-options"),
    path("settings/", v.SettingsView.as_view(), name="payroll-settings"),
    path("statutory/", v.StatutoryListView.as_view(), name="payroll-statutory"),
    path("statutory/load-defaults/", v.StatutoryDefaultsView.as_view(), name="payroll-statutory-defaults"),
    path("statutory/<int:pk>/", v.StatutoryDetailView.as_view(), name="payroll-statutory-item"),

    path("employees/", v.EmployeeListView.as_view(), name="payroll-employees"),
    path("employees/<int:pk>/", v.EmployeeDetailView.as_view(), name="payroll-employee"),
    path("employees/<int:pk>/exit/", v.EmployeeExitView.as_view(), name="payroll-employee-exit"),
    path("employees/<int:pk>/loans/", v.EmployeeLoansView.as_view(), name="payroll-employee-loans"),
    path("employees/<int:pk>/items/", v.PayItemListView.as_view(), name="payroll-employee-items"),
    path("employees/<int:pk>/payslips/", v.EmployeePayslipsView.as_view(), name="payroll-employee-payslips"),
    path("employees/<int:pk>/p9/", v.EmployeeP9View.as_view(), name="payroll-employee-p9"),
    path("items/<int:pk>/", v.PayItemDetailView.as_view(), name="payroll-item"),

    path("runs/", v.RunListView.as_view(), name="payroll-runs"),
    path("runs/<int:pk>/", v.RunDetailView.as_view(), name="payroll-run"),
    path("runs/<int:pk>/export/<str:key>/", v.RunExportView.as_view(), name="payroll-run-export"),
    path("runs/<int:pk>/<str:action>/", v.RunActionView.as_view(), name="payroll-run-action"),
    path("payslips/<int:pk>/pdf/", v.PayslipPdfView.as_view(), name="payroll-payslip-pdf"),

    path("mine/", v.MyPayslipsView.as_view(), name="payroll-mine"),
    path("mine/p9/", v.MyP9View.as_view(), name="payroll-mine-p9"),
    path("mine/<int:pk>/pdf/", v.MyPayslipPdfView.as_view(), name="payroll-mine-pdf"),
]
