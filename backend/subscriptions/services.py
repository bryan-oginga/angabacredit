from datetime import timedelta
from django.utils import timezone
from subscriptions.models import ClientSubscription, SubscriptionPlan

class SubscriptionService:

    def get_current(self, client):
        return getattr(client, "subscription", None)

    def ensure_trial(self, client):
        if hasattr(client, 'subscription'):
            return client.subscription

        trial_plan = SubscriptionPlan.objects.filter(
            is_trial=True,
            is_active=True
        ).first()

        if not trial_plan:
            raise RuntimeError("Trial plan missing")

        start = timezone.now().date()
        end = start + timedelta(days=trial_plan.duration_days)

        return ClientSubscription.objects.create(
            client=client,
            plan=trial_plan,
            start_date=start,
            end_date=end,
            next_billing_date=end,
            is_trial=True,
            subscription_status='active'
        )

    def activate_paid_plan(self, client, plan):
        subscription = self.get_current(client)
        if not subscription:
            raise RuntimeError("Subscription missing")

        start = timezone.now().date()
        end = start + timedelta(days=plan.duration_days)

        subscription.plan = plan
        subscription.subscription_status = 'active'
        subscription.is_trial = False
        subscription.is_cancelled = False
        subscription.start_date = start
        subscription.end_date = end
        subscription.next_billing_date = end
        subscription.save()
        return subscription

    def cancel(self, client):
        subscription = self.get_current(client)
        if not subscription:
            return None

        subscription.is_cancelled = True
        subscription.subscription_status = 'cancelled'
        subscription.save(update_fields=['is_cancelled', 'subscription_status'])
        return subscription
