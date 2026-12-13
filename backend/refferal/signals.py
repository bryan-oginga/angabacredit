from django.db.models.signals import post_save
from django.dispatch import receiver

from invoicing.models import Invoice
from refferal.services import credit_referral_reward_if_eligible


@receiver(post_save, sender=Invoice)
def credit_referral_on_invoice_paid(sender, instance, **kwargs):
    credit_referral_reward_if_eligible(instance)
