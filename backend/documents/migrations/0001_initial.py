import django.core.validators
import django.db.models.deletion
import documents.models
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('tenant_accounts', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='OrgDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=200)),
                ('category', models.CharField(choices=[('registration_forms', 'Registration Forms'), ('terms_and_conditions', 'Terms & Conditions'), ('employee_contracts', 'Employee Contracts'), ('policies', 'Policies'), ('other', 'Other')], default='other', max_length=30)),
                ('description', models.TextField(blank=True)),
                ('file', models.FileField(upload_to=documents.models.org_document_upload_path, validators=[django.core.validators.FileExtensionValidator(['pdf'])])),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('uploaded_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='uploaded_org_documents', to='tenant_accounts.tenantuser')),
            ],
            options={
                'db_table': 'org_documents',
                'ordering': ['category', '-created_at'],
            },
        ),
    ]
