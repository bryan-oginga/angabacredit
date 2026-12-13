import logging

from rest_framework import serializers

from settings.models.notification_event_preference import NotificationEventPreference
from notifications.event_catalog import EVENT_CATALOG
from notifications.template_map import TEMPLATE_MAP

logger = logging.getLogger(__name__)


def _raw_template_source(template_path):
    """
    Raw (unrendered) template source for the "predefined" preview in the
    Templates modal — deliberately not render_to_string(), which needs real
    context variables (member name, amounts, etc.) this settings endpoint
    doesn't have. Showing the {{ placeholders }} as-is is the reference a
    tenant needs when deciding whether to write their own version.

    Two independent read paths so a tenant is never shown a blank
    "predefined" preview for a template that genuinely has content on disk:
    1. Read the resolved file straight off disk via the template's Origin —
       origin.name is always populated (used internally for
       {% extends %}/{% include %} resolution and error pages), unlike
       Template.source below, which Django only populates when the engine
       runs with debug=True.
    2. Template.source, kept only as a fallback for non-filesystem loaders
       where origin.name isn't a real path (e.g. a cached/locmem loader).
    """
    if not template_path:
        return ""
    try:
        from django.template.loader import get_template
        template = get_template(template_path)
    except Exception:
        logger.exception(f"Template not found for preview: {template_path}")
        return ""

    origin = getattr(template, "origin", None)
    if origin and getattr(origin, "name", None):
        try:
            with open(origin.name, "r", encoding="utf-8") as f:
                return f.read()
        except OSError:
            logger.exception(f"Failed to read template file on disk for preview: {origin.name}")

    try:
        source = getattr(template.template, "source", None)
        if source:
            return source
    except Exception:
        pass

    logger.error(f"No readable source found for template preview: {template_path}")
    return ""


class NotificationEventPreferenceSerializer(serializers.ModelSerializer):
    # Presentation metadata merged in from event_catalog.py / template_map.py —
    # read-only, never persisted on this model.
    label = serializers.SerializerMethodField()
    category = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    default_email_subject = serializers.SerializerMethodField()
    default_email_body = serializers.SerializerMethodField()
    default_sms_body = serializers.SerializerMethodField()
    has_sms_template = serializers.SerializerMethodField()

    class Meta:
        model = NotificationEventPreference
        fields = [
            'event_key', 'label', 'category', 'description',
            'email_enabled', 'sms_enabled',
            'use_custom_email', 'custom_email_subject', 'custom_email_body',
            'use_custom_sms', 'custom_sms_body',
            'default_email_subject', 'default_email_body', 'default_sms_body',
            'has_sms_template',
            'updated_at',
        ]
        read_only_fields = ('event_key', 'updated_at')

    def get_label(self, obj):
        return EVENT_CATALOG.get(obj.event_key, {}).get('label', obj.event_key)

    def get_category(self, obj):
        return EVENT_CATALOG.get(obj.event_key, {}).get('category', '')

    def get_description(self, obj):
        return EVENT_CATALOG.get(obj.event_key, {}).get('description', '')

    def get_default_email_subject(self, obj):
        return TEMPLATE_MAP.get(obj.event_key, {}).get('default_subject', '')

    def get_default_email_body(self, obj):
        return _raw_template_source(TEMPLATE_MAP.get(obj.event_key, {}).get('email_template'))

    def get_default_sms_body(self, obj):
        return _raw_template_source(TEMPLATE_MAP.get(obj.event_key, {}).get('sms_template'))

    def get_has_sms_template(self, obj):
        return bool(TEMPLATE_MAP.get(obj.event_key, {}).get('sms_template'))

    def update(self, instance, validated_data):
        # event_key is the dispatcher/loader lookup key — never mutable.
        validated_data.pop('event_key', None)
        return super().update(instance, validated_data)
