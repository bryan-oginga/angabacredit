import base64
import ipaddress
import logging
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

logger = logging.getLogger(__name__)


# M-Pesa doesn't sign callbacks (SECURITY_AUDIT.md #5). Safaricom's callback
# servers sit in 196.201.212-214.x. Every real callback in production
# (Dec 2025 – Nov 2026) came from 196.201.212.x: .69 .74 .127 .129 .138,
# all on the 12-address list Safaricom gives integrators. The old list
# here (213 and 214 only) missed .212, so every real callback was logged
# as "outside".
#
# The tenant slug in the callback URL is the public subdomain, NOT a secret,
# and a tenant's paybill shortcode is public too (members pay into it). On
# 2026-11-19 an attacker signed up a trial tenant and POSTed forged C2B
# confirmations to it. So C2B confirmations from outside these ranges are
# now held back from crediting (see MpesaConfirmationView), not just logged.
SAFARICOM_CALLBACK_RANGES = [
    ipaddress.ip_network("196.201.212.0/24"),
    ipaddress.ip_network("196.201.213.0/24"),
    ipaddress.ip_network("196.201.214.0/24"),
]


def get_callback_source_ip(request) -> str:
    # X-Real-IP, not the first X-Forwarded-For entry — the caller controls
    # that one, so anyone could claim to be 196.201.212.69.
    from lendpoint.common.client_ip import get_client_ip
    return get_client_ip(request)


def is_safaricom_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in SAFARICOM_CALLBACK_RANGES)


def log_callback_source_ip(request, callback_name: str, schema_slug: str) -> bool:
    """
    Log where an M-Pesa callback came from. Call at the top of every
    B2C/B2C-timeout/STK/C2B callback view. Returns True when the source is
    inside Safaricom's ranges. The caller decides whether to act on that;
    only C2B confirmations do, because their BillRefNumber is guessable.
    """
    ip = get_callback_source_ip(request)
    known = is_safaricom_ip(ip)

    if known:
        logger.info(
            "[%s] tenant=%s source_ip=%s (Safaricom range)",
            callback_name, schema_slug, ip,
        )
    else:
        logger.warning(
            "[%s] tenant=%s source_ip=%s is OUTSIDE Safaricom's callback ranges",
            callback_name, schema_slug, ip,
        )
    return known


def callback_token_ok(callback_name: str, schema_slug: str, token: str | None) -> bool:
    """
    Whether a callback came in on the tenant's real URL. Newer tenants'
    URLs end in a random token (Client.mpesa_callback_token) — a request
    without it, or with the wrong one, is someone guessing from the
    organisation's name. Older tenants have no token, and their URLs are
    accepted as registered. Unknown tenants return True; each view already
    handles those.
    """
    import hmac
    from clients.models import Client

    expected = Client.objects.filter(schema_name=schema_slug).values_list("mpesa_callback_token", flat=True).first()
    if expected is None:
        return True
    ok = hmac.compare_digest(token, expected) if (expected and token) else (not expected and not token)
    if not ok:
        logger.warning("[%s] tenant=%s rejected: callback URL token %s",
                       callback_name, schema_slug, "missing" if not token else "wrong")
        try:
            from lendpoint.common.security_alerts import SecurityAlertService
            SecurityAlertService.alert(f"{callback_name} bad URL token", f"tenant={schema_slug}",
                                       key=f"mpesa-token:{schema_slug}")
        except Exception:
            logger.exception("[%s] security alert failed", callback_name)
    return ok


def format_phone_number(phone_number: str) -> str:
    """
    Standardize phone number to 254XXXXXXXXX format.
    Handles: +254, 254, 0, 07, 7 prefixes
    """
    if not phone_number:
        raise ValueError("Phone number cannot be empty")
    
    # Convert to string and strip whitespace
    phone_number = str(phone_number).strip()
    
    # Remove the '+' prefix if present
    if phone_number.startswith('+'):
        phone_number = phone_number[1:]
    
    # Remove all non-digit characters
    phone_number = ''.join(filter(str.isdigit, phone_number))
    
    # Handle different formats
    if phone_number.startswith('254'):
        # Already in correct format: 254712345678
        pass
    elif phone_number.startswith('0'):
        # Convert: 0712345678 -> 254712345678
        phone_number = '254' + phone_number[1:]
    elif phone_number.startswith('7') or phone_number.startswith('1'):
        # Convert: 712345678 -> 254712345678
        phone_number = '254' + phone_number
    else:
        raise ValueError(f"Invalid phone number format: {phone_number}")
    
    # Validate final length
    if len(phone_number) != 12:
        raise ValueError(f"Invalid phone number length: {phone_number} (expected 12 digits, got {len(phone_number)})")
    
    # Validate it starts with 254
    if not phone_number.startswith('254'):
        raise ValueError(f"Phone number must start with 254: {phone_number}")
    
    return phone_number


# def generate_security_credential(initiator_password: str, public_key_path: str) -> str:
 
#     try:
#         if not public_key_path:
#             raise ValueError("public_key_path is required for security credential generation")
        
#         initiator_password = initiator_password.strip()
        
#         logger.info(f"[M-Pesa] Generating security credential using certificate: {public_key_path}")
        
#         with open(public_key_path, "rb") as key_file:
#             cert_data = key_file.read()
        
#         # Try to load as PEM public key first
#         try:
#             public_key = serialization.load_pem_public_key(cert_data)
#             logger.info("[M-Pesa] Loaded certificate as PEM public key")
#         except Exception:
#             # If that fails, try loading as X.509 certificate
#             from cryptography import x509
#             cert = x509.load_pem_x509_certificate(cert_data)
#             public_key = cert.public_key()
#             logger.info("[M-Pesa] Loaded certificate as X.509 certificate")
        
#         # Encrypt the password using PKCS1v15 padding (M-Pesa requirement)
#         encrypted = public_key.encrypt(
#             initiator_password.encode('utf-8'),
#             padding.PKCS1v15()
#         )
        
#         # Return base64 encoded
#         result = base64.b64encode(encrypted).decode('utf-8')
        
#         logger.info(f"[M-Pesa] Security credential generated successfully")
#         logger.info(f"[M-Pesa]    - Length: {len(result)} characters")
#         logger.info(f"[M-Pesa]    - First 30 chars: {result[:30]}...")
#         logger.info(f"[M-Pesa]    - Last 30 chars: ...{result[-30:]}")
        
#         # Validate the result
#         if len(result) < 200:
#             logger.warning(f"[M-Pesa]  Security credential seems short ({len(result)} chars). Expected 300-500 chars.")
        
#         return result
    
#     except FileNotFoundError:
#         logger.error(f"[M-Pesa]  Public key file not found: {public_key_path}")
#         raise ValueError(f"Certificate file not found: {public_key_path}")
#     except Exception as e:
#         logger.error(f"[M-Pesa]  Security credential generation failed: {e}", exc_info=True)
#         raise


# def validate_security_credential(credential: str) -> bool:
   
#     try:
#         if not credential:
#             logger.error("[M-Pesa] Security credential is empty")
#             return False
        
#         # Check minimum length (encrypted credentials are typically 300-500 chars)
#         if len(credential) < 200:
#             logger.error(f"[M-Pesa] Security credential too short: {len(credential)} chars")
#             return False
        
#         # Verify it's valid base64
#         base64.b64decode(credential)
        
    #     logger.info(f"[M-Pesa] ✅ Security credential validation passed (length: {len(credential)})")
    #     return True
    
    # except Exception as e:
    #     logger.error(f"[M-Pesa] ❌ Security credential validation failed: {e}")
    #     return False