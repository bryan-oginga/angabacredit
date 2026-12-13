from django.db import models

class ActiveMemberManager(models.Manager):
    """Manager that excludes soft-deleted members"""
    def get_queryset(self):
        return super().get_queryset().filter(is_activated=True)