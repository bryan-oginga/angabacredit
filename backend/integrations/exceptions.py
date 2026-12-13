class IntegrationNotConfigured(Exception):
    """
    Raised when a tenant attempts an operation that requires a third-party
    integration (SMS, M-Pesa, USSD, Bank, …) that has not been configured
    for their organization.

    Tenant operations must NEVER fall back to system/platform credentials —
    this exception is the explicit signal to surface a clear "set this up in
    Integrations" error instead of silently using someone else's keys.
    """

    def __init__(self, integration, message=None):
        self.integration = integration
        super().__init__(
            message or f"{integration} is not configured for this organization. "
                       f"Set it up under Integrations before using this feature."
        )
