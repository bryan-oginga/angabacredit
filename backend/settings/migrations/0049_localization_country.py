# Hand-written (no local Django to run makemigrations). The organization now
# picks its COUNTRY; currency, phone code, timezone and locale follow it.
# Adds country_code (all 54 African countries), widens the currency /
# timezone / language choices, and fills country_code in from each
# workspace's current currency — nothing else about a workspace changes.
from django.db import migrations, models

# The country each currency meant before countries existed.
CURRENCY_TO_COUNTRY = {
    "KES": "KE", "UGX": "UG", "TZS": "TZ", "RWF": "RW", "ZMW": "ZM", "BWP": "BW",
    "GHS": "GH", "NGN": "NG", "ZAR": "ZA", "ETB": "ET", "MWK": "MW", "XAF": "CM",
    "NAD": "NA", "BIF": "BI", "CDF": "CD", "SSP": "SS", "MZN": "MZ",
}


def fill_country(apps, schema_editor):
    LocalizationSettings = apps.get_model("settings", "LocalizationSettings")
    for loc in LocalizationSettings.objects.all():
        iso = CURRENCY_TO_COUNTRY.get(loc.currency_code, "KE")
        if loc.country_code != iso:
            loc.country_code = iso
            loc.save(update_fields=["country_code"])


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0048_governance_kyc_required_for_activation'),
    ]

    operations = [
        migrations.AddField(
            model_name='localizationsettings',
            name='country_code',
            field=models.CharField(choices=[('DZ', 'Algeria'), ('AO', 'Angola'), ('BJ', 'Benin'), ('BW', 'Botswana'), ('BF', 'Burkina Faso'), ('BI', 'Burundi'), ('CV', 'Cabo Verde'), ('CM', 'Cameroon'), ('CF', 'Central African Republic'), ('TD', 'Chad'), ('KM', 'Comoros'), ('CG', 'Congo'), ('CI', "Côte d'Ivoire"), ('CD', 'DR Congo'), ('DJ', 'Djibouti'), ('EG', 'Egypt'), ('GQ', 'Equatorial Guinea'), ('ER', 'Eritrea'), ('SZ', 'Eswatini'), ('ET', 'Ethiopia'), ('GA', 'Gabon'), ('GM', 'Gambia'), ('GH', 'Ghana'), ('GN', 'Guinea'), ('GW', 'Guinea-Bissau'), ('KE', 'Kenya'), ('LS', 'Lesotho'), ('LR', 'Liberia'), ('LY', 'Libya'), ('MG', 'Madagascar'), ('MW', 'Malawi'), ('ML', 'Mali'), ('MR', 'Mauritania'), ('MU', 'Mauritius'), ('MA', 'Morocco'), ('MZ', 'Mozambique'), ('NA', 'Namibia'), ('NE', 'Niger'), ('NG', 'Nigeria'), ('RW', 'Rwanda'), ('SN', 'Senegal'), ('SC', 'Seychelles'), ('SL', 'Sierra Leone'), ('SO', 'Somalia'), ('ZA', 'South Africa'), ('SS', 'South Sudan'), ('SD', 'Sudan'), ('ST', 'São Tomé and Príncipe'), ('TZ', 'Tanzania'), ('TG', 'Togo'), ('TN', 'Tunisia'), ('UG', 'Uganda'), ('ZM', 'Zambia'), ('ZW', 'Zimbabwe')], default='KE', max_length=2),
        ),
        migrations.AlterField(
            model_name='localizationsettings',
            name='currency_code',
            field=models.CharField(choices=[('AOA', 'AOA'), ('BIF', 'BIF'), ('BWP', 'BWP'), ('CDF', 'CDF'), ('CVE', 'CVE'), ('DJF', 'DJF'), ('DZD', 'DZD'), ('EGP', 'EGP'), ('ERN', 'ERN'), ('ETB', 'ETB'), ('GHS', 'GHS'), ('GMD', 'GMD'), ('GNF', 'GNF'), ('KES', 'KES'), ('KMF', 'KMF'), ('LRD', 'LRD'), ('LSL', 'LSL'), ('LYD', 'LYD'), ('MAD', 'MAD'), ('MGA', 'MGA'), ('MRU', 'MRU'), ('MUR', 'MUR'), ('MWK', 'MWK'), ('MZN', 'MZN'), ('NAD', 'NAD'), ('NGN', 'NGN'), ('RWF', 'RWF'), ('SCR', 'SCR'), ('SDG', 'SDG'), ('SLE', 'SLE'), ('SOS', 'SOS'), ('SSP', 'SSP'), ('STN', 'STN'), ('SZL', 'SZL'), ('TND', 'TND'), ('TZS', 'TZS'), ('UGX', 'UGX'), ('USD', 'USD'), ('XAF', 'XAF'), ('XOF', 'XOF'), ('ZAR', 'ZAR'), ('ZMW', 'ZMW')], default='KES', max_length=3),
        ),
        migrations.AlterField(
            model_name='localizationsettings',
            name='default_language',
            field=models.CharField(choices=[('en', 'English'), ('fr', 'French'), ('sw', 'Swahili'), ('pt', 'Portuguese'), ('ar', 'Arabic'), ('es', 'Spanish'), ('am', 'Amharic'), ('rw', 'Kinyarwanda')], default='en', max_length=10),
        ),
        migrations.AlterField(
            model_name='localizationsettings',
            name='timezone',
            field=models.CharField(choices=[('Africa/Abidjan', 'Africa/Abidjan'), ('Africa/Accra', 'Africa/Accra'), ('Africa/Addis_Ababa', 'Africa/Addis_Ababa'), ('Africa/Algiers', 'Africa/Algiers'), ('Africa/Asmara', 'Africa/Asmara'), ('Africa/Bamako', 'Africa/Bamako'), ('Africa/Bangui', 'Africa/Bangui'), ('Africa/Banjul', 'Africa/Banjul'), ('Africa/Bissau', 'Africa/Bissau'), ('Africa/Blantyre', 'Africa/Blantyre'), ('Africa/Brazzaville', 'Africa/Brazzaville'), ('Africa/Bujumbura', 'Africa/Bujumbura'), ('Africa/Cairo', 'Africa/Cairo'), ('Africa/Casablanca', 'Africa/Casablanca'), ('Africa/Conakry', 'Africa/Conakry'), ('Africa/Dakar', 'Africa/Dakar'), ('Africa/Dar_es_Salaam', 'Africa/Dar_es_Salaam'), ('Africa/Djibouti', 'Africa/Djibouti'), ('Africa/Douala', 'Africa/Douala'), ('Africa/Freetown', 'Africa/Freetown'), ('Africa/Gaborone', 'Africa/Gaborone'), ('Africa/Harare', 'Africa/Harare'), ('Africa/Johannesburg', 'Africa/Johannesburg'), ('Africa/Juba', 'Africa/Juba'), ('Africa/Kampala', 'Africa/Kampala'), ('Africa/Khartoum', 'Africa/Khartoum'), ('Africa/Kigali', 'Africa/Kigali'), ('Africa/Kinshasa', 'Africa/Kinshasa'), ('Africa/Lagos', 'Africa/Lagos'), ('Africa/Libreville', 'Africa/Libreville'), ('Africa/Lome', 'Africa/Lome'), ('Africa/Luanda', 'Africa/Luanda'), ('Africa/Lusaka', 'Africa/Lusaka'), ('Africa/Malabo', 'Africa/Malabo'), ('Africa/Maputo', 'Africa/Maputo'), ('Africa/Maseru', 'Africa/Maseru'), ('Africa/Mbabane', 'Africa/Mbabane'), ('Africa/Mogadishu', 'Africa/Mogadishu'), ('Africa/Monrovia', 'Africa/Monrovia'), ('Africa/Nairobi', 'Africa/Nairobi'), ('Africa/Ndjamena', 'Africa/Ndjamena'), ('Africa/Niamey', 'Africa/Niamey'), ('Africa/Nouakchott', 'Africa/Nouakchott'), ('Africa/Ouagadougou', 'Africa/Ouagadougou'), ('Africa/Porto-Novo', 'Africa/Porto-Novo'), ('Africa/Sao_Tome', 'Africa/Sao_Tome'), ('Africa/Tripoli', 'Africa/Tripoli'), ('Africa/Tunis', 'Africa/Tunis'), ('Africa/Windhoek', 'Africa/Windhoek'), ('Atlantic/Cape_Verde', 'Atlantic/Cape_Verde'), ('Indian/Antananarivo', 'Indian/Antananarivo'), ('Indian/Comoro', 'Indian/Comoro'), ('Indian/Mahe', 'Indian/Mahe'), ('Indian/Mauritius', 'Indian/Mauritius')], default='Africa/Nairobi', max_length=50),
        ),
        migrations.RunPython(fill_country, migrations.RunPython.noop),
    ]
