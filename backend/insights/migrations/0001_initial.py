from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="FinancialAnalysis",
            fields=[
                ("id",               models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("member_id",        models.IntegerField(blank=True, db_index=True, null=True)),
                ("mobile_number",    models.CharField(blank=True, max_length=50, null=True)),
                ("period_start",     models.DateField(blank=True, null=True)),
                ("period_end",       models.DateField(blank=True, null=True)),
                ("document",         models.FileField(blank=True, null=True, upload_to="insights/financial/")),
                ("raw_text",         models.TextField(blank=True, null=True)),
                ("transactions",     models.JSONField(blank=True, null=True)),
                ("credit_score",     models.IntegerField(blank=True, null=True)),
                ("decision",         models.CharField(blank=True, max_length=50, null=True)),
                ("ai_result",        models.JSONField(blank=True, null=True)),
                ("created_at",       models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-created_at"], "verbose_name": "Financial Analysis"},
        ),
        migrations.CreateModel(
            name="IdentityAnalysis",
            fields=[
                ("id",                  models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("member_id",           models.IntegerField(blank=True, db_index=True, null=True)),
                ("document",            models.FileField(blank=True, null=True, upload_to="insights/identity/")),
                ("is_tampered",         models.BooleanField(blank=True, null=True)),
                ("authenticity_score",  models.IntegerField(blank=True, null=True)),
                ("ai_result",           models.JSONField(blank=True, null=True)),
                ("created_at",          models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-created_at"], "verbose_name": "Identity Analysis"},
        ),
    ]
