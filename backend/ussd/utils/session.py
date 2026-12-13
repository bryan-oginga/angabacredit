# backend/ussd/utils.py

from django.core.cache import cache

SESSION_PREFIX = "ussd_session"

def get_session(session_id: str) -> dict:
    """Retrieve session data from cache"""
    return cache.get(f"{SESSION_PREFIX}:{session_id}", {})

def set_session(session_id: str, data: dict, timeout: int = 300):
    """Save session data to cache"""
    cache.set(f"{SESSION_PREFIX}:{session_id}", data, timeout=timeout)
