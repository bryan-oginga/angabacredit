"""
Required client details (GovernanceSettings.required_client_fields): staff on
the web must fill them in at registration; agents (mobile app) may not, but no
client can be activated until they're there.
"""
from decimal import Decimal

from django.test import SimpleTestCase
from types import SimpleNamespace

from django.core.files.uploadedfile import SimpleUploadedFile

from loans.tests.test_accounting import _LoanFixture
from members.api.serializers.add_member_serializer import AddMemberSerializer
from members.services.member_activation_service import MemberActivationService
from members.services.required_fields import missing
from settings.models.governance_settings import GovernanceSettings

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7V\xbd\xfa\x00\x00\x00\x00IEND\xaeB`\x82")


class RequiredDetailsTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.required_client_fields = ["home_address", "home_pin", "date_of_birth", "id_number"]
        gov.save()

    def _ser(self, data, role="loan_officer"):
        creator = SimpleNamespace(role=role, has_module_perm=lambda *a: True, branch_id=None, pk=None)
        return AddMemberSerializer(data=data, context={"request": SimpleNamespace(tenant_user=creator)})

    def _base(self, **extra):
        return {"first_name": "New", "last_name": "Client", "phone_number": "0711000222", **extra}

    def test_staff_registration_needs_the_required_details(self):
        s = self._ser(self._base())
        self.assertFalse(s.is_valid())
        msg = str(s.errors["required_details"])
        for label in ("Home location pin", "Date of birth", "National ID number", "Full home address"):
            self.assertIn(label, msg)

        full = self._ser(self._base(id_number="30111999", date_of_birth="1990-04-01", address="Plot 4, Kiambu Rd",
                                    city="Kiambu", town="Ruaka", home_latitude="-1.205", home_longitude="36.784"))
        self.assertTrue(full.is_valid(), full.errors)

    def test_agent_registration_can_skip_them(self):
        s = self._ser(self._base(), role="agent")
        self.assertTrue(s.is_valid(), s.errors)

    def test_activation_blocked_until_complete(self):
        m = self.member
        m.is_kyc_verified, m.is_activated = True, False
        m.save()
        with self.assertRaisesMessage(ValueError, "Home location pin"):
            MemberActivationService.activate(m)
        m.id_number, m.date_of_birth = "30111999", "1990-04-01"
        m.address, m.city, m.town = "Plot 4", "Kiambu", "Ruaka"
        m.home_latitude, m.home_longitude = Decimal("-1.205"), Decimal("36.784")
        m.save()
        m.refresh_from_db()
        self.assertEqual(missing(m), [])

    def test_house_photo_and_no_setting(self):
        gov = GovernanceSettings.objects.first()
        gov.required_client_fields = ["house_photo"]
        gov.save()
        self.assertEqual(missing(self.member), ["Photo of the house / premises"])
        self.member.house_photo = SimpleUploadedFile("house.png", PNG, content_type="image/png")
        self.assertEqual(missing(self.member), [])
        gov.required_client_fields = []
        gov.save()
        self.assertEqual(missing(SimpleNamespace()), [])


class HalfFilledDetailTests(SimpleTestCase):
    """A partly filled detail names the empty part, not the whole group."""

    def test_names_only_the_empty_part(self):
        from members.services.required_fields import missing
        member = {"address": "", "city": "Kampala", "town": "Mutundwe"}
        self.assertEqual(missing(member, ["home_address"]), ["Full home address: Home Address is empty"])
        self.assertEqual(missing({"address": "Plot 4"}, ["home_address"]),
                         ["Full home address: City and Town are empty"])
        self.assertEqual(missing({}, ["home_address"]), ["Full home address (address, city, town)"])


class RegistrationFormTests(_LoanFixture):
    """Settings → Clients → Client registration: required / optional / hidden, per country."""

    def _gov(self, **values):
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        for k, v in values.items():
            setattr(gov, k, v)
        gov.save()

    def _country(self, code):
        from settings.models.localization_settings import LocalizationSettings, localization_defaults
        loc = LocalizationSettings.objects.first() or LocalizationSettings()
        for k, v in localization_defaults(code).items():
            setattr(loc, k, v)
        loc.save()

    def _patch(self, data):
        from settings.api.views.required_fields_view import RequiredClientFieldsView
        return RequiredClientFieldsView().patch(SimpleNamespace(data=data))

    def _add(self, web=True, **extra):
        creator = SimpleNamespace(role="loan_officer", has_module_perm=lambda *a: True, branch_id=None, pk=None)
        return AddMemberSerializer(
            data={"first_name": "New", "last_name": "Client", "phone_number": "+256701833183", **extra},
            context={"request": SimpleNamespace(tenant_user=creator), "full_kin_names": web})

    def test_kenya_form_is_unchanged_by_default(self):
        from members.services.required_fields import form_settings
        self._country("KE")
        self._gov(required_client_fields=["kra_pin_number"], hidden_client_fields=[], client_employment_types=[])
        s = form_settings()
        labels = {c["key"]: c["label"] for c in s["catalog"]}
        self.assertEqual((s["fields"], s["hidden"], s["address_levels"]), (["kra_pin_number"], [], []))
        self.assertEqual(s["employment_types"], ["employed", "self_employed", "farmer", "unemployed"])
        self.assertEqual(labels["kra_pin_number"], "Tax Identification Number")
        self.assertNotIn("district", labels)

    def test_uganda_form(self):
        from members.services.required_fields import form_settings
        self._country("UG")
        self._gov(required_client_fields=["home_address", "district"])
        s = form_settings()
        labels = {c["key"]: c["label"] for c in s["catalog"]}
        self.assertEqual([a["key"] for a in s["address_levels"]],
                         ["district", "county", "sub_county", "parish", "village"])
        self.assertEqual(labels["kra_pin_number"], "Tax Identification Number")
        # City and town aren't on the Ugandan form, so a required home address doesn't ask for them.
        self.assertEqual(missing({"address": "Plot 4"}), ["District"])
        # The district isn't on the Kenyan form, so it can't block anyone there.
        self._country("KE")
        self.assertEqual(missing({"address": "Plot 4", "city": "Nairobi", "town": "Ruaka"}), [])

    def test_saving_the_settings(self):
        self._gov(required_client_fields=[], hidden_client_fields=[], client_employment_types=[])
        r = self._patch({"fields": ["gender"], "hidden": ["business_name"],
                         "employment_types": ["unemployed", "employed"]})
        self.assertEqual((r.data["fields"], r.data["hidden"], r.data["employment_types"]),
                         (["gender"], ["business_name"], ["employed", "unemployed"]))
        # Making a hidden detail required shows it again; unsent settings stay.
        r = self._patch({"fields": ["business_name"]})
        self.assertEqual((r.data["fields"], r.data["hidden"]), (["business_name"], []))
        self.assertEqual(r.data["employment_types"], ["employed", "unemployed"])
        # Steps can be hidden, not required.
        self.assertEqual(self._patch({"hidden": ["step_guarantors"]}).data["hidden"], ["step_guarantors"])
        for bad in ({"hidden": ["id_number"]}, {"fields": ["step_guarantors"]}, {"hidden": ["nope"]}, {"fields": "gender"}, {"employment_types": []}):
            self.assertEqual(self._patch(bad).status_code, 400, bad)

    def test_account_types(self):
        from members.api.serializers.update_member_serializer import UpdateMemberSerializer
        from members.services.required_fields import form_settings
        keys = lambda: [c["key"] for c in form_settings()["catalog"]]
        self._gov(required_client_fields=["account_type"], hidden_client_fields=[], client_account_types=[])
        # No types: never asked for, so it can't block anyone.
        self.assertNotIn("account_type", keys())
        self.assertEqual(missing({}), [])
        r = self._patch({"account_types": [" Individual ", "Group", "group"]})
        self.assertEqual(r.data["account_types"], ["Individual", "Group"])
        self.assertIn("account_type", keys())
        self.assertEqual(missing({}), ["Client type"])
        for bad in ("Group", [""], ["x" * 61], [1]):
            self.assertEqual(self._patch({"account_types": bad}).status_code, 400, bad)
        self._country("UG")
        self.assertFalse(self._add(account_type="Savings").is_valid())
        s = self._add(account_type="group")
        self.assertTrue(s.is_valid(), s.errors)
        s.context["request"] = None
        m = s.save()
        self.assertEqual(m.account_type, "Group")
        # Removing a type leaves it on the clients who have it.
        self._patch({"account_types": ["Individual"]})
        edit = lambda v: UpdateMemberSerializer(m, data={"account_type": v}, partial=True).is_valid()
        self.assertTrue(edit("Group") and edit("Individual") and edit(""))
        self.assertFalse(edit("Other"))

    def test_next_of_kin_names(self):
        self._country("UG")
        kin = {"full_name": "Jane", "relationship": "Spouse", "phone_number": "+256701833184"}
        self._gov(required_client_fields=[])
        self.assertIn("next_of_kin", (lambda s: (s.is_valid(), s.errors)[1])(self._add(next_of_kin=[kin])))
        self.assertTrue(self._add(web=False, next_of_kin=[kin]).is_valid())      # imports / partner API
        self.assertTrue(self._add(next_of_kin=[{**kin, "full_name": "Jane Doe"}]).is_valid())

    def test_required_kin_photo_only_for_clients_with_kin(self):
        from members.models import MemberNextOfKin
        self._gov(required_client_fields=["kin_photo"])
        self.assertEqual(missing(self.member), [])
        kin = MemberNextOfKin.objects.create(member=self.member, full_name="Jane Doe", phone_number="+254711000333")
        self.assertEqual(missing(self.member), ["Next of kin photo"])
        MemberNextOfKin.objects.filter(pk=kin.pk).update(photo="members/x.png")
        self.assertEqual(missing(self.member), [])

    def test_new_details_are_saved(self):
        self._country("UG")
        self._gov(required_client_fields=["alt_phone"])
        s = self._add(district="Wakiso", county="Busiro", sub_county="Wakiso TC", parish="Kasengejje",
                      village="Cell A", alt_phone="0701833185", kra_pin_number="1000123456")
        self.assertTrue(s.is_valid(), s.errors)
        # `creator` above is a stand-in, so save as an import would.
        s.context["request"] = None
        m = s.save()
        m.refresh_from_db()
        self.assertEqual((m.district, m.county, m.sub_county, m.parish, m.village),
                         ("Wakiso", "Busiro", "Wakiso TC", "Kasengejje", "Cell A"))
        self.assertEqual(m.alt_phone, "+256701833185")
        from members.services.address_levels import text
        self.assertEqual(text(m), "Cell A, Kasengejje, Wakiso TC, Busiro, Wakiso")

    def test_photos_are_stored(self):
        import tempfile
        from django.test import override_settings
        from io import BytesIO
        from PIL import Image
        buf = BytesIO()
        Image.new("RGB", (8, 8), "green").save(buf, "PNG")
        image = buf.getvalue()
        photo = lambda n: SimpleUploadedFile(n, image, content_type="image/png")
        self._country("UG")
        self._gov(required_client_fields=["profile_photo", "kin_photo"], hidden_client_fields=[])
        kin = {"full_name": "Jane Doe", "relationship": "Spouse", "phone_number": "+256701833184"}
        self.assertFalse(self._add(next_of_kin=[kin]).is_valid())
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            s = self._add(profile_picture=photo("me.png"), next_of_kin=[{**kin, "photo": photo("kin.png")}])
            self.assertTrue(s.is_valid(), s.errors)
            s.context["request"] = None
            m = s.save()
            m.refresh_from_db()
            for stored in (m.tenant_user.profile_picture, m.next_of_kin.get().photo):
                with stored.open("rb") as f:
                    self.assertEqual(f.read(), image)

    def test_registration_view_attaches_kin_photo(self):
        from unittest import mock
        from members.api.views.add_member import AddMemberView
        photo = SimpleUploadedFile("kin.png", PNG, content_type="image/png")
        data = {"first_name": "A", "next_of_kin": '[{"full_name": "Jane Doe"}]', "next_of_kin_0_photo": photo}
        req = mock.Mock(data=data, FILES={"next_of_kin_0_photo": photo})
        with mock.patch("members.api.views.add_member.AddMemberSerializer") as ser:
            ser.return_value.is_valid.return_value = False
            ser.return_value.errors = {}
            AddMemberView().post(req)
        sent = ser.call_args.kwargs["data"]
        self.assertIs(sent["next_of_kin"][0]["photo"], photo)
        self.assertNotIn("next_of_kin_0_photo", sent)
