import base64
import logging
from django.conf import settings
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

logger = logging.getLogger(__name__)

def format_phone_number(phone_number: str) -> str:
    """Standardize phone number to 254XXXXXXXXX format."""
    phone_number = ''.join(filter(str.isdigit, phone_number))

    if phone_number.startswith('0'):
        phone_number = '254' + phone_number[1:]
    elif phone_number.startswith('+254'):
        phone_number = phone_number[1:]
    elif phone_number.startswith('7') or phone_number.startswith('1'):
        phone_number = '254' + phone_number

    if len(phone_number) != 12:
        raise ValueError(f"Invalid phone number length: {phone_number}")

    return phone_number


def generate_security_credential():
    """Encrypt initiator password with M-Pesa public key."""
    try:
        public_key_path = settings.MPESA_PUBLIC_KEY_PATH
        with open(public_key_path, 'rb') as key_file:
            public_key = serialization.load_pem_public_key(key_file.read())
            encrypted = public_key.encrypt(
                settings.MPESA_INITIATOR_PASSWORD.encode(),
                padding.PKCS1v15()
            )
        return base64.b64encode(encrypted).decode()
    except Exception as e:
        logger.error(f"[M-Pesa] Security credential generation failed: {e}")
        # Fallback: return base64 encoded password (not secure, dev only)
        return base64.b64encode(settings.MPESA_INITIATOR_PASSWORD.encode()).decode()
