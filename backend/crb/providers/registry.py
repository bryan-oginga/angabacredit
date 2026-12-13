"""
Every credit bureau LendPoint knows about. Add a bureau: write its CRBProvider
subclass and list it here — no model or migration change.
"""
from crb.providers.creditinfo import CreditinfoProvider
from crb.providers.metropol import MetropolProvider
from crb.providers.transunion import TransUnionProvider

# Real bureaus only. The old sample "Demo bureau" is no longer listed in any
# workspace; for keyless dev use the Metropol simulator (manage.py metropol_sim).
PROVIDERS = {cls.key: cls for cls in (MetropolProvider, TransUnionProvider, CreditinfoProvider)}


def get_provider_class(key):
    return PROVIDERS.get(key)


def all_providers():
    return list(PROVIDERS.values())


def known_keys():
    """Provider keys that still exist, for hiding connections to removed bureaus."""
    return list(PROVIDERS)
