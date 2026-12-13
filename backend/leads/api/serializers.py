from rest_framework import serializers

from leads.models import Lead, LeadEvent


class LeadEventSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    from_status_display = serializers.SerializerMethodField()
    to_status_display = serializers.SerializerMethodField()

    class Meta:
        model = LeadEvent
        fields = [
            "id", "kind", "body", "from_status", "to_status",
            "from_status_display", "to_status_display", "author_name", "created_at",
        ]
        read_only_fields = fields

    def get_author_name(self, obj):
        if not obj.author:
            return None
        return f"{obj.author.first_name} {obj.author.last_name}".strip() or obj.author.email

    def _label(self, value):
        return dict(Lead.Status.choices).get(value, value) if value else ""

    def get_from_status_display(self, obj):
        return self._label(obj.from_status)

    def get_to_status_display(self, obj):
        return self._label(obj.to_status)


class LeadSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    source_display = serializers.CharField(source="get_source_display", read_only=True)
    tenant_state = serializers.CharField(read_only=True)
    client_id = serializers.IntegerField(read_only=True)
    client_status = serializers.SerializerMethodField()
    notes_count = serializers.IntegerField(read_only=True, default=0)
    last_note = serializers.SerializerMethodField()
    # Only used on create — the first note typed into the "Add lead" form.
    initial_note = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Lead
        fields = [
            "id", "organization_name", "contact_name", "email", "phone",
            "registered_at", "status", "status_display", "source", "source_display",
            "follow_up_at", "client_id", "client_status", "schema_name", "subdomain",
            "plan_slug", "tenant_state", "tenant_deleted_at",
            "notes_count", "last_note", "initial_note", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "source", "client_id", "schema_name", "subdomain", "plan_slug",
            "tenant_deleted_at", "created_at", "updated_at",
        ]

    def get_client_status(self, obj):
        return obj.client.status if obj.client_id and obj.client else None

    def get_last_note(self, obj):
        note = getattr(obj, "_last_note", None)
        if note is None:
            note = obj.events.filter(kind=LeadEvent.Kind.NOTE).first()
        if not note:
            return None
        return {"body": note.body, "created_at": note.created_at}

    def validate(self, attrs):
        if self.instance is None and not (attrs.get("organization_name") or attrs.get("email") or attrs.get("phone")):
            raise serializers.ValidationError("Give at least an organization name, email or phone.")
        return attrs
