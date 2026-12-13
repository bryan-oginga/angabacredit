from django.db import models
from subscriptions.models.subscription_plans import SubscriptionPlan
from django.utils import timezone


from django.db import models
import re


class Feature(models.Model):
    code = models.CharField(max_length=100, unique=True, blank=True)
    feature_key = models.SlugField(
        max_length=60, unique=True, null=True, blank=True, db_index=True,
        help_text="Snake-slug used by frontend and presets e.g. 'ai_insights', 'multi_branch'"
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name

    def generate_code(self):
        words = re.findall(r'\b\w+\b', self.name.upper())
        initials = [word[:2] for word in words if len(word) >= 2]
        base_code = "-".join(initials)
        existing_codes = Feature.objects.filter(code__startswith=base_code)

        if not existing_codes.exists():
            return f"{base_code}1"

        numbers = []
        for feature in existing_codes:
            match = re.search(rf"{re.escape(base_code)}(\d+)", feature.code)
            if match:
                numbers.append(int(match.group(1)))

        next_number = max(numbers) + 1 if numbers else 1

        return f"{base_code}{next_number}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = self.generate_code()
        super().save(*args, **kwargs)


class PlanFeature(models.Model):
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name="features")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE)
    is_included = models.BooleanField(default=True)

    class Meta:
        unique_together = ('plan', 'feature')
