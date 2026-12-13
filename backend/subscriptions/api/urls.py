from django.urls import path
from subscriptions.api.views.plan_views import PlanListCreateView, PlanDetailView
from subscriptions.api.views.feature_views import FeatureListCreateView, FeatureDetailView

urlpatterns = [
    # Plans
    path("plans/", PlanListCreateView.as_view(), name="plan-list-create"),
    path("plans/<int:pk>/", PlanDetailView.as_view(), name="plan-detail"),

    # Features
    path("features/", FeatureListCreateView.as_view(), name="feature-list-create"),
    path("features/<int:pk>/", FeatureDetailView.as_view(), name="feature-detail"),
]