from django.core.cache import cache
from django.db import connection
from integrations.models.ussd_configs import USSDProviderConfig

class TenantTelecomService:
    CACHE_KEY = "tenant_ussd_config"

    @classmethod
    def get_ussd_code(cls):
        # Redis is shared platform-wide — it has no concept of the Postgres
        # tenant schema. A flat cache key here meant every tenant read/wrote
        # the SAME cached value, so whichever tenant's request last
        # populated it (even with None) silently determined what every
        # OTHER tenant got for the next hour. Must include the schema.
        cache_key = f"{cls.CACHE_KEY}:{connection.schema_name}"
        cached = cache.get(cache_key)
        if cached:
            return cached

        config = (USSDProviderConfig.objects.filter(is_active=True)
            .only("ussd_code")
            .first()
        )

        ussd = config.ussd_code if config else None
        cache.set(cache_key, ussd, 3600)
        return ussd
