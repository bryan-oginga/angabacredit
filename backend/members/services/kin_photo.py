"""
Next of kin picked from existing clients: their profile photo comes along.

The form sends `photo_from_member` (the picked client's id) instead of a file,
and the photo is copied here, server-side, so the browser never fetches a
storage URL. A copy, not a link: the kin keeps the photo if the client changes theirs.
"""
import logging
import os

from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)


def client_photo_copy(member_id):
    """A new file holding the client's profile photo, or None if they have none."""
    from members.models import Member

    member = Member.objects.select_related("tenant_user").filter(pk=member_id).first()
    picture = getattr(getattr(member, "tenant_user", None), "profile_picture", None)
    if not picture:
        return None
    try:
        picture.open("rb")
        try:
            data = picture.read()
        finally:
            picture.close()
    except Exception:
        logger.warning("[NextOfKin] couldn't copy the photo of member %s", member_id, exc_info=True)
        return None
    return ContentFile(data, name=os.path.basename(picture.name) or f"client_{member_id}.jpg")


def apply_client_photo(attrs):
    """Serializer validate() step: fill attrs["photo"] from photo_from_member when no file came."""
    member_id = attrs.pop("photo_from_member", None)
    if member_id and not attrs.get("photo"):
        photo = client_photo_copy(member_id)
        if photo is not None:
            attrs["photo"] = photo
    return attrs
