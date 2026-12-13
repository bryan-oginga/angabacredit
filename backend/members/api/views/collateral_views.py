# members/api/views/collateral_views.py

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser

from members.models import Member
from members.models.member_collateral import CollateralPhoto
from members.api.serializers.collateral_serializer import (
    UploadCollateralPhotosSerializer,
    CollateralPhotoSerializer,
)
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can


def _scoped_member(request, member_id):
    """The client, if this staffer can see them (branch / recruits / account manager); else 404."""
    from django.http import Http404
    from lendpoint.common.scoping import scoped_members
    member = scoped_members(Member.objects.filter(id=member_id), request.tenant_user).first()
    if member is None:
        raise Http404("Client not found.")
    return member


class CollateralUploadView(APIView):
    parser_classes     = [MultiPartParser, FormParser]
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]

    def post(self, request, member_id):
        member = _scoped_member(request, member_id)

        serializer = UploadCollateralPhotosSerializer(
            data    = request.data,
            context = {
                "request": request,
                "member":  member,
                "uploaded_by": request.tenant_user,  # ← use request.tenant_user, not request.user.tenant_user
            },
        )
        serializer.is_valid(raise_exception=True)
        created = serializer.save()

        return Response(
            {
                "detail": f"{len(created)} photo(s) uploaded successfully.",
                "photos": CollateralPhotoSerializer(
                    created, many=True, context={"request": request}
                ).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def get(self, request, member_id):
        member = _scoped_member(request, member_id)
        photos = member.collateral_photos.select_related("uploaded_by").all()

        grouped = {}
        for photo in photos:
            key = photo.category
            if key not in grouped:
                grouped[key] = {
                    "category":          key,
                    "category_display":  photo.get_category_display(),
                    "photos":            [],
                }
            grouped[key]["photos"].append(
                CollateralPhotoSerializer(photo, context={"request": request}).data
            )

        return Response(list(grouped.values()))


class CollateralPhotoDeleteView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]

    def delete(self, request, photo_id):
        photo = CollateralPhoto.objects.select_related("member").filter(id=photo_id).first()
        if photo is None:
            return Response({"detail": "Photo not found."}, status=status.HTTP_404_NOT_FOUND)
        _scoped_member(request, photo.member_id)
        photo.photo.delete(save=False)
        photo.delete()
        return Response({"detail": "Photo deleted."}, status=status.HTTP_204_NO_CONTENT)

# ── Collateral items (members.MemberCollateral) ───────────────────────────────
#   GET/POST      /api/v1/members/<member_id>/collateral-items/
#   PATCH/DELETE  /api/v1/members/collateral-items/<item_id>/
# Body: {type, name, serial_number, value_new, value_second_hand, forced_sale_value,
#        status, condition, description, details: {...}, custom_fields: {...}}
# Photos: POST /members/<member_id>/collaterals/ with item=<item_id>.

from rest_framework.exceptions import ValidationError
from members.models import MemberCollateral
from members.api.serializers.collateral_serializer import MemberCollateralSerializer

MEMBER_PERMS = can("members", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")


def _checked(data, ctype, *, partial=False, item=None):
    """(details, custom_fields) for the item, merged onto what's stored on an edit."""
    from loans.services.custom_fields import check_member_collateral
    details, custom, errors = check_member_collateral(data, ctype, partial=partial)
    if errors:
        raise ValidationError(errors)
    if item is not None:
        if "details" in data:
            given = data.get("details") or {}
            details = {**{k: v for k, v in item.details.items() if k not in given}, **details}
        else:
            details = item.details
        if "custom_fields" in data:
            given = data.get("custom_fields") or {}
            custom = {**{k: v for k, v in item.custom_fields.items() if k not in given}, **custom}
        else:
            custom = item.custom_fields
    return details, custom


def _items(member):
    return (member.collateral_items.select_related("created_by")
            .prefetch_related("photos__uploaded_by").all())


class MemberCollateralListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, MEMBER_PERMS]

    def get(self, request, member_id):
        member = _scoped_member(request, member_id)
        return Response(MemberCollateralSerializer(_items(member), many=True, context={"request": request}).data)

    def post(self, request, member_id):
        member = _scoped_member(request, member_id)
        s = MemberCollateralSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        details, custom = _checked(request.data, s.validated_data.get("type") or "other")
        item = s.save(member=member, details=details, custom_fields=custom, created_by=request.tenant_user)
        return Response(MemberCollateralSerializer(item, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


class MemberCollateralDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, MEMBER_PERMS]

    def _get(self, request, item_id):
        item = MemberCollateral.objects.filter(pk=item_id).first()
        if item is None:
            from django.http import Http404
            raise Http404("Collateral item not found.")
        _scoped_member(request, item.member_id)
        return item

    def patch(self, request, item_id):
        item = self._get(request, item_id)
        s = MemberCollateralSerializer(item, data=request.data, partial=True, context={"request": request})
        s.is_valid(raise_exception=True)
        ctype = s.validated_data.get("type") or item.type
        if ctype != item.type:
            # Built-in fields of the old type don't carry over.
            item.details = {}
        details, custom = _checked(request.data, ctype, partial=True, item=item)
        item = s.save(details=details, custom_fields=custom)
        if "type" in s.validated_data:
            item.photos.update(category=item.type)
        return Response(MemberCollateralSerializer(item, context={"request": request}).data)

    def delete(self, request, item_id):
        item = self._get(request, item_id)
        for photo in item.photos.all():
            photo.photo.delete(save=False)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
