"""
Make an MTN MoMo sandbox API user and key for one product subscription.

    python manage.py momo_sandbox_user <subscription key> [--host api.example.com]

Run it once per product (Collection, Disbursement) with that product's
subscription key from momodeveloper.mtn.com → Profile, then paste the key,
the API user and the API key it prints into Integrations → Bank → MTN MoMo
(environment: Sandbox). Live users and keys come from MTN's partner portal.
"""
import uuid

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from banking.providers.mtn_momo import BASE_URLS, TIMEOUT


class Command(BaseCommand):
    help = "Create an MTN MoMo sandbox API user and API key."

    def add_arguments(self, parser):
        parser.add_argument("subscription_key", help="The product's Primary key from momodeveloper.mtn.com")
        parser.add_argument("--host", default="", help="Callback host (default: the API domain)")

    def handle(self, subscription_key, host, **options):
        base = BASE_URLS["sandbox"]
        host = host or getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
        user = str(uuid.uuid4())
        headers = {"Ocp-Apim-Subscription-Key": subscription_key, "Content-Type": "application/json"}
        try:
            resp = requests.post(f"{base}/v1_0/apiuser", json={"providerCallbackHost": host},
                                 headers={**headers, "X-Reference-Id": user}, timeout=TIMEOUT)
            if resp.status_code != 201:
                raise CommandError(f"MTN refused the API user (HTTP {resp.status_code}): {resp.text[:300]}")
            resp = requests.post(f"{base}/v1_0/apiuser/{user}/apikey", headers=headers, timeout=TIMEOUT)
            if resp.status_code != 201:
                raise CommandError(f"MTN refused the API key (HTTP {resp.status_code}): {resp.text[:300]}")
        except requests.RequestException as e:
            raise CommandError(f"Couldn't reach the MTN sandbox: {e}")
        self.stdout.write(self.style.SUCCESS("Sandbox API user created."))
        self.stdout.write(f"  API user: {user}")
        self.stdout.write(f"  API key:  {resp.json().get('apiKey')}")
        self.stdout.write("Enter these with the same subscription key under Integrations → Bank → MTN MoMo.")
