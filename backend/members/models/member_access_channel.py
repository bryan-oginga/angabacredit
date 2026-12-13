from django.db import models
from members.models import Member
from django.utils.timezone import now as timezone_now


class AccessChannel(models.TextChoices):
    USSD = "USSD", "USSD"
    MOBILE = "MOBILE", "Mobile App"
    WEB = "WEB", "Web Portal"
    # API removed as a selectable channel — the platform doesn't offer
    # programmatic/API access to clients, so it's no longer offered as an
    # option. Any pre-existing MemberAccessChannel rows with channel="API"
    # are left in place (harmless — nothing reads/enforces this channel
    # anywhere in the backend) rather than force-deleted.


class MemberAccessChannel(models.Model):
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name="access_channels"
    )

    channel = models.CharField(
        max_length=20,
        choices=AccessChannel.choices
    )

    is_enabled = models.BooleanField(default=False)

    # Governance & audit
    enabled_at = models.DateTimeField(null=True, blank=True)
    disabled_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        if self.pk:
            old = MemberAccessChannel.objects.filter(pk=self.pk).first()
            if old:
                if not old.is_enabled and self.is_enabled:
                    self.enabled_at  = timezone_now()   
                    self.disabled_at = None
                elif old.is_enabled and not self.is_enabled:
                    self.disabled_at = timezone_now()  
        elif self.is_enabled:
            self.enabled_at = timezone_now()            

        super().save(*args, **kwargs)
        
   
 
    class Meta:
        unique_together = ("member", "channel")
        verbose_name = "Client Access Channel"
        verbose_name_plural = "Client Access Channels"



    def __str__(self):
        return f"{self.member} - {self.channel}"
