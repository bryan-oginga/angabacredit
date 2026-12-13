"""
Partner API — the rest of a client's registration details, so a lender's own website
can show the client their profile and let them keep it up to date.
"""
import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from members.api.serializers.add_member_serializer import EmploymentInfoSerializer
from members.models.employment_information import EmploymentInfo
from members.models.member import Member
from members.models.member_gaurantor import MemberGuarantor
from members.models.member_next_of_kin import MemberNextOfKin
from partner_api.permissions import scope
from partner_api.views.base import PartnerAPIView

logger = logging.getLogger("partner_api")

MAX_PEOPLE = 5


class _DetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Member
        fields = ["date_of_birth", "gender", "kra_pin_number"]


class _NextOfKinSerializer(serializers.ModelSerializer):
    class Meta:
        model = MemberNextOfKin
        fields = ["id", "full_name", "relationship", "phone_number", "alt_phone", "address", "is_primary"]
        read_only_fields = ["id", "is_primary"]


class _GuarantorSerializer(serializers.ModelSerializer):
    class Meta:
        model = MemberGuarantor
        fields = ["id", "full_name", "relationship", "phone_number", "id_number", "address", "is_primary"]
        read_only_fields = ["id", "is_primary"]


def _body(member):
    employment = EmploymentInfo.objects.filter(member=member).first()
    return {
        **_DetailsSerializer(member).data,
        "employment": EmploymentInfoSerializer(employment).data if employment else None,
        "next_of_kin": _NextOfKinSerializer(member.next_of_kin.all(), many=True).data,
        "guarantors": _GuarantorSerializer(member.guarantors.all(), many=True).data,
    }


def _valid(name, serializer):
    if not serializer.is_valid():
        raise ValidationError({name: serializer.errors})
    return serializer


class MemberProfileView(PartnerAPIView):
    """
    GET   — date of birth, gender, tax PIN, employment, next of kin and guarantors.
    PATCH — send any of:
              date_of_birth, gender, kra_pin_number
              employment: {employment_type, employer_name, monthly_income}
              next_of_kin: one person; with their id it corrects them, without it adds them
              guarantor: one person, always added (staff correct or remove guarantors)
            Nobody is ever removed over the API.
    """
    permission_classes = PartnerAPIView.permission_classes + [scope("members")]

    def get(self, request, pk):
        return Response(_body(get_object_or_404(Member, pk=pk)))

    @transaction.atomic
    def patch(self, request, pk):
        member = get_object_or_404(Member.objects.select_for_update(of=("self",)), pk=pk)
        data = dict(request.data)
        unknown = sorted(set(data) - set(_DetailsSerializer.Meta.fields) - {"employment", "next_of_kin", "guarantor"})
        if unknown:
            raise ValidationError({field: ["Can't be changed here."] for field in unknown})
        for name in ("employment", "next_of_kin", "guarantor"):
            if name in data and not isinstance(data[name], dict):
                raise ValidationError({name: ["Send an object."]})

        details = _DetailsSerializer(member, data={k: v for k, v in data.items() if k in _DetailsSerializer.Meta.fields},
                                     partial=True)
        details.is_valid(raise_exception=True)
        if details.validated_data:
            for field, value in details.validated_data.items():
                setattr(member, field, value)
            member.save(update_fields=[*details.validated_data, "updated_at"])

        if "employment" in data:
            s = _valid("employment", EmploymentInfoSerializer(data=data["employment"]))
            EmploymentInfo.objects.update_or_create(member=member, defaults=s.validated_data)

        if "next_of_kin" in data:
            kin_id, kin = data["next_of_kin"].get("id"), None
            if kin_id:
                kin = member.next_of_kin.filter(pk=kin_id).first() if str(kin_id).isdigit() else None
                if kin is None:
                    raise ValidationError({"next_of_kin": ["Not one of this client's next of kin."]})
            elif member.next_of_kin.count() >= MAX_PEOPLE:
                raise ValidationError({"next_of_kin": [f"No more than {MAX_PEOPLE}."]})
            _valid("next_of_kin", _NextOfKinSerializer(kin, data=data["next_of_kin"], partial=kin is not None)) \
                .save(member=member)

        if "guarantor" in data:
            if member.guarantors.count() >= MAX_PEOPLE:
                raise ValidationError({"guarantor": [f"No more than {MAX_PEOPLE}."]})
            _valid("guarantor", _GuarantorSerializer(data=data["guarantor"])).save(member=member)

        logger.info("Partner API: profile of member %s changed (%s) by key %s",
                    member.pk, ", ".join(sorted(data)), request.auth.prefix)
        return Response(_body(member))
