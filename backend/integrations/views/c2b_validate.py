# integrations/views/c2b_callbacks.py
from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
import logging
import json
from finance.models.c2b_transactions import MpesaC2BTransaction

# Use unique logger names
logger = logging.getLogger('integrations.c2b_callback')



@method_decorator(csrf_exempt, name="dispatch")
class MpesaValidationView(View):
    """
    Validation endpoint - M-Pesa calls this FIRST to validate the transaction.
    Return acceptance immediately - validation happens in confirmation.
    """
    
    def dispatch(self, request, *args, **kwargs):
        """Handle HEAD/GET requests"""
        if request.method in ("HEAD", "GET"):
            logger.info("[C2B Validation] Health check: %s", request.method)
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Endpoint active"})
        return super().dispatch(request, *args, **kwargs)
    
    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body.decode())
            logger.info("="*80)
            logger.info("[C2B Validation] VALIDATION REQUEST")
            logger.info("[C2B Validation] Data: %s", json.dumps(data, indent=2))
            logger.info("="*80)
            
            # Always accept - we'll validate in confirmation
            return JsonResponse({
                "ResultCode": 0,
                "ResultDesc": "Accepted"
            })
            
        except Exception as e:
            logger.error("[C2B Validation] Error: %s", str(e), exc_info=True)
            # Always accept even on error
            return JsonResponse({
                "ResultCode": 0,
                "ResultDesc": "Accepted"
            })

