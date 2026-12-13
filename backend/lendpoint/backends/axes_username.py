def get_axes_username(request, credentials):
    """
    AXES_USERNAME_CALLABLE.

    django-axes' own default (AXES_USERNAME_FORM_FIELD, which falls back to
    AUTH_USER_MODEL.USERNAME_FIELD i.e. "email") only matches ONE of this
    app's two real login call sites:
      - Django's stock AuthenticationForm (super-admin panel login) always
        calls authenticate(request, username=..., password=...) — the
        literal string "username", regardless of USERNAME_FIELD.
      - PINOrPasswordBackend's own docstring: SimpleJWT's
        TokenObtainSerializer.validate() calls authenticate() with the
        credential under USERNAME_FIELD itself, i.e. email=....

    Without this, axes silently tracks IP-only lockouts on whichever path
    doesn't match its single configured field — the exact "control exists,
    looks wired, isn't" failure mode this whole audit pass is about — so
    check both keys explicitly instead of relying on the single default.
    """
    return credentials.get("username") or credentials.get("email")
