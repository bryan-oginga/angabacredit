from django.urls import path
from automations.api.views.scheduled_job_views import (
    ScheduledJobListView,
    ScheduledJobDetailView,
    ScheduledJobBulkUpdateView,
)

urlpatterns = [
    path("schedules/",              ScheduledJobListView.as_view(),       name="scheduled-job-list"),
    path("schedules/bulk/",         ScheduledJobBulkUpdateView.as_view(), name="scheduled-job-bulk"),
    path("schedules/<str:job_key>/", ScheduledJobDetailView.as_view(),    name="scheduled-job-detail"),
]
