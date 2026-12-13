from django.db import models


class DeviceToken(models.Model):
    """
    A mobile device's Expo push token, so push_service.push_notification()
    can deliver a real OS-level push (FCM/APNs, via Expo's push API) in
    addition to the existing in-app row + WebSocket push. user_id mirrors
    InAppNotification's own convention (the AUTH_USER_MODEL id, not a
    TenantUser FK) so both models stay queryable the same way from
    push_notification()'s single user_id argument.

    unique=True on token: the same physical device reinstalling the app
    or a different member signing in on a shared device must not end up
    with two active rows silently both receiving push for two different
    accounts — register_device() upserts on token instead of inserting.
    """

    class Platform(models.TextChoices):
        IOS = "ios", "iOS"
        ANDROID = "android", "Android"

    user_id = models.IntegerField(db_index=True)
    token = models.CharField(max_length=255, unique=True, db_index=True)
    platform = models.CharField(max_length=10, choices=Platform.choices)
    is_active = models.BooleanField(default=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "device_tokens"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["user_id", "is_active"]),
        ]

    def __str__(self):
        return f"{self.platform} token for user={self.user_id} ({'active' if self.is_active else 'inactive'})"
