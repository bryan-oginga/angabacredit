from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from communications.models import MessageTemplate
from communications.api.serializers.template_serializer import MessageTemplateSerializer


class MessageTemplateViewSet(viewsets.ModelViewSet):
    """
    /api/v1/communications/templates/

    Admin-editable template library. Editing a row here takes effect on the
    very next dispatch of that event — the notification loader checks this
    table before falling back to the file-based templates.
    """
    queryset = MessageTemplate.objects.all()
    serializer_class = MessageTemplateSerializer
    permission_classes = [IsAdminUser]
    lookup_field = "event_key"
    # Bounded, small list — the template library isn't a paged data set.
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save(updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)
