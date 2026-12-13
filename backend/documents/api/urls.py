from django.urls import path

from documents.api.views import (
    OrgDocumentDetailView,
    OrgDocumentFileView,
    OrgDocumentListCreateView,
)

urlpatterns = [
    path("", OrgDocumentListCreateView.as_view(), name="org-document-list-create"),
    path("<int:pk>/", OrgDocumentDetailView.as_view(), name="org-document-detail"),
    path("<int:pk>/file/", OrgDocumentFileView.as_view(), name="org-document-file"),
]
