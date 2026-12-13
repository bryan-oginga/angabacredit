import os
import base64
import logging
import requests
import time
import uuid
from django.db import connection
from integrations.utils.mpesa_helpers import format_phone_number
from integrations.models.mpesa_config import TenantMpesaConfig as MpesaConfig
from lendpoint.common.masking import mask_phone
import base64
import logging
from datetime import datetime
 

logger = logging.getLogger('integrations')


class MpesaClient:
    def __init__(self, config):
        """
        config: MpesaConfig instance (tenant-specific)
        """
        self.session = requests.Session()
        self.config = config
        self.base_url = config.base_url
        self.consumer_key = config.consumer_key
        self.consumer_secret = config.consumer_secret
        self.shortcode = config.shortcode
        self.is_till = getattr(config, "is_till", False)
        self.passkey = config.passkey
        self.initiator_name = config.initiator_name
        self.initiator_password = config.initiator_password  
        self.security_credential = config.security_credential
        self.callback_url = config.b2c_callback_url
        self.timeout_url = config.b2c_timeout_url
        self.confirmation_url = config.c2b_confirmation_url
        self.validation_url = config.c2b_validation_url
        self.b2c_payment_url = config.b2c_payment_url
        self.c2b_register_url = config.c2b_register_url

        self.stk_push_url    = config.stk_push_url
        self.stk_callback_url = config.stk_callback_url
        self.stk_passkey     = config.stk_passkey

        
    def get_current_schema(self):
        """Get current tenant schema name"""
        return getattr(connection, "schema_name", "public")

  

    def _token_cache_key(self):
        import hashlib
        digest = hashlib.sha256(f"{self.base_url}|{self.consumer_key}".encode()).hexdigest()[:24]
        return f"mpesa:token:{digest}"

    def get_access_token(self):
        """Get M-Pesa access token — cached for its lifetime (~1h, minus a
        margin). Fetching one per call made the app's status polling hit
        Safaricom's OAuth endpoint every few seconds, which it answers with
        403 Forbidden."""
        from django.core.cache import cache

        current_schema = self.get_current_schema()
        cache_key = self._token_cache_key()
        cached = cache.get(cache_key)
        if cached:
            return cached

        try:
            url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"
            creds = f"{self.consumer_key}:{self.consumer_secret}"
            encoded = base64.b64encode(creds.encode()).decode()
            headers = {"Authorization": f"Basic {encoded}"}

            logger.info(f"[M-Pesa] Requesting access token for schema: {current_schema}")
            response = self.session.get(url, headers=headers, timeout=30)
            response.raise_for_status()
            data = response.json()

            access_token = data["access_token"]
            try:
                lifetime = int(data.get("expires_in") or 3599)
            except (TypeError, ValueError):
                lifetime = 3599
            cache.set(cache_key, access_token, timeout=max(lifetime - 120, 60))
            logger.info(f"[M-Pesa]  Access token obtained")
            return access_token

        except requests.exceptions.RequestException as e:
            error_msg = f"HTTP request failed: {e}"
            logger.error(f"[M-Pesa] Token fetch failed: {error_msg}")
            raise Exception(error_msg)
        except Exception as e:
            error_msg = f"Token generation failed: {e}"
            logger.error(f"[M-Pesa]Token fetch failed: {error_msg}")
            raise Exception(error_msg)

    def send_money(self, phone_number, amount, reference, occasion="Loan Disbursement"):
        """Send money via M-Pesa B2C"""
        if self.is_till:
            # Buy Goods tills only collect; B2C needs a paybill/B2C shortcode.
            raise ValueError(
                "A till number can't send money. Add an M-Pesa paybill for disbursements."
            )
        current_schema = self.get_current_schema()
        logger.info(f"[M-Pesa] ========== STARTING B2C PAYMENT ==========")
        logger.info(f"[M-Pesa] Schema: {current_schema}")

        try:
            # Validate and format inputs
            phone_number = format_phone_number(phone_number)
            amount = float(amount)
            if amount <= 0:
                raise ValueError("Amount must be greater than 0")

            logger.info(f"[M-Pesa] Amount: KES {amount}")
            logger.info(f"[M-Pesa] Recipient: {mask_phone(phone_number)}")
            logger.info(f"[M-Pesa] Reference: {reference}")

            # Get access token
            token = self.get_access_token()

            security_credential = self.security_credential
            
            # Generate unique conversation ID
            unique_conversation_id = str(uuid.uuid4())
            logger.info(f"[M-Pesa] OriginatorConversationID: {unique_conversation_id}")

            # Build payload
            payload = {
                'OriginatorConversationID': unique_conversation_id,
                "InitiatorName": self.initiator_name,
                "SecurityCredential": security_credential,
                "CommandID": "BusinessPayment",
                # round, don't truncate — a caller passing a non-integer KES
                # amount should have it rounded to the nearest shilling, not
                # silently short-paid by up to 99 cents.
                "Amount": round(amount),
                "PartyA": self.shortcode,
                "PartyB": phone_number,
                "Remarks": f"Loan disbursement - {reference}",
                "QueueTimeOutURL": self.timeout_url,
                "ResultURL": self.callback_url,
                "Occassion": occasion[:100],  
            }

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }

            logger.info(f"[M-Pesa] B2C Request Configuration:")
            logger.info(f"  - URL: {self.b2c_payment_url}")
            logger.info(f"  - Initiator: {self.initiator_name}")
            logger.info(f"  - PartyA (Shortcode): {self.shortcode}")
            logger.info(f"  - PartyB (Phone): {mask_phone(phone_number)}")
            logger.info(f"  - CommandID: BusinessPayment")
            # Never log SecurityCredential, even partially/redacted — it's the
            # decrypted B2C authorization secret and logs are far less
            # protected than the encrypted-at-rest DB column it comes from.

            logger.info(f"[M-Pesa] Sending B2C request to M-Pesa...")
            response = self.session.post(
                self.b2c_payment_url, 
                json=payload, 
                headers=headers, 
                timeout=30
            )

            logger.info(f"[M-Pesa] Response Status: {response.status_code}")
            logger.info(f"[M-Pesa] Response Body: {response.text}")

            response.raise_for_status()
            result = response.json()

            response_code = result.get("ResponseCode", "")
            response_description = result.get("ResponseDescription", "")

            if response_code == "0":
                logger.info(f"[M-Pesa]  B2C request ACCEPTED")
                logger.info(f"[M-Pesa] ConversationID: {result.get('ConversationID')}")
                logger.info(f"[M-Pesa] ========== B2C PAYMENT COMPLETE ==========")
                return {
                    "status": "SUCCESS",
                    "response": result,
                    "transaction_id": result.get("ConversationID"),
                    "originator_conversation_id": result.get("OriginatorConversationID"),
                    "response_code": response_code,
                    "response_description": response_description,
                }
            else:
                logger.error(f"[M-Pesa]  B2C request REJECTED: {response_description}")
                logger.info(f"[M-Pesa] ========== B2C PAYMENT FAILED ==========")
                return {
                    "status": "FAILED",
                    "response": result,
                    "error": response_description,
                    "response_code": response_code,
                }

        except requests.exceptions.RequestException as e:
            error_msg = f"HTTP request failed: {str(e)}"
            logger.error(f"[M-Pesa]  B2C send failed: {error_msg}")
            return {
                "status": "FAILED", 
                "error": error_msg, 
                "exception_type": "RequestException"
            }
        except ValueError as e:
            error_msg = f"Invalid input: {str(e)}"
            logger.error(f"[M-Pesa]  B2C send failed: {error_msg}")
            return {
                "status": "FAILED", 
                "error": error_msg, 
                "exception_type": "ValueError"
            }
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            logger.error(f"[M-Pesa]  B2C send failed: {error_msg}", exc_info=True)
            return {
                "status": "FAILED", 
                "error": error_msg, 
                "exception_type": type(e).__name__
            }

    def register_c2b_urls(self, max_retries=3):
        """
        Register C2B URLs with M-Pesa with retry logic
        """
        current_schema = self.get_current_schema()
        logger.info(f"[M-Pesa] Registering C2B URLs for schema: {current_schema}")

        last_error = None
        
        for attempt in range(max_retries):
            try:
                token = self.get_access_token()
                url = self.c2b_register_url

                payload = {
                    "ShortCode": self.shortcode,
                    "ResponseType": "Completed",
                    "ConfirmationURL": self.confirmation_url,
                    "ValidationURL": self.validation_url,
                }

                headers = {
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                }

                logger.info(f"[M-Pesa] Attempt {attempt + 1}/{max_retries}")
                logger.info(f"[M-Pesa] Register URL endpoint: {url}")
                logger.info(f"[M-Pesa] Shortcode: {self.shortcode}")

                response = self.session.post(url, json=payload, headers=headers, timeout=30)

                logger.info(f"[M-Pesa] Response Status: {response.status_code}")
                logger.info(f"[M-Pesa] Response Text: {response.text}")

                if response.status_code == 500:
                    try:
                        error_data = response.json()
                        error_code = error_data.get("errorCode", "")
                        error_message = error_data.get("errorMessage", "")
                        
                        if error_code == "500.002.1001":
                            logger.warning(f"[M-Pesa] M-Pesa internal error (attempt {attempt + 1}): {error_message}")
                            last_error = f"M-Pesa internal error: {error_message}"
                        else:
                            last_error = f"M-Pesa error: {error_message} (Code: {error_code})"
                            logger.error(f"[M-Pesa] {last_error}")
                    except:
                        last_error = f"M-Pesa returned 500 error"
                        logger.error(f"[M-Pesa] {last_error}")
                    
                    if attempt < max_retries - 1:
                        wait_time = (attempt + 1) * 3
                        logger.info(f"[M-Pesa] Retrying in {wait_time} seconds...")
                        time.sleep(wait_time)
                        continue
                    else:
                        raise Exception(last_error)

                response.raise_for_status()
                data = response.json()

                response_code = data.get("ResponseCode", "")
                if response_code in ["0", "00000000"]:
                    logger.info(f"[M-Pesa]  C2B URLs registered successfully for {current_schema}")
                    return data
                
                error_code = data.get("errorCode", "")
                if error_code == "500.003.1001":
                    logger.warning(f"[M-Pesa] URLs already registered for {current_schema}")
                    return data
                
                error_msg = data.get("errorMessage") or data.get("ResponseDescription") or str(data)
                logger.error(f"[M-Pesa] Registration failed: {error_msg}")
                raise Exception(error_msg)

            except requests.exceptions.RequestException as e:
                last_error = str(e)
                logger.error(f"[M-Pesa] HTTP error (attempt {attempt + 1}): {last_error}")
                
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 3
                    logger.info(f"[M-Pesa] Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                    continue
                else:
                    raise Exception(f"HTTP request failed after {max_retries} attempts: {last_error}")
                    
            except Exception as e:
                last_error = str(e)
                logger.error(f"[M-Pesa] Error (attempt {attempt + 1}): {last_error}", exc_info=True)
                
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 3
                    logger.info(f"[M-Pesa] Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                    continue
                else:
                    raise Exception(f"Registration failed after {max_retries} attempts: {last_error}")

        raise Exception(f"Registration failed. Last error: {last_error}")

    def simulate_c2b_payment(self, amount, msisdn, bill_ref_number="", shortcode=None):
        current_schema = self.get_current_schema()
        logger.info(f"[M-Pesa] Simulating C2B payment in schema: {current_schema}")

        try:
            token = self.get_access_token()
            url = f"{self.base_url}/mpesa/c2b/v1/simulate"
            payload = {
                "ShortCode": shortcode or self.shortcode, 
                "CommandID": "CustomerBuyGoodsOnline" if self.is_till else "CustomerPayBillOnline",
                "Amount": amount,
                "Msisdn": msisdn,
                "BillRefNumber": bill_ref_number,
            }
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }

            logger.info(f"[M-Pesa] Simulating payment: {amount} from {msisdn}")
            response = self.session.post(url, json=payload, headers=headers, timeout=30)

            logger.info(f"[M-Pesa] Simulation Response Status: {response.status_code}")
            logger.info(f"[M-Pesa] Simulation Response: {response.text}")

            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"[M-Pesa] C2B simulation failed for schema {current_schema}: {e}")
            raise
 
    def stk_push_request(self,phone_number: str,amount,account_reference: str,transaction_desc: str = "Loan Repayment",) -> dict:
        """
        Initiate a Lipa Na M-Pesa Online (STK Push) request.
    
        Docs:
            https://developer.safaricom.co.ke/APIs/MpesaExpressSimulate
    
        Args:
            phone_number:       Customer phone (will be formatted to 254XXXXXXXXX)
            amount:             Amount to collect (will be cast to int)
            account_reference:  Displayed on the M-Pesa prompt (e.g. loan ref "LN-000123")
            transaction_desc:   Short description shown to customer
    
        Returns:
            dict with keys: ResponseCode, MerchantRequestID, CheckoutRequestID,
                            ResponseDescription, CustomerMessage
    
        Raises:
            Exception on HTTP / auth failure (let caller decide retry logic)
        """
        current_schema = self.get_current_schema()
        phone_number   = format_phone_number(phone_number)
        amount         = int(float(amount))
    
        if amount <= 0:
            raise ValueError("STK push amount must be greater than zero.")
    
        logger.info(
            "[M-Pesa STK] Initiating push | schema=%s | phone=%s | amount=%s | ref=%s",
            current_schema, mask_phone(phone_number), amount, account_reference,
        )
    
        token     = self.get_access_token()
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    
        # Business Short Code + Passkey + Timestamp → Base64
        raw_password = f"{self.shortcode}{self.stk_passkey}{timestamp}"
        password     = base64.b64encode(raw_password.encode()).decode()
    
        payload = {
            "BusinessShortCode": self.shortcode,
            "Password":          password,
            "Timestamp":         timestamp,
            # Buy Goods: BusinessShortCode is the store number, PartyB the till.
            "TransactionType":   "CustomerBuyGoodsOnline" if self.is_till else "CustomerPayBillOnline",
            "Amount":            amount,
            "PartyA":            phone_number,
            "PartyB":            (self.config.till_number or self.shortcode) if self.is_till else self.shortcode,
            "PhoneNumber":       phone_number,
            "CallBackURL":       self.stk_callback_url,
            "AccountReference":  account_reference[:12],   # M-Pesa limit
            "TransactionDesc":   transaction_desc[:13],    # M-Pesa limit
        }
    
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type":  "application/json",
        }
    
        logger.info("[M-Pesa STK] POST → %s", self.stk_push_url)
        response = self.session.post(
            self.stk_push_url, json=payload, headers=headers, timeout=30
        )
        logger.info(
            "[M-Pesa STK] Response %s: %s", response.status_code, response.text
        )
        response.raise_for_status()
        return response.json()  
    def query_stk_status(self, checkout_request_id: str) -> dict:
        """
        STK Push Query — ask M-Pesa directly for a push's result.

        The STK callback is fire-once and can arrive late or not at all;
        integrations.services.stk_status uses this to settle a push the
        mobile app has been polling on for too long. A still-pending push
        often comes back as an error body (errorCode 500.001.1001) with no
        ResultCode, so callers must treat a missing ResultCode as
        inconclusive. The response has no MpesaReceiptNumber, so a success
        here is never credited — only the callback credits a repayment.

        Docs: https://developer.safaricom.co.ke/APIs/MpesaExpressQuery
        """
        current_schema = self.get_current_schema()
        token = self.get_access_token()
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        raw_password = f"{self.shortcode}{self.stk_passkey}{timestamp}"
        password = base64.b64encode(raw_password.encode()).decode()

        payload = {
            "BusinessShortCode": self.shortcode,
            "Password":          password,
            "Timestamp":         timestamp,
            "CheckoutRequestID": checkout_request_id,
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type":  "application/json",
        }

        url = f"{self.base_url}/mpesa/stkpushquery/v1/query"
        logger.info(
            "[M-Pesa STK Query] POST → %s | schema=%s | checkout=%s",
            url, current_schema, checkout_request_id,
        )
        response = self.session.post(url, json=payload, headers=headers, timeout=15)
        logger.info("[M-Pesa STK Query] Response %s: %s", response.status_code, response.text)
        try:
            return response.json()
        except ValueError:
            response.raise_for_status()
            raise
