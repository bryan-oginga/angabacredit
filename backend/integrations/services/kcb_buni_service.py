import base64
import logging
import requests
from django.db import connection

logger = logging.getLogger('integrations')


class BuniClient:
    def __init__(self, config):
        """
        config: TenantKcbBuniConfig instance (tenant-specific)
        """
        self.session = requests.Session()
        self.config = config
        self.base_url = config.base_url
        self.consumer_key = config.consumer_key
        self.consumer_secret = config.consumer_secret

    def get_current_schema(self):
        """Get current tenant schema name"""
        return getattr(connection, "schema_name", "public")

    def get_access_token(self):
        """
        Get a KCB Buni OAuth2 access token via the client-credentials grant.

        Docs (confirmed against KCB's own portal):
            POST {base_url}/token?grant_type=client_credentials
            Authorization: Basic base64(consumer_key:consumer_secret)
        """
        current_schema = self.get_current_schema()

        try:
            url = f"{self.base_url}/token"
            creds = f"{self.consumer_key}:{self.consumer_secret}"
            encoded = base64.b64encode(creds.encode()).decode()
            headers = {"Authorization": f"Basic {encoded}"}
            params = {"grant_type": "client_credentials"}

            logger.info(f"[KCB Buni] Requesting access token for schema: {current_schema}")
            response = self.session.post(url, headers=headers, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()

            access_token = data["access_token"]
            expires_in = int(data.get("expires_in", 3600))
            logger.info("[KCB Buni] Access token obtained")
            return access_token, expires_in

        except requests.exceptions.RequestException as e:
            error_msg = f"HTTP request failed: {e}"
            logger.error(f"[KCB Buni] Token fetch failed: {error_msg}")
            raise Exception(error_msg)
        except Exception as e:
            error_msg = f"Token generation failed: {e}"
            logger.error(f"[KCB Buni] Token fetch failed: {error_msg}")
            raise Exception(error_msg)
