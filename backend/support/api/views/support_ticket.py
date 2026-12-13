import logging

import requests
from datetime import datetime
from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from support.models.support_ticket import SupportTicket
from support.api.serializers.support_ticket import (
    SupportTicketSerializer,
    SupportTicketCreateSerializer,
    SupportTicketStatusUpdateSerializer,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Slack helper (kept here so the view is self-contained)
# ---------------------------------------------------------------------------

PRIORITY_EMOJI = {"high": "🔴", "medium": "🟡", "low": "🟢"}
CATEGORY_EMOJI = {"general": "💬", "technical": "🔧", "billing": "💳", "feature": "✨"}


def _send_to_slack(ticket: SupportTicket) -> bool:
    webhook_url = getattr(settings, "SLACK_SUPPORT_WEBHOOK_URL", None)
    if not webhook_url:
        logger.warning("SLACK_SUPPORT_WEBHOOK_URL not set — skipping Slack notification.")
        return False

    now = datetime.utcnow().strftime("%d %b %Y, %H:%M UTC")
    priority = ticket.priority
    category = ticket.category

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "🎫 New Support Ticket", "emoji": True},
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*{ticket.subject}*"},
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Ticket*\n`{ticket.ticket_number}`"},
                {"type": "mrkdwn", "text": f"*Priority*\n{PRIORITY_EMOJI.get(priority, '⚪')} {priority.capitalize()}"},
                {"type": "mrkdwn", "text": f"*Category*\n{CATEGORY_EMOJI.get(category, '📁')} {category.capitalize()}"},
                {"type": "mrkdwn", "text": f"*Submitted by*\n{ticket.name}"},
                {"type": "mrkdwn", "text": f"*Email*\n{ticket.email}"},
                {"type": "mrkdwn", "text": f"*Submitted at*\n{now}"},
            ],
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Description*\n{ticket.description}"},
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": "Manage this ticket in the support dashboard."}
            ],
        },
    ]

    try:
        resp = requests.post(
            webhook_url,
            json={
                "blocks": blocks,
                "text": f"New ticket {ticket.ticket_number}: {ticket.subject} [{priority.upper()}]",
            },
            timeout=5,
        )
        resp.raise_for_status()
        return True
    except requests.RequestException as exc:
        logger.error("Slack notification failed for ticket %s: %s", ticket.ticket_number, exc)
        return False


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

class SupportTicketListCreateView(APIView):
    """
    GET  /api/support/tickets/   — list all tickets for the logged-in user
    POST /api/support/tickets/   — create a new ticket and notify Slack
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tickets = SupportTicket.objects.filter(submitted_by=request.user)
        serializer = SupportTicketSerializer(tickets, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = SupportTicketCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        ticket = serializer.save(submitted_by=request.user)

        # Notify Slack
        slack_ok = _send_to_slack(ticket)
        if slack_ok:
            SupportTicket.objects.filter(pk=ticket.pk).update(slack_notified=True)
            ticket.slack_notified = True

        response_data = SupportTicketSerializer(ticket).data
        response_data["slack_notified"] = slack_ok

        return Response(response_data, status=status.HTTP_201_CREATED)


class SupportTicketDetailView(APIView):
    """
    GET   /api/support/tickets/<ticket_number>/  — retrieve a single ticket
    PATCH /api/support/tickets/<ticket_number>/  — update status
    """
    permission_classes = [IsAuthenticated]

    def _get_ticket(self, ticket_number, user):
        try:
            return SupportTicket.objects.get(ticket_number=ticket_number, submitted_by=user)
        except SupportTicket.DoesNotExist:
            return None

    def get(self, request, ticket_number):
        ticket = self._get_ticket(ticket_number, request.user)
        if not ticket:
            return Response({"error": "Ticket not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SupportTicketSerializer(ticket).data)

    def patch(self, request, ticket_number):
        ticket = self._get_ticket(ticket_number, request.user)
        if not ticket:
            return Response({"error": "Ticket not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = SupportTicketStatusUpdateSerializer(ticket, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()
        return Response(SupportTicketSerializer(ticket).data)