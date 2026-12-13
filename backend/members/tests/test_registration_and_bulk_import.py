# members/tests/test_registration_and_bulk_import.py
"""
Member intake paths driven by Governance settings:

  - public web sign-up (/api/v1/members/public-registration/), gated by
    allow_self_registration; sign-ups always wait for approval
  - staff Add Member (always pending until Activate)
  - Excel bulk upload: template, dry-run preview, import
  - USSD sign-up gate
"""
import io
import json
from io import StringIO
from unittest.mock import patch

from django.db import connection
from django.test import Client, override_settings
from openpyxl import load_workbook
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase

PUBLIC_URL = "/api/v1/members/public-registration/"
BULK_URL = "/api/v1/members/bulk-import/"
TEMPLATE_URL = "/api/v1/members/bulk-import/template/"


def _governance(**fields):
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
    for k, v in fields.items():
        setattr(gov, k, v)
    gov.save()
    return gov


class _IntakeTestCase(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        # Credentials go out via Celery on commit — not what's under test.
        notify = patch(
            "members.api.serializers.activate_member_serializer.ActivateMemberSerializer._queue_notification"
        )
        self.queued = notify.start()
        self.addCleanup(notify.stop)

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Intake", last_name="Admin", phone_number="+254700000090",
            email="intake.admin@example.com", password="TestPass123!",
        )

    def _headers(self, auth=True):
        headers = {"HTTP_X_TENANT": self.schema, "HTTP_HOST": "localhost"}
        if auth:
            refresh = RefreshToken.for_user(self.admin.user)
            refresh["schema"] = self.schema
            headers["HTTP_AUTHORIZATION"] = f"Bearer {refresh.access_token}"
        return headers


class PublicRegistrationTests(_IntakeTestCase):

    def setUp(self):
        super().setUp()
        # Per test, not a class decorator: _MigratedTenantTestCase.setUpClass
        # doesn't call super(), which skips class-level override_settings.
        # FORM_MIN_SECONDS=0: the test submits instantly after opening the form.
        settings_override = override_settings(FORM_MIN_SECONDS=0, SIGNUP_CHECK_MX=False)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def _post(self, **data):
        payload = {"first_name": "Wanjiru", "last_name": "Kamau", "phone_number": "0711000001"}
        # What the page does when it opens: GET hands out the form token.
        page = Client().get(PUBLIC_URL, **self._headers(auth=False)).json()
        payload["form_token"] = page.get("form_token")
        payload.update(data)
        return Client().post(PUBLIC_URL, data=json.dumps(payload),
                             content_type="application/json", **self._headers(auth=False),
                             HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36")

    def test_submission_without_form_token_refused(self):
        res = self._post(form_token="")
        self.assertEqual(res.status_code, 400, res.content)

    def test_get_reports_open_form_without_login(self):
        res = Client().get(PUBLIC_URL, **self._headers(auth=False))
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["enabled"])
        self.assertIn("organization_name", res.json())

    def test_submission_creates_pending_web_lead(self):
        from members.models import Member

        res = self._post(email="wanjiru@gmail.com", town="Thika", referrer="Jane M")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertFalse(res.json()["activated"])

        member = Member.objects.get(tenant_user__phone_number="+254711000001")
        self.assertEqual(member.registration_source, Member.RegistrationSource.WEB_SELF)
        self.assertEqual(member.referrer_details, "Jane M")
        self.assertEqual(member.town, "Thika")
        self.assertFalse(member.is_activated)
        self.assertEqual(
            set(member.access_channels.values_list("channel", flat=True)), {"WEB", "MOBILE"},
        )
        self.queued.assert_not_called()

    def test_closed_when_self_registration_off(self):
        from members.models import Member

        _governance(allow_self_registration=False)
        self.assertFalse(Client().get(PUBLIC_URL, **self._headers(auth=False)).json()["enabled"])
        res = self._post()
        self.assertEqual(res.status_code, 403)
        self.assertFalse(Member.objects.filter(tenant_user__phone_number="+254711000001").exists())

    def test_sign_up_waits_for_approval(self):
        from members.models import Member

        with self.captureOnCommitCallbacks(execute=True):
            res = self._post()
        self.assertEqual(res.status_code, 201, res.content)
        self.assertFalse(res.json()["activated"])
        self.assertFalse(Member.objects.get(tenant_user__phone_number="+254711000001").is_activated)
        self.queued.assert_not_called()

    def test_duplicate_phone_rejected(self):
        self.assertEqual(self._post().status_code, 201)
        res = self._post(first_name="Other")
        self.assertEqual(res.status_code, 400)
        self.assertIn("phone_number", res.json()["errors"])

    def test_invalid_phone_rejected(self):
        res = self._post(phone_number="12")
        self.assertEqual(res.status_code, 400)
        self.assertIn("phone_number", res.json()["errors"])

    def test_honeypot_silently_discarded(self):
        from members.models import Member

        res = self._post(website="http://spam.example")
        self.assertEqual(res.status_code, 201)
        self.assertFalse(Member.objects.filter(tenant_user__phone_number="+254711000001").exists())

    def test_list_filters_by_registration_source(self):
        self._post()
        res = Client().get("/api/v1/members/", {"registration_source": "WEB_SELF"}, **self._headers())
        self.assertEqual(res.status_code, 200, res.content)
        rows = res.json().get("results", res.json())
        self.assertEqual([r["phone_number"] for r in rows], ["+254711000001"])
        self.assertEqual(rows[0]["registration_source"], "WEB_SELF")

        res = Client().get("/api/v1/members/", {"registration_source": "BULK_IMPORT"}, **self._headers())
        self.assertEqual(res.json().get("results", res.json()), [])


class StaffAddApprovalTests(_IntakeTestCase):

    def _add(self, phone):
        return Client().post(
            "/api/v1/members/add/",
            data={"first_name": "Staff", "last_name": "Added", "phone_number": phone},
            **self._headers(),
        )

    def test_staff_added_member_stays_pending_by_default(self):
        res = self._add("0722000001")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertFalse(res.json()["activated"])
        self.assertFalse(res.json()["data"]["is_activated"])

    def test_mobile_app_on_by_default_but_staff_choice_wins(self):
        import json
        from members.models import Member

        self.assertEqual(self._add("0722000002").status_code, 201)
        member = Member.objects.get(tenant_user__phone_number="+254722000002")
        self.assertTrue(member.access_channels.get(channel="MOBILE").is_enabled)

        res = Client().post(
            "/api/v1/members/add/",
            data={"first_name": "No", "last_name": "App", "phone_number": "0722000003",
                  "access_channels": json.dumps([{"channel": "MOBILE", "is_enabled": False},
                                                 {"channel": "WEB", "is_enabled": True}])},
            **self._headers(),
        )
        self.assertEqual(res.status_code, 201, res.content)
        member = Member.objects.get(tenant_user__phone_number="+254722000003")
        self.assertFalse(member.access_channels.get(channel="MOBILE").is_enabled)
        self.assertTrue(member.access_channels.get(channel="WEB").is_enabled)



class BulkImportTests(_IntakeTestCase):

    def _template_workbook(self):
        res = Client().get(TEMPLATE_URL, **self._headers())
        self.assertEqual(res.status_code, 200, res.content[:200])
        return load_workbook(io.BytesIO(res.content))

    def _upload(self, rows, dry_run):
        """Fill the real template (keeping its example row) and upload it."""
        from members.services.member_bulk_import import COLUMNS

        wb = self._template_workbook()
        ws = wb["Members"]
        keys = [c.key for c in COLUMNS]
        for r, row in enumerate(rows, start=4):
            for key, value in row.items():
                ws.cell(row=r, column=keys.index(key) + 1, value=value)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        buf.name = "members.xlsx"
        return Client().post(BULK_URL, data={"file": buf, "dry_run": "true" if dry_run else "false"},
                             **self._headers())

    ROWS = [
        {"first_name": "Akinyi", "last_name": "Otieno", "phone_number": "0733000001",
         "employment_type": "farmer", "monthly_income": "15000",
         "nok_full_name": "Tom Otieno", "nok_relationship": "Spouse", "nok_phone": "0733000009"},
        {"first_name": "Baraka", "last_name": "Mwangi", "phone_number": "0733000002",
         "registration_fee_paid": "Yes"},
        # Same phone as row 4 → in-file duplicate
        {"first_name": "Dup", "last_name": "Phone", "phone_number": "0733000001"},
        # Bad next-of-kin relationship + bad phone
        {"first_name": "Bad", "last_name": "Row", "phone_number": "abc",
         "nok_full_name": "X", "nok_relationship": "Cousin", "nok_phone": "0733000010"},
    ]

    def test_template_has_headers_and_instructions(self):
        wb = self._template_workbook()
        self.assertEqual(wb.sheetnames, ["Members", "Instructions"])
        headers = [c.value for c in wb["Members"][2]]
        self.assertIn("First Name *", headers)
        self.assertIn("Phone Number *", headers)
        self.assertNotIn("Referred By (Member No. or Phone)", headers)

    def test_dry_run_previews_without_saving(self):
        from members.models import Member

        before = Member.objects.count()
        res = self._upload(self.ROWS, dry_run=True)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        # The template's untouched example row (row 3) is skipped.
        self.assertEqual(body["summary"], {"total": 4, "valid": 2, "errors": 2, "imported": 0})
        by_row = {r["row"]: r for r in body["rows"]}
        self.assertEqual(by_row[4]["status"], "valid")
        self.assertIn("same as row 4", " ".join(by_row[6]["errors"]))
        self.assertTrue(any("relationship" in e.lower() for e in by_row[7]["errors"]))
        self.assertEqual(Member.objects.count(), before)

    def test_import_saves_valid_rows_and_skips_bad_ones(self):
        from members.models import Member

        res = self._upload(self.ROWS, dry_run=False)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["summary"]["imported"], 2)
        self.assertEqual(res.json()["summary"]["errors"], 2)

        akinyi = Member.objects.get(tenant_user__phone_number="+254733000001")
        self.assertEqual(akinyi.registration_source, Member.RegistrationSource.BULK_IMPORT)
        self.assertFalse(akinyi.is_activated)
        self.assertEqual(akinyi.employment.employment_type, "farmer")
        self.assertEqual(akinyi.next_of_kin.get().relationship, "Spouse")
        self.assertTrue(Member.objects.get(tenant_user__phone_number="+254733000002").registration_fee_paid)
        self.assertFalse(Member.objects.filter(tenant_user__first_name="Dup").exists())
        # Mobile app on by default for imported clients too.
        self.assertTrue(akinyi.access_channels.filter(channel="MOBILE", is_enabled=True).exists())

    def test_rejects_unsupported_file_type(self):
        buf = io.BytesIO(b"%PDF-1.4 not a spreadsheet")
        buf.name = "members.pdf"
        res = Client().post(BULK_URL, data={"file": buf}, **self._headers())
        self.assertEqual(res.status_code, 400)
        self.assertIn(".xlsx", res.json()["message"])

    def test_accepts_loandisk_style_csv(self):
        # CSV is accepted (a borrower export from a previous system, e.g.
        # Loandisk), with its column names recognised.
        buf = io.BytesIO(b"First Name,Last Name,Mobile,Unique #\n"
                         b"Amina,Otieno,0712999001,30112233\n")
        buf.name = "borrowers.csv"
        res = Client().post(BULK_URL, data={"file": buf, "dry_run": "true"}, **self._headers())
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["summary"]["valid"], 1, res.json())

    def test_requires_login(self):
        res = Client().get(TEMPLATE_URL, **self._headers(auth=False))
        self.assertIn(res.status_code, (401, 403))


class MembershipNumberTests(_IntakeTestCase):

    def _member(self, phone, **kwargs):
        from members.models import Member
        from tenant_accounts.models.tenant_user import TenantUser
        return Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="M", last_name="N", phone_number=phone),
            **kwargs,
        )

    def test_numbers_run_in_order(self):
        first = self._member("+254755000001").membership_number
        second = self._member("+254755000002").membership_number
        self.assertRegex(first, r"^TE\d{4}$")
        self.assertEqual(int(second[2:]), int(first[2:]) + 1)

    def test_generator_skips_numbers_already_taken(self):
        from members.models.member import generate_membership_number
        last = self._member("+254755000001").membership_number
        taken = f"TE{int(last[2:]) + 1:04d}"
        self._member("+254755000002", membership_number=taken)
        self.assertEqual(generate_membership_number(), f"TE{int(last[2:]) + 2:04d}")

    def test_renumber_command_orders_by_joining(self):
        from django.core.management import call_command
        from django.db import connection
        a = self._member("+254755000001", membership_number="TE482")
        b = self._member("+254755000002", membership_number="TE107")
        call_command("renumber_members", schema=connection.schema_name, apply=True, stdout=StringIO())
        a.refresh_from_db(); b.refresh_from_db()
        self.assertLess(a.membership_number, b.membership_number)
        self.assertEqual(int(self._member("+254755000003").membership_number[2:]),
                         int(b.membership_number[2:]) + 1)


class UssdRegistrationGateTests(_IntakeTestCase):

    def test_ussd_closed_when_self_registration_off(self):
        from django.test import RequestFactory
        from ussd.handlers.registration import handle_registration

        _governance(allow_self_registration=False)
        req = RequestFactory().post("/")
        res = handle_registration(req, "sess-1", "0744000001", "", client=self.tenant)
        self.assertTrue(res.content.decode().startswith("END"))
        self.assertIn("not accepting self-registration", res.content.decode())

    def test_ussd_open_by_default(self):
        from django.test import RequestFactory
        from ussd.handlers.registration import handle_registration

        req = RequestFactory().post("/")
        res = handle_registration(req, "sess-2", "0744000002", "", client=self.tenant)
        self.assertTrue(res.content.decode().startswith("CON"))
