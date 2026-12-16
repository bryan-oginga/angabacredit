from django.urls import path

from hrm.api import views as v

urlpatterns = [
    path("summary/", v.SummaryView.as_view(), name="hrm-summary"),
    path("options/", v.OptionsView.as_view(), name="hrm-options"),
    path("settings/", v.SettingsView.as_view(), name="hrm-settings"),
    path("departments/", v.DepartmentsView.as_view(), name="hrm-departments"),

    path("leave-types/", v.LeaveTypeListView.as_view(), name="hrm-leave-types"),
    path("leave-types/load-defaults/", v.LeaveTypeDefaultsView.as_view(), name="hrm-leave-types-defaults"),
    path("leave-types/<int:pk>/", v.LeaveTypeDetailView.as_view(), name="hrm-leave-type"),
    path("holidays/", v.HolidayListView.as_view(), name="hrm-holidays"),
    path("holidays/load-fixed/", v.HolidayFixedView.as_view(), name="hrm-holidays-fixed"),
    path("holidays/<int:pk>/", v.HolidayDetailView.as_view(), name="hrm-holiday"),

    path("leave/", v.LeaveListView.as_view(), name="hrm-leave"),
    path("leave/preview/", v.LeavePreviewView.as_view(), name="hrm-leave-preview"),
    path("leave/<int:pk>/<str:action>/", v.LeaveActionView.as_view(), name="hrm-leave-action"),

    path("employees/<int:pk>/leave/", v.EmployeeLeaveView.as_view(), name="hrm-employee-leave"),
    path("employees/<int:pk>/adjustments/", v.AdjustmentListView.as_view(), name="hrm-employee-adjustments"),
    path("adjustments/<int:pk>/", v.AdjustmentDetailView.as_view(), name="hrm-adjustment"),
    path("employees/<int:pk>/documents/", v.DocumentListView.as_view(), name="hrm-employee-documents"),
    path("documents/expiring/", v.ExpiringDocumentsView.as_view(), name="hrm-documents-expiring"),
    path("documents/<int:pk>/", v.DocumentDetailView.as_view(), name="hrm-document"),
    path("reviews/", v.ReviewListView.as_view(), name="hrm-reviews"),
    path("employees/<int:pk>/reviews/", v.ReviewListView.as_view(), name="hrm-employee-reviews"),
    path("reviews/<int:pk>/", v.ReviewDetailView.as_view(), name="hrm-review"),
    path("reviews/<int:pk>/complete/", v.ReviewCompleteView.as_view(), name="hrm-review-complete"),
    path("disciplinary/", v.DisciplinaryListView.as_view(), name="hrm-disciplinary-all"),
    path("employees/<int:pk>/disciplinary/", v.DisciplinaryListView.as_view(), name="hrm-employee-disciplinary"),
    path("disciplinary/<int:pk>/", v.DisciplinaryDetailView.as_view(), name="hrm-disciplinary"),

    path("me/", v.MyHRView.as_view(), name="hrm-me"),
    path("me/leave/", v.MyLeaveView.as_view(), name="hrm-me-leave"),
    path("me/leave/<int:pk>/cancel/", v.MyLeaveCancelView.as_view(), name="hrm-me-leave-cancel"),
    path("me/reviews/<int:pk>/comment/", v.MyReviewCommentView.as_view(), name="hrm-me-review-comment"),
]
