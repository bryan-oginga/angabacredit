from django.urls import path
from staff.api.views.staff_list import StaffListView
from staff.api.views.update_staff import StaffUpdateView
from staff.api.views.add_staff import StaffAddView
from staff.api.views.staff_detail import StafffDetailView
from staff.api.views.delete_staff import StaffDeleteView
from staff.api.views.my_permissions import MyPermissionsView
from staff.api.views.resend_credentials import ResendCredentialsView
from staff.api.views.check_availability import CheckStaffAvailabilityView
from staff.api.views.loan_officer_list import LoanOfficerListView
from staff.api.views.permission_options import PermissionOptionsView
from staff.api.views.staff_performance import StaffPerformanceView
from staff.api.views.my_performance import MyCollectionsView, MyPerformanceView
from staff.api.views.collection_target_views import CollectionTargetView, OfficerTargetView, TargetMethodView
from staff.api.views.staff_performance_report import StaffPerformanceReportView

urlpatterns = [
    path("staff-list/",                    StaffListView.as_view(),        name="staff-list"),
    path("loan-officers/",                 LoanOfficerListView.as_view(),  name="loan-officer-list"),
    path("check-availability/",            CheckStaffAvailabilityView.as_view(), name="staff-check-availability"),
    path("add/",                           StaffAddView.as_view(),         name="staff-add"),
    path("my-permissions/",               MyPermissionsView.as_view(),    name="my-permissions"),
    path("my-performance/",                MyPerformanceView.as_view(),    name="my-performance"),
    path("my-collections/",                MyCollectionsView.as_view(),    name="my-collections"),
    path("collection-target/",             CollectionTargetView.as_view(), name="collection-target"),
    path("officer-target/",                OfficerTargetView.as_view(),    name="officer-target"),
    path("target-method/",                 TargetMethodView.as_view(),     name="target-method"),
    path("performance-report/",            StaffPerformanceReportView.as_view(), name="staff-performance-report"),
    path("permission-options/",            PermissionOptionsView.as_view(), name="staff-permission-options"),
    path("<int:id>/",                      StafffDetailView.as_view(),     name="staff-detail"),
    path("<int:id>/update/",               StaffUpdateView.as_view(),      name="staff-update"),
    path("<int:id>/delete/",               StaffDeleteView.as_view(),      name="staff-delete"),
    path("<int:id>/resend-credentials/",   ResendCredentialsView.as_view(), name="resend-credentials"),
    path("<int:id>/performance/",          StaffPerformanceView.as_view(), name="staff-performance"),
]