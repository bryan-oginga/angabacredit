from django.urls import path

from crb.api import views

urlpatterns = [
    path("providers/", views.ProvidersView.as_view()),
    path("connections/", views.ConnectionListView.as_view()),
    path("connections/<int:pk>/", views.ConnectionDetailView.as_view()),
    path("connections/<int:pk>/test/", views.ConnectionTestView.as_view()),
    path("status/", views.StatusView.as_view()),
    path("checks/", views.CheckListView.as_view()),
    path("checks/manual/", views.ManualCheckView.as_view()),
    path("checks/<int:pk>/", views.CheckDetailView.as_view()),
]
