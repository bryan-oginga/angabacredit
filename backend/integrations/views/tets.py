from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django_tenants.utils import get_tenant_model, schema_context
import logging
import json
from django.db import connection,transaction
from finance.models.c2b_transactions import MpesaC2BTransaction

logger = logging.getLogger('integrations.repayment_callback')


@method_decorator(csrf_exempt, name="dispatch")
class MpesaConfirmationView(View):
    def post(self, request, *args, **kwargs):
        try:
            # Parse the incoming callback data
            callback_data = json.loads(request.body.decode())
            logger.info(f"[M-Pesa] Confirmation request: {json.dumps(callback_data, indent=2)}")
            
            # Extract transaction details
            trans_id = callback_data.get('TransID')
            trans_time = callback_data.get('TransTime')
            business_short_code = callback_data.get('BusinessShortCode')
            bill_ref_number = callback_data.get('BillRefNumber')
            
            # Determine which tenant schema to use based on business_short_code
            # You'll need to implement your own logic here
            schema_name = connection.schema_name
            
            if not schema_name:
                logger.error(f"[M-Pesa] Could not determine tenant schema ")
                return JsonResponse({
                    "ResultCode": 1,
                    "ResultDesc": "Invalid business short code"
                })
            
            # Switch to tenant schema and update/create transaction
            with schema_context(schema_name):
                # Try to find existing transaction by trans_time, amount, and msisdn
                # (since trans_id is not set during simulation)
                msisdn = callback_data.get('MSISDN', '').replace(' ', '')
                trans_amount = callback_data.get('TransAmount')
                
                # First try to find by TransID if it exists
                transaction = None
                if trans_id:
                    transaction = MpesaC2BTransaction.objects.filter(
                        trans_id=trans_id
                    ).first()
                
                # If not found, try to find by matching time, amount, and phone
                if not transaction:
                    transaction = MpesaC2BTransaction.objects.filter(
                        trans_time=trans_time,
                        trans_amount=trans_amount,
                        msisdn__contains=msisdn[-3:],  # Match last 3 digits
                        status='completed',
                        trans_id__isnull=True  # Only update if trans_id not yet set
                    ).order_by('-created_at').first()
                
                if transaction:
                    # Update existing transaction with callback data
                    transaction.trans_id = trans_id
                    transaction.third_party_trans_id = callback_data.get('ThirdPartyTransID', '')
                    transaction.invoice_number = callback_data.get('InvoiceNumber')
                    transaction.org_account_balance = callback_data.get('OrgAccountBalance')
                    transaction.first_name = callback_data.get('FirstName')
                    transaction.middle_name = callback_data.get('MiddleName')
                    transaction.last_name = callback_data.get('LastName')
                    transaction.is_validated = True
                    transaction.validation_response = json.dumps(callback_data)
                    transaction.save()
                    
                    logger.info(f"[M-Pesa] Updated transaction {transaction.id} with TransID: {trans_id}")
                else:
                    # Create new transaction if not found (callback came before simulation)
                    transaction = MpesaC2BTransaction.objects.create(
                        trans_id=trans_id,
                        third_party_trans_id=callback_data.get('ThirdPartyTransID', ''),
                        transaction_type=callback_data.get('TransactionType'),
                        trans_amount=trans_amount,
                        trans_time=trans_time,
                        business_short_code=business_short_code,
                        bill_ref_number=bill_ref_number,
                        invoice_number=callback_data.get('InvoiceNumber'),
                        org_account_balance=callback_data.get('OrgAccountBalance'),
                        msisdn=msisdn,
                        first_name=callback_data.get('FirstName'),
                        middle_name=callback_data.get('MiddleName'),
                        last_name=callback_data.get('LastName'),
                        status='completed',
                        is_validated=True,
                        validation_response=json.dumps(callback_data)
                    )
                    
                    logger.info(f"[M-Pesa] Created new transaction {transaction.id} with TransID: {trans_id}")
            
            # Return success response to M-Pesa
            return JsonResponse({
                "ResultCode": 0,
                "ResultDesc": "Confirmation received successfully"
            })
            
        except json.JSONDecodeError as e:
            logger.error(f"[M-Pesa] Invalid JSON in callback: {str(e)}")
            return JsonResponse({
                "ResultCode": 1,
                "ResultDesc": "Invalid JSON format"
            })
        except Exception as e:
            logger.error(f"[M-Pesa] Error processing callback: {str(e)}", exc_info=True)
            return JsonResponse({
                "ResultCode": 1,
                "ResultDesc": f"Processing error: {str(e)}"
            })
