"""
Let a tenant hold several Daraja paybills: drop the one-config-per-tenant
rule, make (tenant, shortcode) unique instead, and add label/is_primary.
Each schema's existing paybill becomes its primary, so nothing changes for
tenants with a single paybill.
"""
from django.db import migrations, models


def mark_existing_primary(apps, schema_editor):
    Config = apps.get_model("integrations", "TenantMpesaConfig")
    for tenant_id in Config.objects.values_list("tenant_id", flat=True).distinct():
        first = Config.objects.filter(tenant_id=tenant_id).order_by("created_at").first()
        if first:
            Config.objects.filter(pk=first.pk).update(is_primary=True)


class Migration(migrations.Migration):

    dependencies = [
        ('integrations', '0009_ussd_sandbox_callback_secret'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='tenantmpesaconfig',
            unique_together=set(),
        ),
        migrations.AddField(
            model_name='tenantmpesaconfig',
            name='label',
            field=models.CharField(blank=True, default='', help_text="Name staff see for this paybill, e.g. 'Loans' or 'Savings'", max_length=60),
        ),
        migrations.AddField(
            model_name='tenantmpesaconfig',
            name='is_primary',
            field=models.BooleanField(default=False, help_text='Used for STK prompts, disbursements and the paybill number in SMS reminders'),
        ),
        migrations.AlterModelOptions(
            name='tenantmpesaconfig',
            options={'ordering': ['-is_primary', 'created_at'], 'verbose_name': 'M-Pesa Config', 'verbose_name_plural': 'M-Pesa Configs'},
        ),
        migrations.AddConstraint(
            model_name='tenantmpesaconfig',
            constraint=models.UniqueConstraint(fields=('tenant', 'shortcode'), name='uniq_tenant_mpesa_shortcode'),
        ),
        migrations.RunPython(mark_existing_primary, migrations.RunPython.noop),
    ]
