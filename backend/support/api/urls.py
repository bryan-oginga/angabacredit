from django.urls import path
from support.api.views.support_ticket import SupportTicketListCreateView, SupportTicketDetailView
from support.api.views.inquiry import InquiryDetailView, InquiryListView, InquiryReplyView

urlpatterns = [
    # Customer inquiries from the website's contact form (Angaba): the portal's Support page.
    path("inquiries/", InquiryListView.as_view(), name="support-inquiry-list"),
    path("inquiries/<int:pk>/", InquiryDetailView.as_view(), name="support-inquiry-detail"),
    path("inquiries/<int:pk>/reply/", InquiryReplyView.as_view(), name="support-inquiry-reply"),

    # LendPoint's tickets to the platform's support desk (Slack). Only the
    # bank-connection request in Integrations still files one.
    path("tickets/", SupportTicketListCreateView.as_view(), name="support-ticket-list-create"),
    path("tickets/<str:ticket_number>/", SupportTicketDetailView.as_view(), name="support-ticket-detail"),
]
