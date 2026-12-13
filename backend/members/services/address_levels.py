"""
The administrative levels a client's home address is recorded in, by country,
widest first: (Member field, label). A country listed here gets a "Residential"
step on the registration form; the rest keep home address, city and town.
"""

ADDRESS_LEVELS = {
    "UG": [
        ("district",   "District"),
        ("county",     "County / Municipality"),
        ("sub_county", "Sub-county / Division"),
        ("parish",     "Parish / Ward"),
        ("village",    "Village / Cell"),
    ],
}

# Every Member field any country's levels use.
FIELDS = ("district", "county", "sub_county", "parish", "village")


def tenant_country():
    from settings.models.localization_settings import DEFAULT_COUNTRY, LocalizationSettings
    loc = LocalizationSettings.objects.first()
    return (loc.country_code if loc else None) or DEFAULT_COUNTRY


def levels(country):
    return ADDRESS_LEVELS.get(country, [])


def text(member):
    """The client's home address on one line, narrowest part first."""
    if member.district or member.sub_county or member.parish or member.village:
        parts = (member.address, member.village, member.parish, member.sub_county, member.county, member.district)
    else:
        parts = (member.address, member.town or member.city, member.county)
    return ", ".join(p for p in parts if p)
