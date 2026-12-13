# from django.db.models.signals import post_save
# from django.dispatch import receiver
# from django.db import connection
# from finance.models.c2b_transactions import MpesaC2BTransaction
# from finance.task_handlers.record_ledger import record_repayment_ledger
# import logging

# logger = logging.getLogger('finance.record_statement')

# @receiver(post_save, sender=MpesaC2BTransaction)
# def handle_repayment(sender, instance, created, **kwargs):
#     if created:
#         schema_name = connection.schema_name
#         record_repayment_ledger.delay(str(instance.id), schema_name)
#         logger.info(f"[SIGNAL] Queued ledger task for Tx: {instance.id} on schema {schema_name}")
