from django.db.models.signals import post_save
from django.dispatch import receiver
from ..models.loan_application import LoanApplication

@receiver(post_save, sender=LoanApplication)
def ensure_application_ref(sender, instance, created, **kwargs):
    if created and not instance.application_ref:
        instance.application_ref = f"FLP-{instance.pk:05}"
        instance.save(update_fields=["application_ref"])

