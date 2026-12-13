class LocalizationMixin:
    """
    Adds full localization context to any APIView response.
    Cached per request so DB is hit only once.
    """

    def get_localization(self):
        if not hasattr(self, "_localization"):
            from settings.utils import ensure_localization_settings
            self._localization = ensure_localization_settings()
        return self._localization

    def get_currency_context(self):
        loc = self.get_localization()
        return {
            "country_code":       loc.country_code,
            "country_name":       loc.country_name,
            "currency_code":      loc.currency_code,
            "currency_symbol":    loc.currency_symbol,
            "phone_country_code": loc.phone_country_code,
            "locale":             loc.locale,
            "timezone":           loc.timezone,
            "language":           loc.default_language,
        }
