import base64
import logging
import requests
from datetime import timedelta, datetime
from django.utils import timezone
from django.conf import settings
from system_configs.models.mpesa_access_token import MpesaAccessToken
from system_configs.utils.mpesa_helpers import format_phone_number, generate_security_credential

logger = logging.getLogger(__name__)

class MpesaClient:
    def __init__(self):
        self.session = requests.Session()
        self.base_url = settings.MPESA_BASE_URL
        self.consumer_key = settings.MPESA_CONSUMER_KEY
        self.consumer_secret = settings.MPESA_CONSUMER_SECRET
        self.shortcode = settings.MPESA_SHORTCODE
        self.passkey = getattr(settings, "MPESA_PASSKEY", "")
        self.initiator_name = settings.MPESA_INITIATOR_NAME
        self.b2c_callback_url = settings.MPESA_B2C_CALLBACK_URL
        self.b2c_timeout_url = settings.MPESA_B2C_TIMEOUT_URL
        self.b2c_url = f"{self.base_url}/mpesa/b2c/v1/paymentrequest"
        self.c2b_confirmation_url = getattr(settings, "MPESA_C2B_CONFIRMATION_URL", "")
        self.c2b_validation_url = getattr(settings, "MPESA_C2B_VALIDATION_URL", "")

    # --- 🔐 Auth ---
    def get_access_token(self):
        try:
            url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"
            creds = f"{self.consumer_key}:{self.consumer_secret}"
            encoded = base64.b64encode(creds.encode()).decode()
            headers = {"Authorization": f"Basic {encoded}"}

            response = self.session.get(url, headers=headers)
            response.raise_for_status()
            data = response.json()

            access_token = data["access_token"]
            expires_at = timezone.now() + timedelta(seconds=int(data["expires_in"]) - 60)
            MpesaAccessToken.objects.create(token=access_token, expires_at=expires_at)

            return access_token
        except Exception as e:
            logger.error(f"[M-Pesa] Token fetch failed: {e}", exc_info=True)
            raise

    # --- 📡 C2B ---
    def register_urls(self, short_code, response_type, confirmation_url, validation_url):
        token = self.get_access_token()
        url = (f"{self.base_url}/mpesa/c2b/v1/registerurl" 
               if settings.ENV_TYPE.lower() == "dev" 
               else f"{self.base_url}/mpesa/c2b/v2/registerurl")

        payload = {
            "ShortCode": short_code,
            "ResponseType": response_type,
            "ConfirmationURL": confirmation_url,
            "ValidationURL": validation_url,
        }
        headers = {"Authorization": f"Bearer {token}"}
        response = self.session.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    def simulate_c2b_payment(self, short_code, amount, msisdn, bill_ref_number=""):
        token = self.get_access_token()
        url = f"{self.base_url}/mpesa/c2b/v1/simulate"
        payload = {
            "ShortCode": short_code,
            "CommandID": "ClientPayBillOnline",
            "Amount": amount,
            "Msisdn": msisdn,
            "BillRefNumber": bill_ref_number,
        }
        headers = {"Authorization": f"Bearer {token}"}
        response = self.session.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    # --- 💸 B2C ---
    def send_money(self, phone_number, amount, reference, occasion="Loan Disbursement"):
        try:
            phone_number = format_phone_number(phone_number)
            amount = float(amount)
            if amount <= 0:
                raise ValueError("Amount must be greater than 0")

            token = self.get_access_token()
            payload = {
                "InitiatorName": self.initiator_name,
                "SecurityCredential": generate_security_credential(),
                "CommandID": "BusinessPayment",
                "Amount": amount,
                "PartyA": self.shortcode,
                "PartyB": phone_number,
                "Remarks": f"Loan disbursement - {reference}",
                "QueueTimeOutURL": self.timeout_url,
                "ResultURL": self.callback_url,
                "Occasion": occasion[:100],
            }
            headers = {"Authorization": f"Bearer {token}"}
            response = self.session.post(self.b2c_url, json=payload, headers=headers)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"[M-Pesa] B2C send failed: {e}", exc_info=True)
            raise
