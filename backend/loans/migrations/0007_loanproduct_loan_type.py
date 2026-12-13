from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0006_loanguarantor_id_document_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanproduct',
            name='loan_type',
            field=models.CharField(
                choices=[('bullet', 'Bullet (lump sum)'), ('installment', 'Installment (scheduled)')],
                default='installment',
                max_length=20,
            ),
        ),
    ]
