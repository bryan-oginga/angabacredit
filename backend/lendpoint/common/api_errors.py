"""
DRF exception handler (REST_FRAMEWORK["EXCEPTION_HANDLER"]).

Known errors (validation, permission, not found…) are DRF's own. Anything
unexpected used to reach the browser as Django's HTML 500 page, which no screen
can read, so staff only saw "Failed to …". It now returns JSON with a short
reference, and the traceback is logged under that reference:

    docker compose logs web | grep -A40 <reference>
"""
import logging
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.serializers import as_serializer_error
from rest_framework.views import exception_handler, set_rollback

logger = logging.getLogger("lendpoint.api_errors")


def server_error(exc, where=""):
    """Log exc with a new reference; the payload to answer with. Never the exception's own text."""
    ref = uuid.uuid4().hex[:8].upper()
    logger.error("[API ERROR %s] %s: %s", ref, where, exc, exc_info=exc)
    message = f"The system hit a server error. Send support this reference: {ref}"
    return {"success": False, "message": message, "detail": message, "error_ref": ref}


def handler(exc, context):
    if isinstance(exc, DjangoValidationError):      # a model's own rules, raised on save
        exc = ValidationError(as_serializer_error(exc))
    response = exception_handler(exc, context)
    if response is not None or settings.DEBUG:
        return response
    set_rollback()
    request = context.get("request")
    where = f"{getattr(request, 'method', '')} {getattr(request, 'path', '')} ({context.get('view').__class__.__name__})"
    return Response(server_error(exc, where), status=500)
