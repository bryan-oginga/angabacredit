# members/serializers/collateral_serializer.py

from rest_framework import serializers
from members.models.member_collateral import CollateralPhoto, MemberCollateral, LEGACY_CATEGORY_TYPES
import logging

logger = logging.getLogger(__name__)


class CollateralPhotoSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(
        source="get_category_display", read_only=True
    )
    uploaded_by_name = serializers.SerializerMethodField()

    class Meta:
        model  = CollateralPhoto
        fields = [
            "id",
            "item",
            "category",
            "category_display",
            "photo",
            "caption",
            "uploaded_by_name",
            "uploaded_at",
        ]
        read_only_fields = ["id", "item", "uploaded_at", "uploaded_by_name", "category_display"]

    def get_uploaded_by_name(self, obj):
        if obj.uploaded_by:
            return obj.uploaded_by.full_name
        return None


class MemberCollateralSerializer(serializers.ModelSerializer):
    """A client's collateral item. `details` / `custom_fields` are checked in the view
    (loans.services.custom_fields.check_member_collateral)."""
    type_label     = serializers.CharField(source="get_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    photos         = CollateralPhotoSerializer(many=True, read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model  = MemberCollateral
        fields = [
            "id", "type", "type_label", "name", "serial_number",
            "value_new", "value_second_hand", "forced_sale_value",
            "status", "status_display", "condition", "description",
            "details", "custom_fields", "photos",
            "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "details", "custom_fields", "photos", "created_by_name", "created_at", "updated_at"]

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by else None

    def validate_type(self, value):
        from loans.models import CollateralType
        unchanged = self.instance is not None and self.instance.type == value
        if not unchanged and not CollateralType.valid_key(value):
            raise serializers.ValidationError("Unknown collateral type.")
        return value

    def validate_name(self, value):
        if not (value or "").strip():
            raise serializers.ValidationError("Give the item a name, e.g. Toyota Vitz KBZ 123A.")
        return value.strip()


class UploadCollateralPhotosSerializer(serializers.Serializer):
    """
    Handles bulk upload — loan officer can upload
    multiple photos in one request. With `item`, the photos belong to that
    collateral item; without it (older callers), an item is made for them.
    """
    item     = serializers.IntegerField(required=False)
    category = serializers.CharField(max_length=50, required=False, default="other")
    photos  = serializers.ListField(
        child=serializers.ImageField(),
        min_length=1,
        max_length=10,    # max 10 photos per upload
    )
    caption = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
    )

    def validate_photos(self, photos):
        max_size = 5 * 1024 * 1024  # 5MB per photo
        for photo in photos:
            if photo.size > max_size:
                raise serializers.ValidationError(
                    f"'{photo.name}' exceeds the 5MB limit."
                )
        return photos

    def validate(self, attrs):
        from loans.models import CollateralType
        member = self.context["member"]
        if attrs.get("item"):
            item = MemberCollateral.objects.filter(pk=attrs["item"], member=member).first()
            if item is None:
                raise serializers.ValidationError({"item": "That collateral item isn't on this client."})
            attrs["item"] = item
            attrs["category"] = item.type
        else:
            attrs.pop("item", None)
            category = LEGACY_CATEGORY_TYPES.get(attrs.get("category") or "other", attrs.get("category") or "other")
            if not CollateralType.valid_key(category):
                raise serializers.ValidationError({"category": "Unknown collateral type."})
            attrs["category"] = category
        return attrs

    def create(self, validated_data):
        from loans.models import CollateralType
        member      = self.context["member"]
        uploaded_by = self.context.get("uploaded_by")

        photos_data = validated_data.pop("photos")
        item = validated_data.pop("item", None)
        if item is None:
            category = validated_data["category"]
            item = MemberCollateral.objects.create(
                member=member, type=category, created_by=uploaded_by,
                name=(validated_data.get("caption") or "").strip() or CollateralType.label_for(category),
            )
        created = []
        for photo in photos_data:
            created.append(CollateralPhoto.objects.create(
                member      = member,
                item        = item,
                photo       = photo,
                uploaded_by = uploaded_by,
                **validated_data,
            ))
        return created


class MemberCollateralSummarySerializer(serializers.Serializer):
    """
    Returns all collateral photos grouped by category.
    Used on the member detail / loan application page.
    """
    category       = serializers.CharField()
    category_display = serializers.CharField()
    photos         = CollateralPhotoSerializer(many=True)
