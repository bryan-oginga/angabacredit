from django.urls import path
from support.api.views.support_ticket import SupportTicketListCreateView, SupportTicketDetailView

urlpatterns = [
    # List all tickets / create new ticket
    path("tickets/", SupportTicketListCreateView.as_view(), name="support-ticket-list-create"),

    # Retrieve / update a single ticket by ticket number (e.g. TKT-00001)
    path("tickets/<str:ticket_number>/", SupportTicketDetailView.as_view(), name="support-ticket-detail"),
]

# ---------------------------------------------------------------------------
# In your project's main urls.py:
#
#   path("api/support/", include("support.api.urls")),
#
# Endpoints:
#   GET  /api/support/tickets/
#   POST /api/support/tickets/
#   GET  /api/support/tickets/TKT-00001/
#   PATCH /api/support/tickets/TKT-00001/
# ---------------------------------------------------------------------------