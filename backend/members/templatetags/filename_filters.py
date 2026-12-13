import os
from django import template

register = template.Library()

@register.filter
def filename(value):
    """
    Returns just the file name from a FileField or path.
    Example: uploads/financial_statements/Mary_Githuku_CV.pdf -> Mary_Githuku_CV.pdf
    """
    if not value:
        return ""
    try:
        # Handle both FileField and plain string
        return os.path.basename(getattr(value, "name", str(value)))
    except Exception:
        return str(value)
