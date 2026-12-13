import logging

logger = logging.getLogger("notifications")


class RecipientResolver:
    """Resolves email, phone, and display name from any recipient type."""

    # 👇 Optional: fallback field names (easy to extend)
    ALT_EMAIL_FIELDS = ["organization_email", "staff_email", "investor_email"]
    ALT_PHONE_FIELDS = ["organization_phone", "staff_phone", "investor_phone"]

    @staticmethod
    def resolve(recipient):
        if not recipient:
            return {"email": None, "phone": None, "name": None}

        # 1️⃣ Dictionary
        if isinstance(recipient, dict):
            return {
                "email": recipient.get("email")
                        or recipient.get("organization_email")
                        or recipient.get("staff_email")
                        or recipient.get("investor_email"),
                "phone": recipient.get("phone_number")
                        or recipient.get("phone")
                        or recipient.get("organization_phone")
                        or recipient.get("staff_phone")
                        or recipient.get("investor_phone"),
                "name": recipient.get("name"),
            }

        # 2️⃣ String (email or phone)
        if isinstance(recipient, str):
            if "@" in recipient:
                return {"email": recipient, "phone": None, "name": recipient}
            if recipient.strip().startswith("+") or recipient.strip().isdigit():
                return {"email": None, "phone": recipient, "name": recipient}

        # 3️⃣ Tuple (email, phone)
        if isinstance(recipient, tuple) and len(recipient) == 2:
            email, phone = recipient
            return {"email": email, "phone": phone, "name": email or phone}

        # 4️⃣ Model instance
        email = getattr(recipient, "email", None)
        phone = getattr(recipient, "phone_number", None)
        name = (
            getattr(recipient, "full_name", None)
            or getattr(recipient, "first_name", None)
            or str(recipient)
        )

        # Alternate email fields
        if not email:
            for field in RecipientResolver.ALT_EMAIL_FIELDS:
                email = getattr(recipient, field, None)
                if email:
                    break

        # Alternate phone fields
        if not phone:
            for field in RecipientResolver.ALT_PHONE_FIELDS:
                phone = getattr(recipient, field, None)
                if phone:
                    break

        # Linked user
        tenant_user = getattr(recipient, "user", None) or getattr(recipient, "tenant_user", None)
        if tenant_user:
            email = email or getattr(tenant_user, "email", None)
            phone = phone or getattr(tenant_user, "phone_number", None)

        from lendpoint.common.masking import mask_email, mask_phone
        logger.info(
            f"[resolve] recipient={recipient} -> "
            f"email={mask_email(email)}, phone={mask_phone(phone)}, name={name}"
        )
        return {"email": email, "phone": phone, "name": name}
