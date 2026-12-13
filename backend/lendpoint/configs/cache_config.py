# cache_config.py
import os

# ✅ Redis URL from env with proper localhost fallback for development
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")  # Changed from redis:6379 to 127.0.0.1:6379

# ✅ Django Cache Configuration with error handling
CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': REDIS_URL,
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'CONNECTION_POOL_KWARGS': {
                'max_connections': 10,
                'retry_on_timeout': True,
                'socket_connect_timeout': 5,  # 5 second timeout
                'socket_timeout': 5,
            },
            'IGNORE_EXCEPTIONS': True,  # Don't crash if Redis is unavailable
        },
        'KEY_PREFIX': 'lendpoint',
        'TIMEOUT': 300,  # 5 minutes
    }
}

# ✅ Fallback cache configuration (if Redis is not available)
# You can switch to this in development if Redis issues persist
FALLBACK_CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'cache_table',
    }
}

# ✅ Or use dummy cache for development (no caching)
DUMMY_CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
    }
}

# ✅ Session Settings (cached sessions)
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'
SESSION_CACHE_ALIAS = 'default'
SESSION_COOKIE_AGE = 86400    # 1 hour