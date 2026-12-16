"""
Centenary Bank (Uganda) — ready to wire, not connectable yet.

Centenary publishes no developer API. Corporate integration (host-to-host /
API on its core banking platform) is agreed with the bank, which then issues
the specification and credentials. Until we have that, this provider is
listed as `available = False`: lenders see Centenary on the setup page and
can ask us to connect it, and nothing can be saved against it.

To wire it once Centenary sends the spec:
  1. Set `fields` to the credentials they issue (the ones below are the usual
     shape — confirm the names), and `capabilities` to what they offer:
       credit notifications pushed to us  → "collections"  (verify_webhook, parse_webhook)
       a statement / transactions API     → "collections_poll" (poll_incoming)
       transfers out                       → "payout_bank" and/or "payout_mobile"
                                             (send_money, parse_payout_callback, check_payout)
  2. Implement those methods; each must return the shared shapes in
     banking.providers.base (IncomingPayment, PayoutResult). Posting to
     loans, Suspense, the books and the receipt SMS are already handled.
  3. Set `available = True`, and add tests next to banking/tests/test_absa.py
     using a recorded sample of Centenary's real payloads.
No model or migration change is needed.
"""
from banking.providers.base import BankProvider, Field, ProviderError


class CentenaryProvider(BankProvider):
    key = "centenary"
    name = "Centenary Bank"
    short_name = "Centenary Bank"
    kind = "bank"
    countries = ["UG"]
    available = False
    description = "Repayments into your Centenary account posted to loans; loan payouts. Connected with the bank."
    capabilities = frozenset()
    fields = [
        Field("environment", "Environment", type="choice", choices=[("test", "Test"), ("live", "Live")],
              default="test"),
        Field("api_base_url", "API address", help="Given by Centenary with the API specification"),
        Field("client_id", "Client ID"),
        Field("client_secret", "Client secret", type="secret"),
    ]
    setup_steps = [
        "Ask your Centenary relationship manager for corporate API / host-to-host access on your collections "
        "account, and for the technical specification.",
        "Send us the specification: we wire it in (no change to your data).",
        "Enter the credentials Centenary issues here, then the notification URL we show you goes to Centenary.",
    ]

    def test_connection(self):
        raise ProviderError("Centenary isn't wired yet — we need Centenary's API specification first.")
